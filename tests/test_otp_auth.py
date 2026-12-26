"""Comprehensive tests for @sasi.ac.in restriction, Email OTP, and Password Recovery."""

from datetime import datetime, timedelta, timezone
from app.extensions import db
from app.models import Department, EmailOtpToken, PendingRegistration, User
from app.services import otp_service


def _capture_emails(monkeypatch):
    sent = []

    def fake_send(*, to_email, otp_code, purpose, recipient_name=None):
        sent.append({"to": to_email, "otp": otp_code, "purpose": purpose, "name": recipient_name})

    monkeypatch.setattr(otp_service, "send_otp_email", fake_send)
    return sent


def test_reject_non_sasi_emails_and_invalid_formats(client, monkeypatch):
    sent = _capture_emails(monkeypatch)
    invalid_emails = [
        "charan@gmail.com",
        "student@yahoo.com",
        "example@outlook.com",
        "student@othercollege.ac.in",
        "fake@sasi.ac.in.evil.com",
        "not-an-email",
        "@sasi.ac.in",
    ]
    for bad in invalid_emails:
        resp = client.post(
            "/register",
            data={
                "full_name": "Test Student",
                "email": bad,
                "password": "Password123",
                "confirm_password": "Password123",
            },
        )
        assert resp.status_code == 200
        assert len(sent) == 0


def test_valid_sasi_registration_otp_and_login(client, app, monkeypatch):
    sent = _capture_emails(monkeypatch)

    # Mixed case + surrounding whitespace must normalize cleanly
    with app.app_context():
        from app.models import AcademicProgramme
        cse_prog = AcademicProgramme.query.filter_by(programme_code="CSE").first()
        prog_id = cse_prog.id

    resp = client.post(
        "/register",
        data={
            "account_type": "student",
            "full_name": "B Charan",
            "email": "  BCharan254710@SASI.AC.IN  ",
            "academic_level": "B.Tech",
            "academic_programme_id": str(prog_id),
            "year_of_study": "3rd Year",
            "roll_number": "23K61A0505",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Verify your college email" in resp.data
    assert len(sent) == 1
    otp = sent[0]["otp"]
    assert len(otp) == 6 and otp.isdigit()

    # Unverified user must NOT exist in users table yet; OTP must NOT be stored plaintext!
    with app.app_context():
        assert User.query.filter_by(email="bcharan254710@sasi.ac.in").first() is None
        pending = PendingRegistration.query.filter_by(email="bcharan254710@sasi.ac.in").first()
        assert pending is not None
        tok = EmailOtpToken.query.filter_by(email="bcharan254710@sasi.ac.in").first()
        assert tok is not None
        assert tok.otp_hash != otp
        assert otp not in tok.otp_hash

    # Verify with correct 6-digit OTP
    v = client.post("/verify-email", data={"otp": otp}, follow_redirects=True)
    assert v.status_code == 200
    assert b"has been verified" in v.data

    with app.app_context():
        u = User.query.filter_by(email="bcharan254710@sasi.ac.in").first()
        assert u is not None
        assert u.email_verified is True
        assert u.email_verified_at is not None
        assert PendingRegistration.query.filter_by(email="bcharan254710@sasi.ac.in").first() is None
        tok = EmailOtpToken.query.filter_by(email="bcharan254710@sasi.ac.in").first()
        assert tok.is_used is True

    # Normal login requires NO OTP
    login_resp = client.post(
        "/login",
        data={"email": "bcharan254710@sasi.ac.in", "password": "Password123"},
        follow_redirects=True,
    )
    assert login_resp.status_code == 200
    assert b"Welcome back, B Charan" in login_resp.data


def test_duplicate_email_registration_blocked(client, sample_users, monkeypatch):
    sent = _capture_emails(monkeypatch)
    resp = client.post(
        "/register",
        data={
            "full_name": "Duplicate Alice",
            "email": "alice@sasi.ac.in",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert resp.status_code == 200
    assert len(sent) == 0


def test_missing_resend_configuration_refuses_fake_otp(client, app):
    app.config["RESEND_API_KEY"] = ""
    app.config["MAIL_FROM"] = ""
    with app.app_context():
        from app.models import AcademicProgramme
        prog_id = AcademicProgramme.query.filter_by(programme_code="CSE").first().id

    resp = client.post(
        "/register",
        data={
            "account_type": "student",
            "full_name": "No Resend Student",
            "email": "noresend@sasi.ac.in",
            "academic_level": "B.Tech",
            "academic_programme_id": str(prog_id),
            "year_of_study": "2nd Year",
            "roll_number": "23K61A0512",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert resp.status_code == 503
    assert b"not configured" in resp.data
    with app.app_context():
        assert PendingRegistration.query.filter_by(email="noresend@sasi.ac.in").first() is None
        assert EmailOtpToken.query.filter_by(email="noresend@sasi.ac.in").first() is None


def test_resend_api_failure_never_creates_verified_account(client, app, monkeypatch):
    from app.services.email_service import EmailDeliveryError

    def failing_send(**_kwargs):
        raise EmailDeliveryError("We could not deliver the verification email right now.")

    monkeypatch.setattr(otp_service, "send_otp_email", failing_send)
    with app.app_context():
        from app.models import AcademicProgramme
        prog_id = AcademicProgramme.query.filter_by(programme_code="CSE").first().id

    resp = client.post(
        "/register",
        data={
            "account_type": "student",
            "full_name": "Fail Mail User",
            "email": "failmail@sasi.ac.in",
            "academic_level": "B.Tech",
            "academic_programme_id": str(prog_id),
            "year_of_study": "2nd Year",
            "roll_number": "23K61A0511",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert resp.status_code == 200
    assert b"could not deliver" in resp.data
    with app.app_context():
        assert User.query.filter_by(email="failmail@sasi.ac.in").first() is None
        assert PendingRegistration.query.filter_by(email="failmail@sasi.ac.in").first() is None
        assert EmailOtpToken.query.filter_by(email="failmail@sasi.ac.in").first() is None


def test_resend_http_payload_and_headers(app, monkeypatch):
    import json
    import urllib.request
    from app.services.email_service import send_otp_email

    captured = {}

    class FakeResp:
        status = 200
        def read(self):
            return b'{"id": "email_test_123"}'
        def __enter__(self):
            return self
        def __exit__(self, *_a):
            return False

    def fake_urlopen(req, timeout=15):
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        captured["auth"] = req.get_header("Authorization")
        captured["ua"] = req.get_header("User-agent")
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with app.app_context():
        res = send_otp_email(
            to_email="student@sasi.ac.in",
            otp_code="482910",
            purpose="REGISTER",
            recipient_name="Charan",
        )
    assert res == {"id": "email_test_123"}
    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["method"] == "POST"
    assert captured["auth"] == "Bearer re_test_key_placeholder"
    assert captured["body"]["to"] == ["student@sasi.ac.in"]
    assert captured["body"]["from"] == "ResolveDesk <verify@example-myth-domain.com>"
    assert "482910" in captured["body"]["html"]
    assert "482910" in captured["body"]["text"]
    assert "5 minutes" in captured["body"]["html"]


def test_otp_incorrect_attempts_lockout_and_resend_cooldown(client, app, monkeypatch):
    sent = _capture_emails(monkeypatch)
    with app.app_context():
        from app.models import AcademicProgramme
        prog_id = AcademicProgramme.query.filter_by(programme_code="CSE").first().id

    client.post(
        "/register",
        data={
            "account_type": "student",
            "full_name": "Retry User",
            "email": "retry@sasi.ac.in",
            "academic_level": "B.Tech",
            "academic_programme_id": str(prog_id),
            "year_of_study": "2nd Year",
            "roll_number": "23K61A0513",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    first_otp = sent[0]["otp"]
    wrong_otp = "000000" if first_otp != "000000" else "999999"

    # Immediate resend must be blocked by 60s cooldown
    resend_early = client.post("/verify-email/resend", follow_redirects=True)
    assert b"wait" in resend_early.data.lower()
    assert len(sent) == 1

    # 5 wrong attempts invalidate the OTP
    for i in range(5):
        r = client.post("/verify-email", data={"otp": wrong_otp})
        assert r.status_code == 200

    # Even the real OTP must now fail because max attempts were exceeded!
    after_lock = client.post("/verify-email", data={"otp": first_otp})
    assert b"No active verification code" in after_lock.data or b"Maximum" in after_lock.data

    # Simulate cooldown passing, then resend -> new OTP works, old OTP invalid!
    with app.app_context():
        tok = EmailOtpToken.query.filter_by(email="retry@sasi.ac.in").first()
        tok.last_sent_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=65)
        db.session.commit()

    client.post("/verify-email/resend", follow_redirects=True)
    assert len(sent) == 2
    second_otp = sent[1]["otp"]
    v = client.post("/verify-email", data={"otp": second_otp}, follow_redirects=True)
    assert b"has been verified" in v.data


def test_expired_otp_and_direct_url_bypass_blocked(client, app, monkeypatch):
    sent = _capture_emails(monkeypatch)
    # Direct access without session redirects
    assert client.get("/verify-email").status_code == 302
    assert client.get("/reset-password").status_code == 302

    with app.app_context():
        from app.models import AcademicProgramme
        prog_id = AcademicProgramme.query.filter_by(programme_code="CSE").first().id

    client.post(
        "/register",
        data={
            "account_type": "student",
            "full_name": "Expiry User",
            "email": "expiry@sasi.ac.in",
            "academic_level": "B.Tech",
            "academic_programme_id": str(prog_id),
            "year_of_study": "2nd Year",
            "roll_number": "23K61A0514",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    otp = sent[0]["otp"]
    with app.app_context():
        tok = EmailOtpToken.query.filter_by(email="expiry@sasi.ac.in").first()
        tok.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)
        db.session.commit()

    resp = client.post("/verify-email", data={"otp": otp})
    assert b"expired" in resp.data.lower()
    with app.app_context():
        assert User.query.filter_by(email="expiry@sasi.ac.in").first() is None


def test_unverified_user_cannot_login(client, app):
    with app.app_context():
        u = User(
            full_name="Unverified Student",
            email="unverified@sasi.ac.in",
            phone=None,
            role="USER",
            is_active=True,
            email_verified=False,
        )
        u.set_password("Password123")
        db.session.add(u)
        db.session.commit()

    resp = client.post("/login", data={"email": "unverified@sasi.ac.in", "password": "Password123"})
    assert resp.status_code == 403
    assert b"not verified yet" in resp.data


def test_forgot_password_otp_reset_and_session_invalidation(client, app, sample_users, monkeypatch):
    sent = _capture_emails(monkeypatch)

    # First verify unknown email returns identical generic flow (zero enumeration)
    unknown = client.post("/forgot-password", data={"email": "nobody@sasi.ac.in"}, follow_redirects=True)
    assert unknown.status_code == 200
    assert b"If an active account exists" in unknown.data
    assert len(sent) == 0

    # Real registered email triggers RESET OTP
    client.post("/forgot-password", data={"email": "alice@sasi.ac.in"}, follow_redirects=True)
    assert len(sent) == 1
    assert sent[0]["purpose"] == "RESET"
    otp = sent[0]["otp"]

    # Wrong OTP fails
    bad = client.post("/forgot-password/verify", data={"otp": "123456" if otp != "123456" else "654321"})
    assert b"Incorrect verification code" in bad.data

    # Correct OTP redirects to reset-password page
    ok = client.post("/forgot-password/verify", data={"otp": otp}, follow_redirects=True)
    assert ok.status_code == 200
    assert b"Set new password" in ok.data

    with app.app_context():
        alice_before = User.query.filter_by(email="alice@sasi.ac.in").first()
        old_version = alice_before.session_version

    # Reset password succeeds
    reset = client.post(
        "/reset-password",
        data={"new_password": "BrandNewPass9", "confirm_password": "BrandNewPass9"},
        follow_redirects=True,
    )
    assert reset.status_code == 200
    assert b"has been reset securely" in reset.data

    # Reset token cannot be reused
    assert client.get("/reset-password").status_code == 302

    # session_version MUST be incremented so all old cookies are invalidated
    with app.app_context():
        alice_after = User.query.filter_by(email="alice@sasi.ac.in").first()
        assert alice_after.session_version == old_version + 1
        alice_id = str(alice_after.user_id)

    # Simulate an old browser cookie carrying the stale session_version
    from flask import g
    g.pop("_login_user", None)
    with client.session_transaction() as sess:
        sess["_user_id"] = alice_id
        sess["session_version"] = old_version
    revoked = client.get("/user/dashboard", follow_redirects=True)
    assert b"session expired" in revoked.data.lower()

    # Old password fails, new password succeeds without OTP!
    assert client.post("/login", data={"email": "alice@sasi.ac.in", "password": "StrongPass1"}).status_code == 401
    new_login = client.post(
        "/login",
        data={"email": "alice@sasi.ac.in", "password": "BrandNewPass9"},
        follow_redirects=True,
    )
    assert new_login.status_code == 200
    assert b"Welcome back, Alice" in new_login.data


def test_admin_departments_and_manual_verify_user(client, app, sample_users):
    with app.app_context():
        legacy = User(
            full_name="Legacy User",
            email="legacy@example.edu",
            phone=None,
            role="USER",
            is_active=True,
            email_verified=False,
        )
        legacy.set_password("LegacyPass1")
        db.session.add(legacy)
        db.session.commit()
        lid = legacy.user_id

    client.post("/login", data={"email": "admin@resolvedesk.local", "password": "AdminPass9"})

    # Add department
    r_dept = client.post(
        "/admin/departments",
        data={
            "department_name": "Transport Services",
            "contact_email": "transport@sasi.ac.in",
            "description": "Campus bus and parking desk.",
        },
        follow_redirects=True,
    )
    assert r_dept.status_code == 200
    assert b"Transport Services" in r_dept.data

    with app.app_context():
        d = Department.query.filter_by(department_name="Transport Services").first()
        assert d is not None and d.is_active is True
        did = d.department_id

    # Toggle inactive/active
    client.post(f"/admin/departments/{did}/toggle")
    with app.app_context():
        assert db.session.get(Department, did).is_active is False

    # Manually verify legacy account
    client.post(f"/admin/users/{lid}/verify-email")
    with app.app_context():
        assert db.session.get(User, lid).email_verified is True
