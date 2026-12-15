import pytest

from app.extensions import db
from app.models import AuditLog, User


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


def add_entry(action="create", table="devices", details=None):
    db.session.add(AuditLog(action=action, target_table=table, target_id=7, details=details))
    db.session.commit()


def test_journal_is_admin_only(app, client):
    assert client.get("/audit/").status_code == 302
    assert login_as(app, "alice", "user").get("/audit/").status_code == 403


def test_journal_lists_actions(admin):
    add_entry(details={"hostname": "sw-été"})
    html = admin.get("/audit/").get_data(as_text=True)
    assert "Création" in html and "devices n° 7" in html and "sw-été" in html
    assert "Connexion" in html  # la connexion de l'administrateur est journalisee


def test_journal_filters(admin):
    add_entry("create", "devices", {"nom": "premier"})
    add_entry("delete", "sites", {"nom": "second"})
    html = admin.get("/audit/", query_string={"action": "delete"}).get_data(as_text=True)
    assert "second" in html and "premier" not in html
    html = admin.get("/audit/", query_string={"table": "devices"}).get_data(as_text=True)
    assert "premier" in html and "second" not in html


def test_journal_escapes_details(admin):
    add_entry(details={"login": "<script>alert(1)</script>"})
    html = admin.get("/audit/").get_data(as_text=True)
    assert "<script>alert" not in html and "&lt;script&gt;" in html


def test_journal_is_paginated(admin):
    for index in range(60):
        add_entry(details={"numero": f"entree-{index:02d}"})
    first = admin.get("/audit/").get_data(as_text=True)
    second = admin.get("/audit/", query_string={"page": 2}).get_data(as_text=True)
    assert "entree-59" in first and "entree-00" not in first
    assert "entree-00" in second and "Page 2 / 2" in second
