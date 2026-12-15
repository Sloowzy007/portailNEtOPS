"""Equipements : liste (recherche/filtres), fiche, creation, modification, suppression, controles, CSV."""
from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import String, cast, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from .. import csv_devices
from ..alerts import open_alert_for
from ..audit import apply_changes, log_action
from ..auth import admin_required
from ..checks import CheckToolError, run_check
from ..extensions import db
from ..filters import result_label
from ..models import Check, Device, DeviceVlan, Site, Vlan
from ..stats import latest_checks
from ..validators import HOSTNAME_HELP, is_valid_hostname, normalize_ip, safe_page

bp = Blueprint("devices", __name__, url_prefix="/devices")

DEVICE_TYPES = ["switch", "router", "firewall", "server"]
CONCURRENT_CHANGE = "L'équipement vient d'être modifié par une autre action : rechargez la page et réessayez."
CHECK_TYPES = ["icmp", "dns", "tcp"]
PER_PAGE = 20
FIELDS = (
    "hostname", "ip_address", "device_type", "device_role",
    "vendor", "model", "os_version", "description", "site_id",
)
MAX_LEN = {"hostname": 100, "device_role": 50, "vendor": 50, "model": 100, "os_version": 100}


def _parse_form(form, current_hostname=None):
    """Valide le formulaire. Renvoie (donnees nettoyees, liste d'erreurs).

    Le format du nom n'est verifie que s'il change : un ancien nom reste modifiable.
    """
    raw = {k: form.get(k, "").strip() for k in FIELDS}
    errors = []

    for field, limit in MAX_LEN.items():
        if len(raw[field]) > limit:
            errors.append(f"Le champ {field} dépasse {limit} caractères.")
    if not raw["hostname"]:
        errors.append("Le nom (hostname) est obligatoire.")
    elif raw["hostname"] != current_hostname and not is_valid_hostname(raw["hostname"]):
        errors.append(HOSTNAME_HELP)

    try:
        raw["ip_address"] = normalize_ip(raw["ip_address"])
    except ValueError:
        errors.append("Adresse IP invalide.")

    if raw["device_type"] not in DEVICE_TYPES:
        errors.append("Type d'équipement invalide.")

    site = db.session.get(Site, int(raw["site_id"])) if raw["site_id"].isdecimal() else None
    if site is None:
        errors.append("Site invalide.")

    data = {k: (v or None) for k, v in raw.items()}
    data["hostname"] = raw["hostname"]
    data["site_id"] = site.id if site else None
    return data, errors


def _duplicate_errors(data, exclude_id=None):
    errors = []
    for field, label in (("ip_address", "adresse IP"), ("hostname", "nom")):
        stmt = select(Device.id).where(
            Device.site_id == data["site_id"], getattr(Device, field) == data[field]
        )
        if exclude_id:
            stmt = stmt.where(Device.id != exclude_id)
        if db.session.scalar(stmt) is not None:
            errors.append(f"Un équipement avec cette {label} existe déjà sur ce site.")
    return errors


def _render_form(device, data, errors=None):
    for e in errors or []:
        flash(e, "error")
    sites = db.session.scalars(select(Site).order_by(Site.site_name)).all()
    return render_template("devices/form.html", device=device, data=data, sites=sites, types=DEVICE_TYPES)


def _list_filters():
    return {
        "q": request.args.get("q", "").strip(),
        "device_type": request.args.get("type", ""),
        "site_id": request.args.get("site", type=int),
        "vendor": request.args.get("vendor", "").strip(),
        "vlan": request.args.get("vlan", type=int),
    }


def _device_query(q, device_type, site_id, vendor, vlan):
    stmt = (
        select(Device)
        .options(joinedload(Device.site), selectinload(Device.vlan_links).joinedload(DeviceVlan.vlan))
        .order_by(Device.hostname)
    )
    if q:
        stmt = stmt.where(or_(
            Device.hostname.icontains(q, autoescape=True),
            cast(Device.ip_address, String).icontains(q, autoescape=True),
            Device.vendor.icontains(q, autoescape=True),
            Device.model.icontains(q, autoescape=True),
            Device.description.icontains(q, autoescape=True),
        ))
    if device_type in DEVICE_TYPES:
        stmt = stmt.where(Device.device_type == device_type)
    if site_id:
        stmt = stmt.where(Device.site_id == site_id)
    if vendor:
        stmt = stmt.where(Device.vendor == vendor)
    if vlan:
        stmt = stmt.where(Device.vlan_links.any(DeviceVlan.vlan.has(Vlan.vlan_number == vlan)))
    return stmt


@bp.get("/")
@login_required
def list_devices():
    filters = _list_filters()
    page = safe_page(request.args.get("page", type=int))

    pagination = db.paginate(_device_query(**filters), page=page, per_page=PER_PAGE, error_out=False)
    vendors = db.session.scalars(
        select(Device.vendor).where(Device.vendor.is_not(None)).distinct().order_by(Device.vendor)
    ).all()
    sites = db.session.scalars(select(Site).order_by(Site.site_name)).all()
    args = {
        key: value for key, value in {
            "q": filters["q"], "type": filters["device_type"], "site": filters["site_id"],
            "vendor": filters["vendor"], "vlan": filters["vlan"],
        }.items() if value
    }

    return render_template(
        "devices/list.html", pagination=pagination, devices=pagination.items,
        last_checks=latest_checks([d.id for d in pagination.items]),
        types=DEVICE_TYPES, sites=sites, vendors=vendors, args=args, **filters,
    )


@bp.get("/export.csv")
@login_required
def export_csv():
    devices = db.session.scalars(_device_query(**_list_filters())).all()
    return Response(
        csv_devices.dump(devices), mimetype="text/csv",
        headers={"Content-Disposition": 'attachment; filename="equipements.csv"'},
    )


def _validate_import(rows):
    """Controle toutes les lignes ; renvoie (donnees valides, erreurs)."""
    site_ids = dict(db.session.execute(select(Site.site_name, Site.id)).all())
    seen, valid, errors = set(), [], []
    for line, row in rows:
        site_id = site_ids.get(row["site"])
        data, row_errors = _parse_form({**row, "site_id": str(site_id or "")})
        if site_id is None:
            row_errors = [e for e in row_errors if e != "Site invalide."]
            row_errors.append(f"Site inconnu : {row['site'] or '(vide)'}.")
        if HOSTNAME_HELP in row_errors:
            row_errors[row_errors.index(HOSTNAME_HELP)] = f"{HOSTNAME_HELP} Corrigez ce nom dans le fichier."
        if not row_errors:
            row_errors = _duplicate_errors(data)
            for field, label in (("ip_address", "adresse IP"), ("hostname", "nom")):
                key = (field, site_id, data[field])
                if key in seen:
                    row_errors.append(f"Cette {label} apparaît deux fois dans le fichier pour ce site.")
                seen.add(key)
        errors.extend(f"Ligne {line} : {error}" for error in row_errors)
        valid.append(data)
    return valid, errors


def _render_import(errors=()):
    return render_template(
        "devices/import.html", errors=errors, columns=csv_devices.COLUMNS, required=csv_devices.REQUIRED,
        types=DEVICE_TYPES, max_rows=csv_devices.MAX_ROWS,
    )


@bp.route("/import", methods=["GET", "POST"])
@admin_required
def import_csv():
    if request.method == "GET":
        return _render_import()

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return _render_import(["Choisissez un fichier CSV."])
    rows, errors = csv_devices.parse(upload.read())
    valid = []
    if not errors:
        valid, errors = _validate_import(rows)
    if errors:  # tout ou rien : une seule erreur et aucune ligne n'est importee
        return _render_import(errors)

    try:
        db.session.add_all(Device(created_by_id=current_user.id, **data) for data in valid)
        log_action("import", "devices", None, {"equipements": len(valid)})
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _render_import(["Import annulé : équipement en doublon ou données invalides."])
    flash(f"{len(valid)} équipement(s) importé(s).", "success")
    return redirect(url_for("devices.list_devices"))


def _control_states(device_id):
    """Dernier resultat par controle ; ICMP et DNS apparaissent meme sans resultat."""
    checks = latest_checks([device_id]).get(device_id, [])
    known = {c.check_type: c for c in checks if c.check_type != "tcp"}
    states = [("icmp", known.get("icmp")), ("dns", known.get("dns"))]
    states += [(f"tcp:{c.port}", c) for c in checks if c.check_type == "tcp"]
    return states


@bp.get("/<int:device_id>")
@login_required
def detail(device_id):
    device = db.get_or_404(Device, device_id)
    history = db.session.scalars(
        select(Check).where(Check.device_id == device.id).order_by(Check.checked_at.desc()).limit(20)
    ).all()
    links = sorted(device.vlan_links, key=lambda link: link.vlan.vlan_number)
    used = [link.vlan_id for link in links]
    available_vlans = db.session.scalars(
        select(Vlan).where(Vlan.site_id == device.site_id, Vlan.id.not_in(used)).order_by(Vlan.vlan_number)
    ).all()
    return render_template(
        "devices/detail.html", device=device, history=history, check_types=CHECK_TYPES,
        links=links, available_vlans=available_vlans,
        states=_control_states(device.id), open_alert=open_alert_for(device.id),
    )


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def create():
    if request.method == "GET":
        return _render_form(None, {})
    data, errors = _parse_form(request.form)
    if not errors:
        errors = _duplicate_errors(data)
    if errors:
        return _render_form(None, data, errors)

    device = Device(created_by_id=current_user.id, **data)
    try:
        db.session.add(device)
        db.session.flush()
        log_action("create", "devices", device.id, {"hostname": device.hostname, "ip_address": data["ip_address"]})
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _render_form(None, data, ["Équipement en doublon ou données invalides."])
    flash("Équipement créé.", "success")
    return redirect(url_for("devices.detail", device_id=device.id))


@bp.route("/<int:device_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(device_id):
    device = db.get_or_404(Device, device_id)
    if request.method == "GET":
        return _render_form(device, {k: getattr(device, k) for k in FIELDS})

    data, errors = _parse_form(request.form, current_hostname=device.hostname)
    if not errors and data["site_id"] != device.site_id and device.vlan_links:
        errors = ["Retirez d'abord les VLAN de l'équipement avant de changer son site."]
    if not errors:
        errors = _duplicate_errors(data, exclude_id=device.id)
    if errors:
        return _render_form(device, data, errors)

    changes = apply_changes(device, data, FIELDS)
    try:
        if changes:
            log_action("update", "devices", device.id, changes)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _render_form(device, data, ["Équipement en doublon ou données invalides."])
    flash("Équipement modifié.", "success")
    return redirect(url_for("devices.detail", device_id=device.id))


@bp.post("/<int:device_id>/delete")
@admin_required
def delete(device_id):
    device = db.get_or_404(Device, device_id)
    log_action("delete", "devices", device.id, {"hostname": device.hostname, "ip_address": str(device.ip_address)})
    db.session.delete(device)
    db.session.commit()
    flash("Équipement supprimé.", "success")
    return redirect(url_for("devices.list_devices"))


@bp.post("/<int:device_id>/check")
@admin_required
def check(device_id):
    device = db.get_or_404(Device, device_id)
    check_type = request.form.get("check_type", "")
    port = request.form.get("port", "").strip()

    if check_type not in CHECK_TYPES:
        flash("Type de contrôle invalide.", "error")
    elif check_type == "tcp" and not (port.isdecimal() and 1 <= int(port) <= 65535):
        flash("Port TCP invalide (1 à 65535).", "error")
    else:
        try:
            result = run_check(device, check_type, port=int(port) if check_type == "tcp" else None, user=current_user)
        except CheckToolError as exc:  # le serveur est en cause : rien n'est enregistre sur l'equipement
            flash(str(exc), "error")
        else:
            flash(f"Contrôle {check_type} : {result_label(result.result)} - {result.message}",
                  "success" if result.result == "success" else "error")
    return redirect(url_for("devices.detail", device_id=device.id))


def _vlan_link_or_404(device_id, link_id):
    link = db.get_or_404(DeviceVlan, link_id)
    if link.device_id != device_id:
        abort(404)
    return link


def _commit_or_rollback():
    """Enregistre ; si une requete simultanee a deja fait le meme changement, annule et previent."""
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash(CONCURRENT_CHANGE, "error")
        return False
    return True


def _clear_management(device_id):
    db.session.execute(
        update(DeviceVlan).where(DeviceVlan.device_id == device_id, DeviceVlan.is_management.is_(True))
        .values(is_management=False)
    )


@bp.post("/<int:device_id>/vlans")
@admin_required
def add_vlan(device_id):
    device = db.get_or_404(Device, device_id)
    vlan_id = request.form.get("vlan_id", "").strip()
    vlan = db.session.get(Vlan, int(vlan_id)) if vlan_id.isdecimal() else None
    interface = request.form.get("interface_name", "").strip()
    is_management = request.form.get("is_management") == "on"

    if vlan is None or vlan.site_id != device.site_id:
        flash("VLAN invalide pour le site de cet équipement.", "error")
    elif any(link.vlan_id == vlan.id for link in device.vlan_links):
        flash("Cet équipement est déjà dans ce VLAN.", "error")
    elif len(interface) > 50:
        flash("Le nom d'interface dépasse 50 caractères.", "error")
    else:
        if is_management:
            _clear_management(device.id)
        db.session.add(DeviceVlan(
            device_id=device.id, vlan_id=vlan.id, interface_name=interface or None, is_management=is_management,
        ))
        log_action("update", "devices", device.id, {"vlan": {"ajoute": vlan.vlan_number}})
        if _commit_or_rollback():
            flash(f"VLAN {vlan.vlan_number} associé.", "success")
    return redirect(url_for("devices.detail", device_id=device_id))


@bp.post("/<int:device_id>/vlans/<int:link_id>/delete")
@admin_required
def remove_vlan(device_id, link_id):
    link = _vlan_link_or_404(device_id, link_id)
    number = link.vlan.vlan_number
    log_action("update", "devices", device_id, {"vlan": {"retire": number}})
    db.session.delete(link)
    db.session.commit()
    flash(f"VLAN {number} retiré.", "success")
    return redirect(url_for("devices.detail", device_id=device_id))


@bp.post("/<int:device_id>/vlans/<int:link_id>/management")
@admin_required
def set_management_vlan(device_id, link_id):
    link = _vlan_link_or_404(device_id, link_id)
    _clear_management(device_id)  # un seul VLAN d'administration par équipement
    number = link.vlan.vlan_number
    link.is_management = True
    log_action("update", "devices", device_id, {"vlan_administration": {"apres": number}})
    if _commit_or_rollback():
        flash(f"VLAN {number} défini comme VLAN d'administration.", "success")
    return redirect(url_for("devices.detail", device_id=device_id))
