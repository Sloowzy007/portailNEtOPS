from flask import Blueprint, current_app, jsonify, render_template
from flask_login import login_required
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..stats import dashboard_stats

bp = Blueprint("main", __name__)


@bp.get("/health")
def health():
    """Etat du service pour Docker : 200 si la base repond, 503 sinon."""
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Base de donnees injoignable")
        return jsonify(status="error", database="indisponible"), 503
    return jsonify(status="ok", database="ok")


@bp.get("/")
@login_required
def index():
    return render_template("dashboard.html", stats=dashboard_stats())
