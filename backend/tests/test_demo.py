import ipaddress

import pytest
from sqlalchemy.exc import IntegrityError

from app import checks, demo
from app.extensions import db
from app.models import Check, Device, DeviceVlan, Site, User, Vlan
from app.routes.devices import FIELDS, _parse_form

OK = {"result": "success", "response_time_ms": 1.0, "message": "ok"}
FAIL = {"result": "failure", "response_time_ms": None, "message": "pas de reponse"}
ANSWERING = {checks.LOOPBACK, "1.1.1.1"}


def run_demo_data(app):
    return app.test_cli_runner().invoke(args=["demo-data"])


@pytest.fixture
def pings(monkeypatch):
    """Seuls le serveur lui-meme et le resolveur public repondent, comme dans un vrai deploiement."""
    monkeypatch.setattr(checks, "check_icmp", lambda ip: OK if str(ip) in ANSWERING else FAIL)


def test_demo_data_fills_an_empty_base(app, pings):
    result = run_demo_data(app)
    assert result.exit_code == 0, result.output
    assert "3 sites, 9 VLAN, 12 équipements" in result.output
    assert "Premier ping : 2 en ligne, 10 hors ligne" in result.output
    assert Site.query.count() == 3 and Vlan.query.count() == 9 and Device.query.count() == 12
    assert Check.query.count() == 12  # un vrai premier ping, pas d'historique invente
    assert User.query.count() == 0  # aucun compte : l'administrateur cree le sien


def test_demo_data_refuses_a_base_with_sites(app, pings):
    db.session.add(Site(site_name="Kourou"))
    db.session.commit()
    result = run_demo_data(app)
    assert result.exit_code == 1 and "déjà des sites" in result.output
    assert Site.query.count() == 1 and Device.query.count() == 0


def test_demo_data_keeps_the_data_when_ping_is_broken(app, monkeypatch):
    monkeypatch.setattr(checks, "check_icmp", lambda ip: FAIL)  # meme 127.0.0.1 ne repond pas
    result = run_demo_data(app)
    assert result.exit_code == 0 and "Premier ping impossible" in result.output
    assert Device.query.count() == 12 and Check.query.count() == 0


def test_demo_devices_follow_the_portal_rules(app, pings):
    run_demo_data(app)
    for device in Device.query.all():
        form = {field: str(getattr(device, field) or "") for field in FIELDS}
        assert _parse_form(form)[1] == [], device.hostname


def test_demo_devices_sit_in_their_vlans(app, pings):
    run_demo_data(app)
    fictive = Device.query.filter(Device.hostname.in_([d[0] for d in demo.FICTIVE_DEVICES])).all()
    assert len(fictive) == len(demo.FICTIVE_DEVICES)
    for device in fictive:
        ip = ipaddress.ip_address(str(device.ip_address))
        management = [l.vlan for l in device.vlan_links if l.is_management]
        assert len(management) == 1, device.hostname  # chaque equipement est administrable
        assert ip in ipaddress.ip_network(str(management[0].subnet)), device.hostname
        assert ipaddress.ip_network(f"{ip}/24", strict=False) in {
            ipaddress.ip_network("192.0.2.0/24"), ipaddress.ip_network("198.51.100.0/24"),
            ipaddress.ip_network("203.0.113.0/24"),
        }  # plages de documentation : jamais l'adresse d'un vrai equipement


def test_demo_devices_belong_to_the_first_admin(app, pings):
    admin = User(login="prof", email="prof@iut.test", role="admin")
    admin.set_password("MotDePasseProf2026")
    db.session.add(admin)
    db.session.commit()
    run_demo_data(app)
    assert {d.created_by_id for d in Device.query.all()} == {admin.id}
    assert User.query.count() == 1


def test_demo_data_twice_at_the_same_time_adds_nothing(app, monkeypatch):
    def concurrent_commit():
        raise IntegrityError("INSERT", {}, Exception("uq_sites_name"))

    monkeypatch.setattr(db.session, "commit", concurrent_commit)
    with pytest.raises(demo.DemoDataError, match="autre commande"):
        demo.load_demo_data()
    monkeypatch.undo()
    assert Site.query.count() == 0 and DeviceVlan.query.count() == 0
