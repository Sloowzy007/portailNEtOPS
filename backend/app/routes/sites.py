"""Sites : liste, creation, modification et suppression (un site contenant des equipements ne se supprime pas)."""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..audit import apply_changes, log_action
from ..auth import admin_required
from ..extensions import db
from ..models import Device, Site

bp = Blueprint("sites", __name__, url_prefix="/sites")

FIELDS = ("site_name", "location", "description")


def _parse(form, exclude_id=None):
    data = {key: form.get(key, "").strip() or None for key in FIELDS}
    name = data["site_name"]
    errors = []
    if not name or len(name) > 100:
        errors.append("Le nom du site est obligatoire (100 caractères maximum).")
    else:
        stmt = select(Site.id).where(Site.site_name == name)
        if exclude_id:
            stmt = stmt.where(Site.id != exclude_id)
        if db.session.scalar(stmt) is not None:
            errors.append("Un site avec ce nom existe déjà.")
    if data["location"] and len(data["location"]) > 200:
        errors.append("La localisation dépasse 200 caractères.")
    return data, errors


@bp.get("/")
@login_required
def list_sites():
    rows = db.session.execute(
        select(Site, func.count(Device.id)).outerjoin(Device).group_by(Site.id).order_by(Site.site_name)
    ).all()
    return render_template("sites/list.html", rows=rows)


@bp.post("/")
@admin_required
def create():
    data, errors = _parse(request.form)
    if errors:
        for error in errors:
            flash(error, "error")
    else:
        site = Site(**data)
        try:
            db.session.add(site)
            db.session.flush()
            log_action("create", "sites", site.id, {"site_name": site.site_name})
            db.session.commit()
            flash("Site créé.", "success")
        except IntegrityError:  # le meme nom vient d'etre cree par une autre requete
            db.session.rollback()
            flash("Un site avec ce nom existe déjà.", "error")
    return redirect(url_for("sites.list_sites"))


@bp.route("/<int:site_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(site_id):
    site = db.get_or_404(Site, site_id)
    if request.method == "GET":
        return render_template("sites/form.html", site=site, data={key: getattr(site, key) for key in FIELDS})

    data, errors = _parse(request.form, exclude_id=site.id)
    if not errors:
        changes = apply_changes(site, data, FIELDS)
        try:
            if changes:
                log_action("update", "sites", site.id, changes)
            db.session.commit()
            flash("Site modifié.", "success")
            return redirect(url_for("sites.list_sites"))
        except IntegrityError:
            db.session.rollback()
            errors = ["Un site avec ce nom existe déjà."]
    for error in errors:
        flash(error, "error")
    return render_template("sites/form.html", site=site, data=data)


@bp.post("/<int:site_id>/delete")
@admin_required
def delete(site_id):
    site = db.get_or_404(Site, site_id)
    if site.devices:
        flash("Impossible de supprimer un site qui contient des équipements.", "error")
        return redirect(url_for("sites.list_sites"))
    try:
        log_action("delete", "sites", site.id, {"site_name": site.site_name})
        db.session.delete(site)
        db.session.commit()
        flash("Site supprimé.", "success")
    except IntegrityError:
        db.session.rollback()
        flash("Suppression impossible.", "error")
    return redirect(url_for("sites.list_sites"))
