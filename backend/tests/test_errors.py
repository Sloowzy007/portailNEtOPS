import pytest

from app import checks, create_app
from app.config import TestConfig
from app.extensions import db
from app.models import AuditLog, Check, Device, Site, User


def login_as(app, login="root", role="admin"):
    user = User(login=login, email=f"{login}@x.fr", role=role)
    user.set_password("secret123")
    db.session.add(user)
    db.session.commit()
    client = app.test_client()
    client.post("/login", data={"login": login, "password": "secret123"})
    return client


@pytest.fixture
def admin(app):
    return login_as(app)


@pytest.fixture
def site(app):
    item = Site(site_name="Cayenne")
    db.session.add(item)
    db.session.commit()
    return item


def device_form(site, **over):
    data = {"hostname": "sw-01", "ip_address": "10.0.0.10", "device_type": "switch", "site_id": site.id}
    data.update(over)
    return data


def test_404_page_is_clear(admin):
    response = admin.get("/page-inconnue")
    html = response.get_data(as_text=True)
    assert response.status_code == 404 and "Page introuvable" in html and "Retour à l'accueil" in html


def test_403_page_is_clear(app):
    response = login_as(app, "alice", "user").get("/devices/new")
    assert response.status_code == 403 and "réservée aux administrateurs" in response.get_data(as_text=True)


def test_405_page_is_clear(client):
    response = client.post("/health")
    assert response.status_code == 405 and "Action non autorisée" in response.get_data(as_text=True)


def test_500_page_is_clear():
    class ServerConfig(TestConfig):
        TESTING = False
        PROPAGATE_EXCEPTIONS = False
        SECRET_KEY = "cle-de-test-suffisamment-longue-0123456789"

    server = create_app(ServerConfig)

    def crash():
        raise RuntimeError("detail-secret")

    server.add_url_rule("/panne", view_func=crash)
    response = server.test_client().get("/panne")
    html = response.get_data(as_text=True)
    assert response.status_code == 500 and "Erreur interne" in html and "detail-secret" not in html


def test_expired_form_shows_clear_page():
    class CsrfConfig(TestConfig):
        WTF_CSRF_ENABLED = True

    response = create_app(CsrfConfig).test_client().post("/login", data={"login": "a", "password": "b"})
    assert response.status_code == 400 and "Requête invalide" in response.get_data(as_text=True)


def test_nul_character_in_login_is_refused(client, app):
    response = client.post("/login", data={"login": "a\x00b", "password": "x"})
    assert response.status_code == 400 and "Requête invalide" in response.get_data(as_text=True)
    assert AuditLog.query.count() == 0


def test_nul_character_in_search_is_refused(admin):
    assert admin.get("/devices/?q=a%00b").status_code == 400


@pytest.mark.parametrize("field", ["hostname", "vendor", "description"])
def test_nul_character_in_device_form_is_refused(admin, site, field):
    assert admin.post("/devices/new", data=device_form(site, **{field: "a\x00b"})).status_code == 400
    assert Device.query.count() == 0


def test_nul_character_in_site_form_is_refused(admin):
    assert admin.post("/sites/", data={"site_name": "a\x00b"}).status_code == 400
    assert Site.query.count() == 0


@pytest.mark.parametrize("hostname", ["sw..paris", ".sw", "sw.", "-sw", "sw-", "sw 01", "é-sw", "a" * 64])
def test_invalid_hostname_rejected(admin, site, hostname):
    response = admin.post("/devices/new", data=device_form(site, hostname=hostname))
    assert response.status_code == 200 and "Nom invalide" in response.get_data(as_text=True)
    assert Device.query.count() == 0


@pytest.mark.parametrize("hostname", ["sw-01", "SW01", "SW_01", "sw1.paris.example.com", "a" * 63])
def test_valid_hostname_accepted(admin, site, hostname):
    assert admin.post("/devices/new", data=device_form(site, hostname=hostname)).status_code == 302


def test_existing_name_stays_editable(admin, site):
    device = Device(hostname="Switch Coeur", ip_address="10.0.0.2", device_type="switch", site_id=site.id)
    db.session.add(device)
    db.session.commit()
    data = device_form(site, hostname="Switch Coeur", ip_address="10.0.0.2", description="nouvelle")
    assert admin.post(f"/devices/{device.id}/edit", data=data).status_code == 302
    assert db.session.get(Device, device.id).description == "nouvelle"
    renamed = admin.post(f"/devices/{device.id}/edit", data={**data, "hostname": "Autre Nom"})
    assert "Nom invalide" in renamed.get_data(as_text=True)


def test_ipv6_zone_is_refused_for_device(admin, site):
    response = admin.post("/devices/new", data=device_form(site, ip_address="fe80::1%eth0"))
    assert response.status_code == 200 and "Adresse IP invalide" in response.get_data(as_text=True)
    assert Device.query.count() == 0


def test_plain_ipv6_is_accepted(admin, site):
    assert admin.post("/devices/new", data=device_form(site, ip_address="2001:db8::1")).status_code == 302


def test_ipv6_zone_is_refused_for_vlan(admin, site):
    data = {"vlan_number": "10", "site_id": site.id, "subnet": "fe80::%eth0/64"}
    response = admin.post("/vlans/new", data=data)
    assert response.status_code == 200 and "Sous-réseau invalide" in response.get_data(as_text=True)


@pytest.mark.parametrize("path", ["/devices/", "/audit/"])
@pytest.mark.parametrize("page", ["9" * 30, "0", "-5", "abc"])
def test_unusable_page_number_shows_first_page(admin, path, page):
    assert admin.get(path, query_string={"page": page}).status_code == 200


@pytest.mark.parametrize("hostname", ["sw..paris", "a" * 70])
def test_dns_check_reports_invalid_name(hostname):
    assert checks.check_dns(hostname)["result"] == "failure"


def test_dns_check_on_existing_invalid_name_does_not_crash(admin, site):
    device = Device(hostname="sw..paris", ip_address="10.0.0.2", device_type="switch", site_id=site.id)
    db.session.add(device)
    db.session.commit()
    response = admin.post(f"/devices/{device.id}/check", data={"check_type": "dns"}, follow_redirects=True)
    assert response.status_code == 200 and "invalide pour le DNS" in response.get_data(as_text=True)
    assert Check.query.one().result == "failure"


def test_admin_edits_site(admin, site):
    assert "Modifier" in admin.get("/sites/").get_data(as_text=True)
    assert admin.get(f"/sites/{site.id}/edit").status_code == 200
    data = {"site_name": "Kourou", "location": "Centre spatial", "description": ""}
    assert admin.post(f"/sites/{site.id}/edit", data=data).status_code == 302
    edited = db.session.get(Site, site.id)
    assert (edited.site_name, edited.location) == ("Kourou", "Centre spatial")
    details = AuditLog.query.filter_by(action="update", target_table="sites").one().details
    assert details["site_name"] == {"avant": "Cayenne", "apres": "Kourou"}


def test_site_edit_refuses_existing_name(admin, site):
    db.session.add(Site(site_name="Kourou"))
    db.session.commit()
    response = admin.post(f"/sites/{site.id}/edit", data={"site_name": "Kourou"})
    assert "existe déjà" in response.get_data(as_text=True)
    assert db.session.get(Site, site.id).site_name == "Cayenne"


def test_site_can_keep_its_name(admin, site):
    assert admin.post(f"/sites/{site.id}/edit", data={"site_name": "Cayenne"}).status_code == 302


def test_too_long_location_is_refused(admin):
    response = admin.post("/sites/", data={"site_name": "Kourou", "location": "x" * 201}, follow_redirects=True)
    assert "200 caractères" in response.get_data(as_text=True)
    assert Site.query.count() == 0


def test_site_edit_is_admin_only(app, site):
    client = login_as(app, "alice", "user")
    assert client.get(f"/sites/{site.id}/edit").status_code == 403
    assert client.post(f"/sites/{site.id}/edit", data={"site_name": "X"}).status_code == 403
