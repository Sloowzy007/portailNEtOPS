import pytest
from flask import g

from app.extensions import db
from app.models import AuditLog, User

PASSWORD = "un-mot-de-passe-long"


@pytest.fixture(autouse=True)
def reload_user_on_each_request(app):
    """Ces tests utilisent plusieurs clients dans un meme contexte : g ne doit pas garder le compte."""

    @app.before_request
    def forget_loaded_user():
        g.pop("_login_user", None)


def make_user(login, role="user", password="secret123"):
    user = User(login=login, email=f"{login}@x.fr", role=role)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def login_client(app, login, password="secret123"):
    client = app.test_client()
    client.post("/login", data={"login": login, "password": password})
    return client


def new_account(**over):
    data = {"login": "bob", "email": "bob@x.fr", "role": "user", "password": PASSWORD, "confirm_password": PASSWORD}
    data.update(over)
    return data


@pytest.fixture
def root(app):
    return make_user("root", "admin")


@pytest.fixture
def admin(app, root):
    return login_client(app, "root")


def is_logged_in(client):
    return client.get("/").status_code == 200


def test_session_identifier_reveals_nothing_of_the_hash(app, root):
    marker = root.get_id().split(":", 1)[1]
    assert marker not in root.password_hash and root.password_hash[-16:] not in root.get_id()
    app.config["SECRET_KEY"] = "autre-cle"
    assert root.get_id().split(":", 1)[1] != marker


def test_forged_session_marker_is_refused(app, root):
    from app.models import load_user

    assert load_user(root.get_id()).id == root.id
    assert load_user(f"{root.id}:{root.password_hash[-16:]}") is None
    assert load_user(str(root.id)) is None


def test_users_pages_are_admin_only(app, root):
    alice = make_user("alice")
    client = login_client(app, "alice")
    assert app.test_client().get("/users/").status_code == 302
    assert client.get("/users/").status_code == 403
    assert client.get("/users/new").status_code == 403
    assert client.post("/users/new", data=new_account()).status_code == 403
    assert client.post(f"/users/{root.id}/edit", data={"email": "x@x.fr", "role": "user"}).status_code == 403
    assert client.post(f"/users/{root.id}/password", data={}).status_code == 403
    assert client.post(f"/users/{root.id}/active").status_code == 403
    assert db.session.get(User, alice.id).role == "user" and db.session.get(User, root.id).is_active


def test_admin_creates_read_only_account(app, admin):
    assert admin.post("/users/new", data=new_account()).status_code == 302
    bob = User.query.filter_by(login="bob").one()
    assert bob.role == "user" and bob.check_password(PASSWORD)
    client = login_client(app, "bob", PASSWORD)
    assert is_logged_in(client) and client.get("/devices/new").status_code == 403
    assert "bob" in admin.get("/users/").get_data(as_text=True)


def test_password_is_not_written_in_audit_log(admin):
    admin.post("/users/new", data=new_account())
    log = AuditLog.query.filter_by(action="create", target_table="users").one()
    assert log.details == {"login": "bob", "role": "user"}


@pytest.mark.parametrize("over,text", [
    ({"login": "bob martin"}, "Identifiant invalide"),
    ({"login": "root"}, "Cet identifiant est déjà utilisé"),
    ({"email": "pas-un-email"}, "e-mail invalide"),
    ({"email": "root@x.fr"}, "Cet e-mail est déjà utilisé"),
    ({"role": "superadmin"}, "Rôle invalide"),
    ({"password": "court", "confirm_password": "court"}, "12 à 128"),
    ({"confirm_password": "autre-mot-de-passe"}, "ne correspondent pas"),
])
def test_invalid_account_rejected(admin, over, text):
    response = admin.post("/users/new", data=new_account(**over))
    assert response.status_code == 200 and text in response.get_data(as_text=True)
    assert User.query.filter_by(email="bob@x.fr").count() == 0


def test_admin_edits_account(admin):
    bob = make_user("bob")
    response = admin.post(f"/users/{bob.id}/edit", data={"email": "new@x.fr", "role": "admin"})
    assert response.status_code == 302
    bob = db.session.get(User, bob.id)
    assert bob.email == "new@x.fr" and bob.is_admin
    assert AuditLog.query.filter_by(action="update", target_table="users").one().details["role"]["apres"] == "admin"


def test_admin_cannot_change_own_role(admin, root):
    admin.post(f"/users/{root.id}/edit", data={"email": "root@x.fr", "role": "user"})
    assert db.session.get(User, root.id).is_admin


def test_admin_cannot_deactivate_self(admin, root):
    response = admin.post(f"/users/{root.id}/active", follow_redirects=True)
    assert "propre compte" in response.get_data(as_text=True)
    assert db.session.get(User, root.id).is_active


def test_deactivated_account_loses_access_and_can_return(app, admin):
    bob = make_user("bob")
    client = login_client(app, "bob")
    assert is_logged_in(client)
    admin.post(f"/users/{bob.id}/active")
    assert not is_logged_in(client)
    assert not is_logged_in(login_client(app, "bob"))
    admin.post(f"/users/{bob.id}/active")
    assert is_logged_in(login_client(app, "bob"))


def test_password_reset_closes_sessions(app, admin):
    bob = make_user("bob")
    client = login_client(app, "bob")
    admin.post(f"/users/{bob.id}/password", data={"password": PASSWORD, "confirm_password": PASSWORD})
    assert not is_logged_in(client)
    assert not is_logged_in(login_client(app, "bob"))
    assert is_logged_in(login_client(app, "bob", PASSWORD))
    assert AuditLog.query.filter_by(action="password_reset").count() == 1


def test_invalid_password_reset_changes_nothing(admin):
    bob = make_user("bob")
    admin.post(f"/users/{bob.id}/password", data={"password": "court", "confirm_password": "court"})
    assert db.session.get(User, bob.id).check_password("secret123")


def test_user_changes_own_password_and_stays_connected(app):
    make_user("bob")
    client = login_client(app, "bob")
    data = {"current_password": "secret123", "new_password": PASSWORD, "confirm_password": PASSWORD}
    assert client.post("/account/password", data=data).status_code == 302
    assert is_logged_in(client)
    assert is_logged_in(login_client(app, "bob", PASSWORD))


def test_wrong_current_password_is_refused(app):
    bob = make_user("bob")
    client = login_client(app, "bob")
    data = {"current_password": "mauvais", "new_password": PASSWORD, "confirm_password": PASSWORD}
    response = client.post("/account/password", data=data)
    assert "actuel est incorrect" in response.get_data(as_text=True)
    assert db.session.get(User, bob.id).check_password("secret123")
