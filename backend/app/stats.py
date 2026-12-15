"""Statistiques du tableau de bord et etat actuel des equipements.

En ligne / hors ligne = resultat du dernier ping (ICMP) ; sans ping, l'etat est "inconnu".
Les controles DNS et TCP sont suivis a part : un port ferme ne met pas l'equipement hors ligne,
et leurs resultats de plus de 24 heures ne comptent plus dans l'etat actuel (ils restent dans
l'historique de la fiche).

Le dernier resultat de chaque controle est lu en une seule agregation, partagee par tous
les indicateurs du tableau de bord.
"""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from .alerts import AVAILABILITY_CHECK, open_alerts
from .extensions import db
from .models import Check, Device, Site, as_utc, utcnow

RECENT_LIMIT = 10
DOWN_LIMIT = 10
SERVICE_RESULT_MAX_AGE = timedelta(hours=24)
CHECK_ORDER = {"icmp": 0, "dns": 1, "tcp": 2}


def _latest_results(device_ids=None):
    """Dernier controle par equipement, type et port, sans les resultats DNS/TCP trop anciens."""
    latest = select(func.max(Check.id).label("id")).group_by(Check.device_id, Check.check_type, Check.port)
    if device_ids is not None:
        latest = latest.where(Check.device_id.in_(device_ids))
    latest = latest.subquery()
    checks = db.session.scalars(select(Check).join(latest, Check.id == latest.c.id)).all()
    cutoff = utcnow() - SERVICE_RESULT_MAX_AGE
    return [c for c in checks if c.check_type == AVAILABILITY_CHECK or as_utc(c.checked_at) >= cutoff]


def _display_order(check):
    return CHECK_ORDER[check.check_type], check.port or 0


def latest_checks(device_ids):
    """Etat actuel des equipements demandes : {device_id: [Check, ...]} trie par controle."""
    if not device_ids:
        return {}
    result = {}
    for check in _latest_results(device_ids):
        result.setdefault(check.device_id, []).append(check)
    for checks in result.values():
        checks.sort(key=_display_order)
    return result


def _control_summary(current, total):
    """Par type de controle : equipements OK, en echec et non testes.

    Pour TCP, un equipement est en echec si l'un de ses ports l'est.
    """
    summary = []
    for check_type in CHECK_ORDER:
        failing = {}
        for check in current:
            if check.check_type == check_type:
                failing[check.device_id] = failing.get(check.device_id, False) or check.result == "failure"
        failed = sum(failing.values())
        summary.append((check_type, len(failing) - failed, failed, total - len(failing)))
    return summary


def _watch_list(current):
    """Pings en echec d'abord, puis echecs DNS/TCP, une ligne par equipement et par categorie."""
    failures = sorted(
        (c for c in current if c.result == "failure"),
        key=lambda c: (c.check_type != AVAILABILITY_CHECK, -as_utc(c.checked_at).timestamp(), -c.id),
    )
    seen, unique = set(), []
    for check in failures:
        key = (check.device_id, check.check_type == AVAILABILITY_CHECK)
        if key not in seen:
            seen.add(key)
            unique.append(check)
    shown = unique[:DOWN_LIMIT]
    devices = {
        d.id: d for d in db.session.scalars(select(Device).where(Device.id.in_({c.device_id for c in shown})))
    }
    return [(devices[c.device_id], c) for c in shown], max(0, len(unique) - DOWN_LIMIT)


def dashboard_stats():
    current = _latest_results()
    ping = {c.device_id: c.result for c in current if c.check_type == AVAILABILITY_CHECK}
    devices = db.session.execute(select(Device.id, Device.site_id, Device.device_type)).all()

    up = sum(1 for d in devices if ping.get(d.id) == "success")
    down = sum(1 for d in devices if ping.get(d.id) == "failure")
    checked = up + down

    by_type, by_site = {}, {}
    for device in devices:
        failed = ping.get(device.id) == "failure"
        for bucket, key in ((by_type, device.device_type), (by_site, device.site_id)):
            total, bad = bucket.get(key, (0, 0))
            bucket[key] = (total + 1, bad + failed)

    site_names = dict(db.session.execute(select(Site.id, Site.site_name)).all())
    down_devices, watch_hidden = _watch_list(current)

    recent = db.session.scalars(
        select(Check)
        .options(joinedload(Check.device), joinedload(Check.user))
        .order_by(Check.checked_at.desc(), Check.id.desc())
        .limit(RECENT_LIMIT)
    ).all()

    return {
        "total": len(devices),
        "up": up,
        "down": down,
        "unknown": len(devices) - checked,
        "availability": round(100 * up / checked, 1) if checked else None,
        "by_type": sorted((t, n, d) for t, (n, d) in by_type.items()),
        "by_site": sorted((site_names.get(s, "?"), n, d) for s, (n, d) in by_site.items()),
        "by_control": _control_summary(current, len(devices)),
        "alerts": open_alerts(),
        "down_devices": down_devices,
        "watch_hidden": watch_hidden,
        "recent": recent,
    }
