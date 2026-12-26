"""Authentication and authorization regression tests."""

from app.extensions import db
from app.models import User


def test_landing_page_loads(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"ResolveDesk" in resp.data
    assert b"@sasi.ac.in" in resp.data


def test_valid_and_invalid_login_and_logout_no_otp(client, sample_users):
    bad = client.post(
        "/login",
        data={"email": "alice@sasi.ac.in", "password": "WrongPassword1"},
    )
    assert bad.status_code == 401
    assert b"Invalid email address or password" in bad.data

    good = client.post(
        "/login",
        data={"email": "alice@sasi.ac.in", "password": "StrongPass1", "remember": "on"},
        follow_redirects=True,
    )
    assert good.status_code == 200
    assert b"Welcome back, Alice" in good.data

    out = client.post("/logout", follow_redirects=True)
    assert out.status_code == 200
    assert b"signed out safely" in out.data
    assert client.get("/login").status_code == 200


def test_legacy_admin_login_preserved_without_email_verified(client, sample_users):
    resp = client.post(
        "/login",
        data={"email": "admin@resolvedesk.local", "password": "AdminPass9"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Operations Overview" in resp.data


def test_unauthorized_access_redirects(client):
    for path in (
        "/user/dashboard",
        "/complaints/",
        "/complaints/new",
        "/admin/dashboard",
        "/admin/departments",
        "/admin/reports/",
    ):
        resp = client.get(path)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]


def test_user_cannot_access_admin_routes(client, sample_users):
    client.post("/login", data={"email": "alice@sasi.ac.in", "password": "StrongPass1"})
    for path in ("/admin/dashboard", "/admin/complaints", "/admin/departments", "/admin/users", "/admin/reports/"):
        resp = client.get(path)
        assert resp.status_code == 403


def test_deactivated_user_cannot_login(client, app, sample_users):
    with app.app_context():
        u = User.query.filter_by(email="bob@sasi.ac.in").first()
        u.is_active = False
        db.session.commit()

    resp = client.post("/login", data={"email": "bob@sasi.ac.in", "password": "StrongPass2"})
    assert resp.status_code == 403
    assert b"deactivated" in resp.data
