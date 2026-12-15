"""Alertes : ouvertes quand un equipement ne repond plus au ping, fermees a son retour."""
from datetime import timedelta

from flask import current_app
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from .config import DEFAULT_ALERT_AFTER_FAILURES, DEFAULT_CHECK_INTERVAL
from .extensions import db
from .models import Alert, AuditLog, Check, Device

AVAILABILITY_CHECK = "icmp"  # le ping decide si un equipement est en ligne


def open_alert_count():
    return db.session.scalar(select(func.count(Alert.id)).where(Alert.resolved_at.is_(None)))


def open_alerts():
    return db.session.scalars(
        select(Alert)
        .options(joinedload(Alert.device).joinedload(Device.site))
        .where(Alert.resolved_at.is_(None))
        .order_by(Alert.opened_at.desc(), Alert.id.desc())
    ).all()


def open_alert_for(device_id):
    return db.session.scalar(select(Alert).where(Alert.device_id == device_id, Alert.resolved_at.is_(None)))


def _outage_start(device, check):
    """Date du premier echec recent depuis le dernier ping reussi, si le seuil d'alerte est atteint.

    Seuls les echecs proches comptent (quelques intervalles de controle) : un vieil echec
    isole ne doit ni declencher l'alerte, ni fausser sa date de debut.
    """
    config = current_app.config
    needed = max(1, config.get("ALERT_AFTER_FAILURES", DEFAULT_ALERT_AFTER_FAILURES))
    interval = max(10, config.get("CHECK_INTERVAL_SECONDS", DEFAULT_CHECK_INTERVAL))
    window = timedelta(seconds=interval * (needed + 1))
    availability = (Check.device_id == device.id, Check.check_type == AVAILABILITY_CHECK)
    last_success = select(func.max(Check.id)).where(*availability, Check.result == "success").scalar_subquery()
    failures, first_failure = db.session.execute(
        select(func.count(Check.id), func.min(Check.checked_at)).where(
            *availability,
            Check.result == "failure",
            Check.id > func.coalesce(last_success, 0),
            Check.checked_at >= check.checked_at - window,
        )
    ).one()
    return first_failure if failures >= needed else None


def _log(action, device, check):
    # l'auteur est celui du controle ; il est vide pour les controles automatiques
    db.session.add(AuditLog(
        user_id=check.user_id, action=action, target_table="devices", target_id=device.id,
        details={"hostname": device.hostname},
    ))


def update_alert(device, check):
    """Ouvre ou ferme l'alerte de l'equipement d'apres un controle deja enregistre."""
    if check.check_type != AVAILABILITY_CHECK:
        return
    alert = open_alert_for(device.id)
    if check.result == "success" and alert is not None:
        alert.resolved_at = check.checked_at
        _log("alert_resolved", device, check)
    elif check.result == "failure" and alert is None:
        outage_start = _outage_start(device, check)
        if outage_start is None:
            return
        db.session.add(Alert(device_id=device.id, opened_at=outage_start))
        _log("alert_opened", device, check)
    else:
        return
    try:
        db.session.commit()
    except IntegrityError:  # un autre processus vient d'ouvrir la meme alerte
        db.session.rollback()
