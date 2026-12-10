from datetime import timedelta

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app import checks
from app import cli as cli_module
from app.extensions import db
from app.models import Alert, AuditLog, Check, Device, Site, User, utcnow
from app.stats import DOWN_LIMIT, dashboard_stats, latest_checks

OK = {"result": "success", "response_time_ms": 1.0, "message": "ok"}
FAIL = {"result": "failure", "response_time_ms": None, "message": "pas de reponse"}


def only_loopback_answers(ip):
    return OK if ip == checks.LOOPBACK else FAIL


@pytest.fixture
def device(app):
    site = Site(site_name="Cayenne")
    db.session.add(site)
    db.session.flush()
    dev = Device(hostname="sw-1", ip_address="10.0.0.1", device_type="switch", site_id=site.id)
    db.session.add(dev)
    db.session.commit()
    return dev


def ping(device, outcome):
    return checks.record_check(device, "icmp", outcome)


def logged_client(app):
    user = User(login="alice", email="alice@x.fr", role="user")
    user.set_password("secret123")
    db.session.add(user)
    db.session.commit()
    client = app.test_client()
    client.post("/login", data={"login": "alice", "password": "secret123"})
    return client


def test_single_failure_opens_no_alert(device):
    ping(device, FAIL)
    assert Alert.query.count() == 0


def test_consecutive_failures_open_one_alert(device):
    for _ in range(3):
        ping(device, FAIL)
    alert = Alert.query.one()
    assert alert.device_id == device.id and alert.resolved_at is None
    log = AuditLog.query.filter_by(action="alert_opened").one()
    assert log.user_id is None and log.target_id == device.id


def test_failure_after_success_does_not_count_old_failures(device):
    ping(device, FAIL)
    ping(device, OK)
    ping(device, FAIL)
    assert Alert.query.count() == 0


def test_success_resolves_alert_and_new_outage_opens_another(device):
    ping(device, FAIL)
    ping(device, FAIL)
    ping(device, OK)
    assert Alert.query.one().resolved_at is not None
    assert AuditLog.query.filter_by(action="alert_resolved").count() == 1
    ping(device, FAIL)
    ping(device, FAIL)
    assert Alert.query.count() == 2


def test_tcp_failure_opens_no_alert(device):
    for _ in range(3):
        checks.record_check(device, "tcp", FAIL, port=443)
    assert Alert.query.count() == 0


def test_deleting_device_removes_alerts(device):
    ping(device, FAIL)
    ping(device, FAIL)
    db.session.delete(device)
    db.session.commit()
    assert Alert.query.count() == 0


def test_scheduled_checks_ping_every_device(device, monkeypatch):
    db.session.add(Device(hostname="sw-2", ip_address="10.0.0.2", device_type="switch", site_id=device.site_id))
    db.session.commit()
    monkeypatch.setattr(checks, "check_icmp", lambda ip: OK if ip in ("10.0.0.1", checks.LOOPBACK) else FAIL)
    assert checks.run_scheduled_checks() == {"success": 1, "failure": 1, "errors": 0, "skipped": 0}
    assert Check.query.count() == 2
    assert all(c.user_id is None and c.check_type == "icmp" for c in Check.query.all())


def test_scheduled_checks_without_device(app):
    assert checks.run_scheduled_checks() == {"success": 0, "failure": 0, "errors": 0, "skipped": 0}


def test_run_checks_command(app, device, monkeypatch):
    monkeypatch.setattr(checks, "check_icmp", only_loopback_answers)
    result = app.test_cli_runner().invoke(args=["run-checks"])
    assert result.exit_code == 0 and "1 hors ligne" in result.output


def test_broken_ping_records_nothing_during_a_round(app, device, monkeypatch):
    monkeypatch.setattr(checks, "check_icmp", lambda ip: FAIL)
    for _ in range(3):
        assert cli_module.scheduler_round(app) is None
    assert Check.query.count() == 0 and Alert.query.count() == 0
    assert app.test_cli_runner().invoke(args=["run-checks"]).exit_code == 1


def test_missing_ping_command_is_a_server_problem(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError("ping")

    monkeypatch.setattr(checks.subprocess, "run", missing)
    with pytest.raises(checks.CheckToolError):
        checks.check_icmp("10.0.0.1")


def test_manual_ping_with_broken_tool_records_nothing(app, device, monkeypatch):
    admin = User(login="root", email="root@x.fr", role="admin")
    admin.set_password("secret123")
    db.session.add(admin)
    db.session.commit()
    client = app.test_client()
    client.post("/login", data={"login": "root", "password": "secret123"})
    monkeypatch.setattr(checks, "check_icmp", lambda ip: FAIL)
    response = client.post(f"/devices/{device.id}/check", data={"check_type": "icmp"}, follow_redirects=True)
    assert "ne fonctionne pas sur le serveur" in response.get_data(as_text=True)
    assert Check.query.count() == 0


def add_second_device(device):
    other = Device(hostname="sw-2", ip_address="10.0.0.2", device_type="switch", site_id=device.site_id)
    db.session.add(other)
    db.session.commit()
    return other


def test_database_error_on_one_device_keeps_the_others(device, monkeypatch):
    add_second_device(device)
    record = checks.record_check

    def flaky(target, *args, **kwargs):
        if target.hostname == "sw-1":
            raise SQLAlchemyError("panne ponctuelle")
        return record(target, *args, **kwargs)

    monkeypatch.setattr(checks, "check_icmp", lambda ip: OK)
    monkeypatch.setattr(checks, "record_check", flaky)
    assert checks.run_scheduled_checks() == {"success": 1, "failure": 0, "errors": 1, "skipped": 0}
    assert Check.query.one().device.hostname == "sw-2"


def test_ping_error_on_one_device_keeps_the_others(device, monkeypatch):
    add_second_device(device)

    def ping_once(ip):
        if ip == "10.0.0.1":
            raise checks.CheckToolError("plus de ressources")
        return OK

    monkeypatch.setattr(checks, "check_icmp", ping_once)
    assert checks.run_scheduled_checks() == {"success": 1, "failure": 0, "errors": 1, "skipped": 0}


def test_alert_starts_at_first_failure(device):
    first = ping(device, FAIL)
    first.checked_at = utcnow() - timedelta(minutes=5)
    db.session.commit()
    expected = first.checked_at
    ping(device, FAIL)
    assert Alert.query.one().opened_at == expected


def test_failures_before_a_success_do_not_set_alert_start(device):
    ping(device, FAIL)
    ping(device, OK)
    first = ping(device, FAIL)
    ping(device, FAIL)
    assert Alert.query.one().opened_at == first.checked_at


def test_manual_ping_alert_is_attributed_to_its_author(device):
    admin = User(login="root", email="root@x.fr", role="admin")
    admin.set_password("secret123")
    db.session.add(admin)
    db.session.commit()
    checks.record_check(device, "icmp", FAIL, user=admin)
    checks.record_check(device, "icmp", FAIL, user=admin)
    checks.record_check(device, "icmp", OK, user=admin)
    for action in ("alert_opened", "alert_resolved"):
        assert AuditLog.query.filter_by(action=action).one().user_id == admin.id


def test_old_service_failure_leaves_the_watch_list(device):
    old = checks.record_check(device, "tcp", FAIL, port=9999)
    old.checked_at = utcnow() - timedelta(hours=25)
    db.session.commit()
    assert dashboard_stats()["down_devices"] == []


def test_old_ping_failure_stays_on_the_watch_list(device):
    old = ping(device, FAIL)
    old.checked_at = utcnow() - timedelta(days=3)
    db.session.commit()
    assert [c.id for _, c in dashboard_stats()["down_devices"]] == [old.id]


def test_closed_ports_cannot_hide_other_devices(device):
    other = add_second_device(device)
    ping(other, FAIL)
    for port in range(1, DOWN_LIMIT + 3):
        checks.record_check(device, "tcp", FAIL, port=port)
    rows = dashboard_stats()["down_devices"]
    assert [d.hostname for d, _ in rows] == ["sw-2", "sw-1"]
    assert rows[0][1].check_type == "icmp"


def test_watch_list_reports_hidden_rows(device):
    for index in range(DOWN_LIMIT + 2):
        extra = Device(hostname=f"h{index}", ip_address=f"10.1.0.{index + 1}", device_type="switch", site_id=device.site_id)
        db.session.add(extra)
        db.session.commit()
        ping(extra, FAIL)
    stats = dashboard_stats()
    assert len(stats["down_devices"]) == DOWN_LIMIT and stats["watch_hidden"] == 2


def test_scheduler_survives_an_error(app, monkeypatch):
    def fail():
        raise RuntimeError("base indisponible")

    monkeypatch.setattr(cli_module, "run_scheduled_checks", fail)
    assert cli_module.scheduler_round(app) is None


def test_pages_show_open_alert(app, device):
    ping(device, FAIL)
    ping(device, FAIL)
    client = logged_client(app)
    dashboard = client.get("/").get_data(as_text=True)
    assert "Alertes en cours (1)" in dashboard and 'class="nav-count"' in dashboard
    assert "Alerte en cours" in client.get(f"/devices/{device.id}").get_data(as_text=True)


@pytest.mark.parametrize("platform,expected", [("darwin", "3000"), ("linux", "3")])
def test_ping_wait_depends_on_system(monkeypatch, platform, expected):
    monkeypatch.setattr(checks.sys, "platform", platform)
    assert checks._ping_wait(3) == expected


def test_closed_port_keeps_device_online(device):
    ping(device, OK)
    checks.record_check(device, "tcp", FAIL, port=443)
    stats = dashboard_stats()
    assert (stats["up"], stats["down"], stats["availability"]) == (1, 0, 100.0)
    assert [(d.hostname, c.port) for d, c in stats["down_devices"]] == [("sw-1", 443)]


def test_device_without_ping_is_unknown(device):
    checks.record_check(device, "tcp", OK, port=22)
    stats = dashboard_stats()
    assert (stats["up"], stats["down"], stats["unknown"]) == (0, 0, 1)


def test_summary_by_control(device):
    ping(device, OK)
    checks.record_check(device, "tcp", OK, port=22)
    checks.record_check(device, "tcp", FAIL, port=443)
    assert dashboard_stats()["by_control"] == [("icmp", 1, 0, 0), ("dns", 0, 0, 1), ("tcp", 0, 1, 0)]


def test_latest_checks_keep_one_result_per_type_and_port(device):
    ping(device, FAIL)
    ping(device, OK)
    checks.record_check(device, "tcp", OK, port=443)
    checks.record_check(device, "tcp", FAIL, port=22)
    found = latest_checks([device.id])[device.id]
    assert [(c.check_type, c.port, c.result) for c in found] == [
        ("icmp", None, "success"), ("tcp", 22, "failure"), ("tcp", 443, "success"),
    ]


def test_pages_show_state_by_control(app, device):
    ping(device, OK)
    checks.record_check(device, "tcp", FAIL, port=443)
    client = logged_client(app)
    listing = client.get("/devices/").get_data(as_text=True)
    assert "icmp : OK" in listing and "tcp:443 : Échec" in listing
    detail = client.get(f"/devices/{device.id}").get_data(as_text=True)
    assert "tcp:443" in detail and "aucun résultat sur 24 h" in detail  # DNS jamais lance
