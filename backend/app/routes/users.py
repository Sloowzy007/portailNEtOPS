"""Comptes : liste, creation, modification, activation et mot de passe (reserve aux administrateurs).

Un administrateur ne peut ni se desactiver ni changer son propre role. Avant de retirer les
droits d'un autre administrateur, les comptes administrateurs sont verrouilles et on verifie
que l'auteur l'est toujours : deux administrateurs ne peuvent donc pas se retirer leurs droits
mutuellement au meme moment, et il reste toujours au moins un administrateur actif.
"""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..audit import apply_changes, log_action
from ..auth import admin_required
from ..extensions import db
from ..models import User
from ..validators import is_valid_email, is_valid_login, password_errors

bp = Blueprint("users", __name__, url_prefix="/users")

ROLES = ("user", "admin")
DUPLICATE_MESSAGE = "Cet identifiant ou cet e-mail est déjà utilisé."


def _email_and_role_errors(email, role, exclude_id=None):
    errors = []
    if not is_valid_email(email):
        errors.append("Adresse e-mail invalide.")
    else:
        stmt = select(User.id).where(User.email == email)
        if exclude_id:
            stmt = stmt.where(User.id != exclude_id)
        if db.session.scalar(stmt) is not None:
            errors.append("Cet e-mail est déjà utilisé.")
    if role not in ROLES:
        errors.append("Rôle invalide.")
    return errors


def _author_is_still_admin():
    """Verrouille les administrateurs actifs (PostgreSQL : SELECT ... FOR UPDATE) et verifie l'auteur."""
    admin_ids = db.session.scalars(
        select(User.id).where(User.role == "admin", User.is_active.is_(True)).with_for_update()
    ).all()
    return current_user.id in admin_ids


def _ensure_author_can_remove_admin_rights():
    if not _author_is_still_admin():
        db.session.rollback()
        abort(403)


def _render_form(user, data, errors=()):
    for error in errors:
        flash(error, "error")
    return render_template("users/form.html", user=user, data=data, roles=ROLES)


@bp.get("/")
@admin_required
def list_users():
    users = db.session.scalars(select(User).order_by(User.login)).all()
    return render_template("users/list.html", users=users)


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def create():
    if request.method == "GET":
        return _render_form(None, {"role": "user"})

    login = request.form.get("login", "").strip()
    email = request.form.get("email", "").strip()
    role = request.form.get("role", "")
    password = request.form.get("password", "")
    data = {"login": login, "email": email, "role": role}

    errors = _email_and_role_errors(email, role)
    if not is_valid_login(login):
        errors.append("Identifiant invalide : lettres, chiffres, point, tiret ou tiret bas (50 maximum).")
    elif db.session.scalar(select(User.id).where(User.login == login)) is not None:
        errors.append("Cet identifiant est déjà utilisé.")
    errors += password_errors(password, request.form.get("confirm_password", ""))
    if errors:
        return _render_form(None, data, errors)

    user = User(login=login, email=email, role=role)
    user.set_password(password)
    try:
        db.session.add(user)
        db.session.flush()
        log_action("create", "users", user.id, {"login": login, "role": role})
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _render_form(None, data, [DUPLICATE_MESSAGE])
    flash("Compte créé.", "success")
    return redirect(url_for("users.list_users"))


@bp.route("/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(user_id):
    user = db.get_or_404(User, user_id)
    if request.method == "GET":
        return _render_form(user, {"email": user.email, "role": user.role})

    email = request.form.get("email", "").strip()
    role = user.role if user.id == current_user.id else request.form.get("role", "")
    errors = _email_and_role_errors(email, role, exclude_id=user.id)
    if errors:
        return _render_form(user, {"email": email, "role": role}, errors)
    if user.is_admin and role != "admin":
        _ensure_author_can_remove_admin_rights()

    changes = apply_changes(user, {"email": email, "role": role}, ("email", "role"))
    try:
        if changes:
            log_action("update", "users", user.id, changes)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _render_form(user, {"email": email, "role": role}, [DUPLICATE_MESSAGE])
    flash("Compte modifié.", "success")
    return redirect(url_for("users.list_users"))


@bp.post("/<int:user_id>/password")
@admin_required
def reset_password(user_id):
    user = db.get_or_404(User, user_id)
    password = request.form.get("password", "")
    errors = password_errors(password, request.form.get("confirm_password", ""))
    if errors:
        for error in errors:
            flash(error, "error")
        return redirect(url_for("users.edit", user_id=user.id))
    user.set_password(password)
    log_action("password_reset", "users", user.id, {"login": user.login})
    db.session.commit()
    if user.id == current_user.id:
        return redirect(url_for("auth.login"))  # sa session vient d'etre invalidee
    flash("Mot de passe réinitialisé. Les sessions ouvertes de ce compte sont fermées.", "success")
    return redirect(url_for("users.list_users"))


@bp.post("/<int:user_id>/active")
@admin_required
def toggle_active(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("Vous ne pouvez pas désactiver votre propre compte.", "error")
        return redirect(url_for("users.list_users"))
    if user.is_admin and user.is_active:
        _ensure_author_can_remove_admin_rights()
    user.is_active = not user.is_active
    log_action("activate" if user.is_active else "deactivate", "users", user.id, {"login": user.login})
    db.session.commit()
    flash("Compte activé." if user.is_active else "Compte désactivé.", "success")
    return redirect(url_for("users.list_users"))
