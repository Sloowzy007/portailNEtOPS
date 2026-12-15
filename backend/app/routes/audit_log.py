"""Journal d'audit : consultation filtrable, reservee aux administrateurs."""
from flask import Blueprint, render_template, request
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from ..auth import admin_required
from ..extensions import db
from ..models import AuditLog
from ..validators import safe_page

bp = Blueprint("audit", __name__, url_prefix="/audit")

PER_PAGE = 50
ACTION_LABELS = {
    "login": "Connexion",
    "login_failed": "Échec de connexion",
    "create": "Création",
    "update": "Modification",
    "delete": "Suppression",
    "import": "Import CSV",
    "activate": "Compte activé",
    "deactivate": "Compte désactivé",
    "password_change": "Mot de passe modifié",
    "password_reset": "Mot de passe réinitialisé",
    "alert_opened": "Alerte ouverte",
    "alert_resolved": "Alerte résolue",
}


def _distinct(column):
    return db.session.scalars(select(column).where(column.is_not(None)).distinct().order_by(column)).all()


@bp.get("/")
@admin_required
def list_entries():
    action = request.args.get("action", "")
    table = request.args.get("table", "")
    page = safe_page(request.args.get("page", type=int))

    stmt = (
        select(AuditLog)
        .options(joinedload(AuditLog.user))
        .order_by(AuditLog.action_at.desc(), AuditLog.id.desc())
    )
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if table:
        stmt = stmt.where(AuditLog.target_table == table)

    pagination = db.paginate(stmt, page=page, per_page=PER_PAGE, error_out=False)
    args = {key: value for key, value in {"action": action, "table": table}.items() if value}
    return render_template(
        "audit/list.html", pagination=pagination, entries=pagination.items, labels=ACTION_LABELS,
        actions=_distinct(AuditLog.action), tables=_distinct(AuditLog.target_table),
        action=action, table=table, args=args,
    )
