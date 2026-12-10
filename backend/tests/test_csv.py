import io

import pytest

from app.extensions import db
from app.models import AuditLog, Device, Site, User

HEADER = "hostname;ip_address;device_type;site;vendor;description\r\n"


def login_as(app, login, role):
    user = User(login=login, email=f"{login}@x.fr", role=role)
    user.set_password("secret123")
    db.session.add(user)
    db.session.commit()
    client = app.test_client()
    client.post("/login", data={"login": login, "password": "secret123"})
    return client


@pytest.fixture
def admin(app):
    return login_as(app, "root", "admin")


@pytest.fixture
def reader(app):
    return login_as(app, "alice", "user")


@pytest.fixture
def site(app):
    item = Site(site_name="Cayenne")
    db.session.add(item)
    db.session.commit()
    return item


def add_device(site, hostname="sw-1", ip="10.0.0.1", dtype="switch", **kw):
    device = Device(hostname=hostname, ip_address=ip, device_type=dtype, site_id=site.id, **kw)
    db.session.add(device)
    db.session.commit()
    return device


def upload(client, content, filename="equipements.csv"):
    if isinstance(content, str):
        content = content.encode("utf-8")
    return client.post(
        "/devices/import", data={"file": (io.BytesIO(content), filename)}, content_type="multipart/form-data",
    )


def test_export_is_readable_by_excel(reader, site):
    add_device(site, vendor="Cisco", description="cœur réseau")
    response = reader.get("/devices/export.csv")
    assert response.status_code == 200 and response.mimetype == "text/csv"
    assert "equipements.csv" in response.headers["Content-Disposition"]
    text = response.get_data().decode("utf-8")
    assert text.startswith("﻿hostname;ip_address;device_type;site;")
    assert "sw-1;10.0.0.1;switch;Cayenne;;Cisco;;;cœur réseau" in text


def test_export_requires_login(client):
    assert client.get("/devices/export.csv").status_code == 302


def test_export_follows_filters(reader, site):
    add_device(site, "sw-1", "10.0.0.1", "switch")
    add_device(site, "fw-1", "10.0.0.2", "firewall")
    text = reader.get("/devices/export.csv", query_string={"type": "firewall"}).get_data(as_text=True)
    assert "fw-1" in text and "sw-1" not in text


def test_export_neutralizes_formulas(reader, site):
    add_device(site, description="=HYPERLINK(1)")
    assert ";'=HYPERLINK(1)" in reader.get("/devices/export.csv").get_data(as_text=True)


def test_export_then_import_restores_devices(admin, site):
    add_device(site, vendor="Cisco", description="=note")
    exported = admin.get("/devices/export.csv").get_data()
    Device.query.delete()
    db.session.commit()
    assert upload(admin, exported).status_code == 302
    device = Device.query.one()
    assert (device.hostname, device.vendor, device.description) == ("sw-1", "Cisco", "=note")


def test_import_is_admin_only(reader, site):
    assert reader.get("/devices/import").status_code == 403
    assert upload(reader, HEADER + "sw-1;10.0.0.1;switch;Cayenne;;\r\n").status_code == 403
    assert Device.query.count() == 0


def test_import_creates_devices_and_logs_once(admin, site):
    content = HEADER + "sw-1;10.0.0.1;switch;Cayenne;Cisco;\r\nfw-1;10.0.0.2;firewall;Cayenne;;\r\n"
    assert upload(admin, content).status_code == 302
    assert Device.query.count() == 2
    assert AuditLog.query.filter_by(action="import").one().details == {"equipements": 2}


def test_import_accepts_commas_and_excel_encoding(admin, site):
    content = "hostname,ip_address,device_type,site,description\nsw-1,10.0.0.1,switch,Cayenne,réseau\n"
    assert upload(admin, content.encode("cp1252")).status_code == 302
    assert Device.query.one().description == "réseau"


@pytest.mark.parametrize("row,text", [
    ("sw..1;10.0.0.1;switch;Cayenne;;", "Nom invalide"),
    ("sw-1;999.0.0.1;switch;Cayenne;;", "Adresse IP invalide"),
    ("sw-1;fe80::1%eth0;switch;Cayenne;;", "Adresse IP invalide"),
    ("sw-1;10.0.0.1;toaster;Cayenne;;", "Type d"),
    ("sw-1;10.0.0.1;switch;Kourou;;", "Site inconnu : Kourou"),
])
def test_one_bad_line_cancels_the_whole_import(admin, site, row, text):
    content = HEADER + "ok-1;10.0.0.9;switch;Cayenne;;\r\n" + row + "\r\n"
    html = upload(admin, content).get_data(as_text=True)
    assert "Ligne 3" in html and text in html and "Import annulé" in html
    assert Device.query.count() == 0


def test_import_rejects_duplicates_in_file_and_database(admin, site):
    add_device(site, "existant", "10.0.0.5")
    content = HEADER + "a;10.0.0.1;switch;Cayenne;;\r\nb;10.0.0.1;switch;Cayenne;;\r\nc;10.0.0.5;switch;Cayenne;;\r\n"
    html = upload(admin, content).get_data(as_text=True)
    assert "deux fois dans le fichier" in html and "existe déjà" in html
    assert Device.query.count() == 1


@pytest.mark.parametrize("content,text", [
    ("", "vide"),
    ("hostname;site\r\nsw-1;Cayenne\r\n", "Colonnes obligatoires absentes"),
    (HEADER, "aucun équipement"),
    (b"hostname;ip_address;device_type;site\r\n\x00;;;\r\n", "non autorisés"),
])
def test_unusable_files_are_explained(admin, site, content, text):
    response = upload(admin, content)
    assert response.status_code == 200 and text in response.get_data(as_text=True)


def test_import_without_file(admin):
    response = admin.post("/devices/import", data={}, content_type="multipart/form-data")
    assert "Choisissez un fichier" in response.get_data(as_text=True)


def test_too_large_file_is_refused(admin):
    response = upload(admin, b"x" * (3 * 1024 * 1024))
    assert response.status_code == 413 and "Fichier trop volumineux" in response.get_data(as_text=True)


def test_leading_blank_lines_are_ignored(admin, site):
    content = "\r\n  \r\n" + HEADER + "sw-1;10.0.0.1;switch;Cayenne;;\r\n"
    assert upload(admin, content).status_code == 302
    assert Device.query.one().hostname == "sw-1"


def test_line_numbers_count_leading_blank_lines(admin, site):
    content = "\r\n\r\n" + HEADER + "sw-1;10.0.0.1;switch;Cayenne;;\r\nsw..2;10.0.0.2;switch;Cayenne;;\r\n"
    html = upload(admin, content).get_data(as_text=True)
    assert "Ligne 5 :" in html and "Corrigez ce nom dans le fichier" in html
    assert Device.query.count() == 0


def test_values_starting_with_an_apostrophe_survive_export_and_import(admin, site):
    add_device(site, vendor="'Cisco", description="'=1+1")
    exported = admin.get("/devices/export.csv").get_data()
    Device.query.delete()
    db.session.commit()
    assert upload(admin, exported).status_code == 302
    device = Device.query.one()
    assert (device.vendor, device.description) == ("'Cisco", "'=1+1")
