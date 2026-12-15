"""Controles de supervision : ICMP, DNS, port TCP.

Chaque fonction check_* renvoie un dict :
    {"result": "success" | "failure", "response_time_ms": float | None, "message": str}
run_check() execute un controle sur un equipement et l'enregistre dans la table checks.
run_scheduled_checks() lance le ping de tous les equipements (controles automatiques).
"""
import ipaddress
import logging
import re
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError

from .alerts import AVAILABILITY_CHECK, update_alert
from .extensions import db
from .models import Check, Device, utcnow

TIMEOUT = 3  # secondes
MAX_PARALLEL_CHECKS = 20
LOOPBACK = "127.0.0.1"
PING_UNAVAILABLE = "Contrôle impossible : la commande ping ne fonctionne pas sur le serveur."

_PING_TIME = re.compile(r"time[=<]([\d.]+)\s*ms")
logger = logging.getLogger(__name__)
# la resolution DNS du systeme n'a pas de delai maximum : elle tourne dans ce pool, borne par TIMEOUT
_dns_pool = ThreadPoolExecutor(max_workers=MAX_PARALLEL_CHECKS, thread_name_prefix="dns")


class CheckToolError(RuntimeError):
    """Le serveur ne peut pas faire le controle : l'equipement n'est pas en cause."""


def _result(ok, elapsed_ms, message):
    return {
        "result": "success" if ok else "failure",
        "response_time_ms": round(elapsed_ms, 2) if elapsed_ms is not None else None,
        "message": message,
    }


def _ping_wait(timeout):
    """Valeur de ping -W : des secondes sous Linux, des millisecondes sous macOS."""
    return str(timeout * 1000 if sys.platform == "darwin" else timeout)


def check_icmp(ip, timeout=TIMEOUT):
    """Ping unique vers une adresse IP (validee pour eviter toute injection)."""
    try:
        ip = str(ipaddress.ip_address(str(ip)))
    except ValueError:
        return _result(False, None, f"Adresse IP invalide : {ip}")

    start = time.perf_counter()
    try:
        proc = subprocess.run(
            ["ping", "-c", "1", "-W", _ping_wait(timeout), ip],
            capture_output=True, text=True, timeout=timeout + 2,
        )
    except OSError as exc:  # commande absente, droits insuffisants, ressources epuisees
        raise CheckToolError(PING_UNAVAILABLE) from exc
    except subprocess.TimeoutExpired:
        return _result(False, None, "Délai dépassé")
    elapsed = (time.perf_counter() - start) * 1000

    if proc.returncode == 0:
        match = _PING_TIME.search(proc.stdout)
        rtt = float(match.group(1)) if match else elapsed
        return _result(True, rtt, "Réponse ICMP reçue")
    return _result(False, None, "Pas de réponse ICMP")


def ensure_ping_works():
    """Ping la machine elle-meme : un echec met en cause le serveur, pas les equipements."""
    if check_icmp(LOOPBACK)["result"] != "success":
        raise CheckToolError(PING_UNAVAILABLE)


def check_dns(hostname, expected_ip=None, timeout=TIMEOUT):
    """Resolution DNS du nom d'hote ; indique si l'IP attendue fait partie des reponses.

    Au-dela de timeout secondes, le controle echoue : la page n'attend pas le resolveur.
    """
    start = time.perf_counter()
    try:
        infos = _dns_pool.submit(socket.getaddrinfo, hostname, None).result(timeout=timeout)
    except FutureTimeout:
        return _result(False, None, f"Délai dépassé : pas de réponse DNS en {timeout} s")
    except socket.gaierror as exc:
        return _result(False, None, f"Résolution impossible : {exc.strerror or exc}")
    except ValueError:  # dont UnicodeError : nom vide, label trop long, caractere interdit
        return _result(False, None, f"Nom d'hôte invalide pour le DNS : {hostname}")
    elapsed = (time.perf_counter() - start) * 1000

    ips = sorted({info[4][0] for info in infos})
    message = "Résolu en : " + ", ".join(ips)
    if expected_ip is not None and str(expected_ip) not in ips:
        message += f" (différent de l'IP enregistrée {expected_ip})"
    return _result(True, elapsed, message)


def check_tcp(ip, port, timeout=TIMEOUT):
    """Tente une connexion TCP sur ip:port."""
    if not isinstance(port, int) or not 1 <= port <= 65535:
        return _result(False, None, f"Port invalide : {port}")

    start = time.perf_counter()
    try:
        with socket.create_connection((str(ip), port), timeout=timeout):
            pass
    except socket.timeout:
        return _result(False, None, f"Délai dépassé sur le port {port}")
    except OSError as exc:
        return _result(False, None, f"Port {port} fermé ou inaccessible ({exc.strerror or exc})")
    elapsed = (time.perf_counter() - start) * 1000
    return _result(True, elapsed, f"Port {port} ouvert")


def run_check(device, check_type, port=None, user=None):
    """Execute un controle sur un equipement et enregistre le resultat.

    user=None signifie controle automatique.
    """
    if check_type == "icmp":
        outcome = check_icmp(device.ip_address)
        if outcome["result"] == "failure":
            ensure_ping_works()
    elif check_type == "dns":
        outcome = check_dns(device.hostname, expected_ip=device.ip_address)
    elif check_type == "tcp":
        if port is None:
            raise ValueError("Le port est obligatoire pour un controle TCP")
        outcome = check_tcp(device.ip_address, port)
    else:
        raise ValueError(f"Type de controle inconnu : {check_type}")
    return record_check(device, check_type, outcome, port=port, user=user)


def record_check(device, check_type, outcome, port=None, user=None, checked_at=None):
    """Enregistre un resultat puis met a jour l'alerte de l'equipement.

    checked_at : heure du controle, si elle differe de l'heure d'enregistrement.
    Le controle reste enregistre meme si la mise a jour de l'alerte echoue.
    """
    check = Check(
        device_id=device.id,
        check_type=check_type,
        port=port if check_type == "tcp" else None,
        user_id=user.id if user else None,
        checked_at=checked_at or utcnow(),
        **outcome,
    )
    db.session.add(check)
    db.session.commit()
    try:
        update_alert(device, check)
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("Alerte non mise a jour pour l'equipement %s", device.id)
    return check


def _scheduled_ping(target):
    """Renvoie (resultat, heure du ping), ou None si le ping n'a pas pu etre lance."""
    pinged_at = utcnow()
    try:
        return check_icmp(target.ip_address), pinged_at
    except Exception:  # noqa: BLE001  (un equipement ne doit pas interrompre les autres)
        logger.exception("Ping impossible vers %s", target.ip_address)
        return None


def _has_newer_ping(device_id, pinged_at):
    return db.session.scalar(
        select(Check.id).where(
            Check.device_id == device_id,
            Check.check_type == AVAILABILITY_CHECK,
            Check.checked_at > pinged_at,
        ).limit(1)
    ) is not None


def run_scheduled_checks():
    """Ping tous les equipements en parallele et enregistre les resultats.

    Leve CheckToolError, sans rien enregistrer, si le ping ne marche pas sur le serveur.
    Une erreur sur un equipement est comptee et n'empeche pas de traiter les suivants.
    Un resultat devenu obsolete pendant la passe (ping plus recent, adresse IP modifiee)
    est ignore : il ne doit pas ecraser l'etat actuel de l'equipement.
    """
    targets = db.session.execute(select(Device.id, Device.ip_address)).all()
    db.session.commit()  # ne garde pas de transaction ouverte pendant les pings
    summary = {"success": 0, "failure": 0, "errors": 0, "skipped": 0}
    if not targets:
        return summary
    ensure_ping_works()

    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_CHECKS) as pool:
        results = list(pool.map(_scheduled_ping, targets))

    for target, result in zip(targets, results):
        if result is None:
            summary["errors"] += 1
            continue
        outcome, pinged_at = result
        try:
            device = db.session.get(Device, target.id)
            if device is None:  # il a pu etre supprime pendant les pings
                continue
            if str(device.ip_address) != str(target.ip_address) or _has_newer_ping(device.id, pinged_at):
                summary["skipped"] += 1
                continue
            summary[record_check(device, AVAILABILITY_CHECK, outcome, checked_at=pinged_at).result] += 1
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception("Resultat non enregistre pour l'equipement %s", target.id)
            summary["errors"] += 1
    return summary


def purge_old_checks(retention_days):
    """Supprime l'historique plus ancien que retention_days jours.

    Le dernier resultat de chaque controle (equipement, type, port) est toujours garde.
    Renvoie le nombre de lignes supprimees ; 0 jour desactive la purge.
    """
    if retention_days <= 0:
        return 0
    latest = select(func.max(Check.id)).group_by(Check.device_id, Check.check_type, Check.port)
    deleted = db.session.execute(
        delete(Check).where(
            Check.checked_at < utcnow() - timedelta(days=retention_days),
            Check.id.not_in(latest),
        )
    ).rowcount
    db.session.commit()
    return deleted
