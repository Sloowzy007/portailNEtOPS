"""Cas limites : ordre des resultats, historique, fenetre des alertes, droits admin, CLI."""
from datetime import timedelta

import pytest
from flask_login import login_user
from sqlalchemy.exc import SQLAlchemyError

from app import checks
from app.extensions import db
from app.models import Alert, Check, Device, Site, User, as_utc, utcnow
from app.routes import users as users_routes
from app.stats import dashboard_stats, latest_checks

OK = {"result": "success", "response_time_ms": 1.0, "message": "ok"}
FAIL = {"result": "failure", "response_time_ms": None, "message": "pas de reponse"}
PASSWORD = "un-mot-de-passe-long"


@pytest.fixture
def device(app):
    site = Site(site_name="Cayenne")
    db.session.add(site)
    db.session.flush()
    item = Device(hostname="sw-1", ip_address="10.0.0.1", device_type="switch", site_id=site.id)
    db.session.add(item)
    db.session.commit()
    return item


def ping(device, outcome):
    return checks.record_check(device, "icmp", outcome)


def age(check, **delta):
    check.checked_at = utcnow() - timedelta(**delta)
    db.session.commit()
    return check


def scheduled(monkeypatch, outcome, pinged_at):
    monkeypatch.setattr(checks, "ensure_ping_works", lambda: None)
    monkeypatch.setattr(checks, "_scheduled_ping", lambda target: (outcome, pinged_at))


# --- ordre des resultats des controles automatiques ---------------------------------------

def test_scheduled_ping_keeps_the_time_it_ran(device, monkeypatch):
    ran_at = utcnow() - timedelta(seconds=30)
    scheduled(monkeypatch, OK, ran_at)
    checks.run_scheduled_checks()
    assert as_utc(Check.query.one().checked_at) == ran_at


def test_result_older_than_a_manual_ping_is_ignored(device, monkeypatch):
    ping(device, FAIL)
    ping(device, FAIL)
    assert Alert.query.one().resolved_at is None
    scheduled(monkeypatch, OK, utcnow() - timedelta(minutes=1))
    assert checks.run_scheduled_checks()["skipped"] == 1
    assert Check.query.count() == 2 and Alert.query.one().resolved_at is None


def test_result_for_a_changed_ip_is_ignored(device, monkeypatch):
    def change_ip_during_the_round():
        device.ip_address = "10.9.9.9"
        db.session.commit()

    monkeypatch.setattr(checks, "ensure_ping_works", change_ip_during_the_round)
    monkeypatch.setattr(checks, "check_icmp", lambda ip: OK)
    assert checks.run_scheduled_checks()["skipped"] == 1
    assert Check.query.count() == 0


def test_alert_error_keeps_the_saved_check(device, monkeypatch):
    def broken(*args, **kwargs):
        raise SQLAlchemyError("blocage de la base")

    monkeypatch.setattr(checks, "update_alert", broken)
    check = ping(device, FAIL)
    assert check.id is not None and Check.query.count() == 1


# --- fenetre des echecs consecutifs ---------------------------------------------------------

def test_old_failure_does_not_count_toward_an_alert(device):
    age(ping(device, FAIL), days=300)
    second = ping(device, FAIL)
    assert Alert.query.count() == 0
    ping(device, FAIL)
    assert as_utc(Alert.query.one().opened_at) == as_utc(second.checked_at)


# --- historique et etat actuel ---------------------------------------------------------------

def test_purge_keeps_the_latest_result_of_each_control(device):
    age(ping(device, OK), days=200)
    latest_ping_id = ping(device, OK).id
    lone_port_id = age(checks.record_check(device, "tcp", OK, port=22), days=200).id
    assert checks.purge_old_checks(90) == 1
    assert {c.id for c in Check.query.all()} == {latest_ping_id, lone_port_id}


def test_purge_can_be_disabled(device):
    age(ping(device, OK), days=400)
    ping(device, OK)
    assert checks.purge_old_checks(0) == 0 and Check.query.count() == 2


def test_purge_command(app, device):
    age(ping(device, OK), days=400)
    ping(device, OK)
    result = app.test_cli_runner().invoke(args=["purge-checks"])
    assert result.exit_code == 0 and "1 contrôle(s) supprimé(s)" in result.output


def test_old_service_result_leaves_the_current_state(device):
    age(checks.record_check(device, "tcp", FAIL, port=23), hours=25)
    ping(device, OK)
    assert [c.check_type for c in latest_checks([device.id])[device.id]] == ["icmp"]
    assert dashboard_stats()["by_control"][2] == ("tcp", 0, 0, 1)
    assert dashboard_stats()["down_devices"] == []


def test_tcp_summary_counts_devices_not_ports(device):
    db.session.add(Device(hostname="sw-2", ip_address="10.0.0.2", device_type="switch", site_id=device.site_id))
    db.session.commit()
    for port in (22, 80, 443):
        checks.record_check(device, "tcp", FAIL, port=port)
    assert dashboard_stats()["by_control"][2] == ("tcp", 0, 1, 1)


# --- droits administrateur --------------------------------------------------------------------

@pytest.fixture
def admins(app):
    accounts = []
    for login in ("root", "other"):
        user = User(login=login, email=f"{login}@x.fr", role="admin")
        user.set_password("secret123")
        db.session.add(user)
        accounts.append(user)
    db.session.commit()
    return accounts


def test_admin_who_lost_rights_cannot_remove_another_admin(app, admins, monkeypatch):
    root, other = admins
    client = app.test_client()
    client.post("/login", data={"login": "root", "password": "secret123"})
    monkeypatch.setattr(users_routes, "_author_is_still_admin", lambda: False)
    assert client.post(f"/users/{other.id}/edit", data={"email": "other@x.fr", "role": "user"}).status_code == 403
    assert client.post(f"/users/{other.id}/active").status_code == 403
    other = db.session.get(User, other.id)
    assert other.is_admin and other.is_active


def test_author_check_reads_the_current_database_state(app, admins):
    root, _ = admins
    with app.test_request_context():
        login_user(root)
        assert users_routes._author_is_still_admin()
        root.role = "user"  # comme si un autre administrateur venait de le retrograder
        assert not users_routes._author_is_still_admin()


def test_simple_user_changes_need_no_lock(app, admins, monkeypatch):
    root, _ = admins
    simple = User(login="bob", email="bob@x.fr", role="user")
    simple.set_password("secret123")
    db.session.add(simple)
    db.session.commit()
    client = app.test_client()
    client.post("/login", data={"login": "root", "password": "secret123"})
    monkeypatch.setattr(users_routes, "_author_is_still_admin", lambda: pytest.fail("verrou inutile"))
    assert client.post(f"/users/{simple.id}/active").status_code == 302


# --- erreurs HTTP et ligne de commande --------------------------------------------------------

def test_405_lists_allowed_methods(client):
    response = client.get("/logout")
    assert response.status_code == 405 and "POST" in response.headers["Allow"]


def create_admin(app, login="admin", email="admin@x.fr", password=PASSWORD):
    return app.test_cli_runner().invoke(
        args=["create-admin", "--login", login, "--email", email, "--password", password]
    )


@pytest.mark.parametrize("over,text", [
    ({"login": "mon admin"}, "Identifiant invalide"),
    ({"email": "pas-un-email"}, "e-mail invalide"),
    ({"password": "court"}, "12 à 128"),
])
def test_create_admin_applies_account_rules(app, over, text):
    result = create_admin(app, **over)
    assert result.exit_code != 0 and text in result.output
    assert User.query.count() == 0


def test_create_admin_refuses_duplicates(app):
    assert create_admin(app).exit_code == 0
    result = create_admin(app)
    assert result.exit_code != 0 and "déjà utilisé" in result.output
    assert User.query.one().is_admin
