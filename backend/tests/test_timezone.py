from datetime import datetime, timezone

import pytest

from app import create_app
from app.config import DEFAULT_TIMEZONE, TestConfig
from app.extensions import db
from app.models import Check, Device, Site, User

CHECKED_AT = datetime(2026, 11, 18, 12, 4, 5, tzinfo=timezone.utc)


@pytest.fixture
def client_with_check(app):
    user = User(login="alice", email="alice@x.fr", role="user")
    user.set_password("secret123")
    site = Site(site_name="Paris")
    db.session.add_all([user, site])
    db.session.flush()
    device = Device(hostname="sw1", ip_address="10.0.0.1", device_type="switch", site_id=site.id)
    db.session.add(device)
    db.session.flush()
    db.session.add(Check(device_id=device.id, check_type="icmp", result="failure", checked_at=CHECKED_AT))
    db.session.commit()
    client = app.test_client()
    client.post("/login", data={"login": "alice", "password": "secret123"})
    return client, device.id


def test_default_timezone_is_french_guiana():
    assert DEFAULT_TIMEZONE == "America/Cayenne"


def test_utc_date_is_converted(app):
    local_time = app.jinja_env.filters["local_time"]
    assert local_time(CHECKED_AT) == "18/11/2026 09:04"


def test_date_without_timezone_is_read_as_utc(app):
    local_time = app.jinja_env.filters["local_time"]
    assert local_time(CHECKED_AT.replace(tzinfo=None), "%H:%M:%S") == "09:04:05"


def test_conversion_can_change_the_day(app):
    local_time = app.jinja_env.filters["local_time"]
    assert local_time(datetime(2026, 1, 1, 1, 30, tzinfo=timezone.utc)) == "31/12/2025 22:30"


@pytest.mark.parametrize("path", ["/", "/devices/", "/devices/{id}"])
def test_pages_show_local_time(client_with_check, path):
    client, device_id = client_with_check
    html = client.get(path.format(id=device_id)).get_data(as_text=True)
    assert "18/11/2026 09:04" in html
    assert "18/11/2026 12:04" not in html


def test_timezone_is_configurable():
    class ParisConfig(TestConfig):
        TIMEZONE = "Europe/Paris"

    local_time = create_app(ParisConfig).jinja_env.filters["local_time"]
    assert local_time(CHECKED_AT) == "18/11/2026 13:04"


def test_invalid_timezone_stops_startup():
    class BadConfig(TestConfig):
        TIMEZONE = "Mars/Olympus"

    with pytest.raises(RuntimeError, match="APP_TIMEZONE"):
        create_app(BadConfig)
