"""Filtres et fonctions Jinja. Les dates sont stockees en UTC et affichees dans le fuseau configure."""
import json
from datetime import timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .alerts import open_alert_count
from .config import DEFAULT_TIMEZONE

RESULT_LABELS = {"success": "OK", "failure": "Échec"}


def result_label(result):
    return RESULT_LABELS.get(result, result)


def _load_timezone(name):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise RuntimeError(f"APP_TIMEZONE invalide : {name}") from exc


def register_filters(app):
    display_tz = _load_timezone(app.config.get("TIMEZONE") or DEFAULT_TIMEZONE)
    app.add_template_filter(result_label)

    @app.template_filter("local_time")
    def local_time(value, fmt="%d/%m/%Y %H:%M"):
        if value.tzinfo is None:  # SQLite rend des dates sans fuseau : elles sont en UTC
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(display_tz).strftime(fmt)

    @app.template_filter("pretty_json")
    def pretty_json(value):
        if not value:
            return ""
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    @app.context_processor
    def template_helpers():
        return {"open_alert_count": open_alert_count}
