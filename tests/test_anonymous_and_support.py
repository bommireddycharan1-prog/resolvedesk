"""Tests for anonymous complaint privacy, icon-only theme toggle,
cleaned sidebar navigation, and Support & Feedback Resend email flow.
"""

import base64
import io
import json
import urllib.error
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from app.extensions import db
from app.models import AcademicProgramme, Category, Complaint, Department, User


PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _seed_actors():
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cse = Department.query.filter_by(department_code="CSE").first()
    cic = AcademicProgramme.query.filter_by(programme_code="CIC").first()
    cat = Category.query.first()

    student = User(
        full_name="Secret Student Name",
        email="secretstudent@sasi.ac.in",
        role="USER",
        roll_number="23K61A4788",
        department_id=cse.department_id,
        academic_programme_id=cic.id,
        year_of_study="3rd Year",
        section="B",
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    student.set_password("SecretPass1")

    faculty = User(
        full_name="Dr. Target Faculty",
        email="targetfac@sasi.ac.in",
        role="FACULTY",
        department_id=cse.department_id,
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    faculty.set_password("FacPass123")

    admin = User(
        full_name="Portal Admin",
        email="portaladmin@sasi.ac.in",
        role="ADMIN",
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    admin.set_password("AdminPass123")

    db.session.add_all([student, faculty, admin])
    db.session.commit()
    return student, faculty, admin, cse, cic, cat


def test_anonymous_complaint_hides_identity_everywhere(app, client):
    with app.app_context():
        student, faculty, admin, cse, cic, cat = _seed_actors()
        dept_id = cse.department_id
        fac_id = faculty.user_id
        student_id = student.user_id
        cat_id = cat.category_id
        prog_id = cic.id

    # Student logs in and submits an ANONYMOUS complaint
    client.post(
        "/login",
        data={
            "login_role": "student",
            "email": "secretstudent@sasi.ac.in",
            "password": "SecretPass1",
        },
    )
    resp = client.post(
        "/complaints/new",
        data={
            "title": "Hidden Identity Water Issue",
            "category_id": str(cat_id),
            "priority": "High",
            "department_id": str(dept_id),
            "faculty_ids": [str(fac_id)],
            "location": "Block C",
            "description": "Reporting a leaking valve near Block C entrance quietly.",
            "is_anonymous": "1",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Anonymous" in resp.data
    assert b"Your identity is hidden" in resp.data

    with app.app_context():
        comp = Complaint.query.filter_by(title="Hidden Identity Water Issue").one()
        assert comp.is_anonymous is True
        cid = comp.complaint_id
        ref = comp.reference_number

    # Student's own list still shows their ticket with Anonymous badge
    my_page = client.get("/complaints/")
    assert ref.encode() in my_page.data
    assert b"Anonymous" in my_page.data
    client.post("/logout")

    # Faculty MUST NOT see student name, roll number, email, or department
    client.post(
        "/login",
        data={
            "login_role": "faculty",
            "email": "targetfac@sasi.ac.in",
            "department_id": str(dept_id),
            "password": "FacPass123",
        },
    )
    fac_dash = client.get("/faculty/dashboard")
    assert fac_dash.status_code == 200
    assert ref.encode() in fac_dash.data
    assert b"Anonymous" in fac_dash.data
    assert b"Secret Student Name" not in fac_dash.data
    assert b"23K61A4788" not in fac_dash.data

    fac_detail = client.get(f"/faculty/complaints/{cid}")
    assert fac_detail.status_code == 200
    assert b"Anonymous Student" in fac_detail.data
    assert b"Secret Student Name" not in fac_detail.data
    assert b"23K61A4788" not in fac_detail.data
    assert b"secretstudent@sasi.ac.in" not in fac_detail.data
    client.post("/logout")

    # Admin MUST NOT see identity anywhere (dashboard, list, detail, search, academic filter, user_detail, CSV)
    client.post(
        "/login",
        data={
            "login_role": "admin",
            "email": "portaladmin@sasi.ac.in",
            "password": "AdminPass123",
        },
    )
    adm_dash = client.get("/admin/dashboard")
    assert b"Secret Student Name" not in adm_dash.data
    assert b"Anonymous" in adm_dash.data

    adm_list = client.get("/admin/complaints")
    assert ref.encode() in adm_list.data
    assert b"Secret Student Name" not in adm_list.data
    assert b"secretstudent@sasi.ac.in" not in adm_list.data

    # Admin searching student name MUST NOT return the anonymous complaint!
    adm_search = client.get("/admin/complaints?q=Secret+Student")
    assert ref.encode() not in adm_search.data

    # Admin filtering by student's branch/year MUST NOT return the anonymous complaint!
    adm_branch = client.get(f"/admin/complaints?programme_id={prog_id}&year_of_study=3rd+Year")
    assert ref.encode() not in adm_branch.data

    adm_detail = client.get(f"/admin/complaints/{cid}")
    assert b"Anonymous Student" in adm_detail.data
    assert b"Secret Student Name" not in adm_detail.data
    assert b"23K61A4788" not in adm_detail.data
    assert b"secretstudent@sasi.ac.in" not in adm_detail.data

    # Admin user_detail MUST NOT list anonymous complaint
    adm_user = client.get(f"/admin/users/{student_id}")
    assert ref.encode() not in adm_user.data

    # CSV export MUST mask anonymous submitter details
    csv_resp = client.get("/admin/reports/export?type=complaints")
    csv_text = csv_resp.data.decode("utf-8")
    assert ref in csv_text
    assert "Anonymous Student" in csv_text
    assert "Secret Student Name" not in csv_text
    assert "23K61A4788" not in csv_text
    assert "secretstudent@sasi.ac.in" not in csv_text


def test_sidebar_cleanup_and_icon_only_toggle(app, client):
    with app.app_context():
        _student, faculty, _admin, cse, _cic, _cat = _seed_actors()
        dept_id = cse.department_id

    # Public page toggle has NO "Dark" or "Light" visible text span
    home = client.get("/").data.decode("utf-8")
    assert "theme-toggle-label" not in home
    assert "data-theme-toggle" in home

    # Student sidebar has Support link, NO duplicate Profile & Password link, bottom user-chip links to /user/profile
    client.post(
        "/login",
        data={"login_role": "student", "email": "secretstudent@sasi.ac.in", "password": "SecretPass1"},
    )
    stu_html = client.get("/user/dashboard").data.decode("utf-8")
    assert 'href="/support/"' in stu_html
    assert "user-chip-link" in stu_html
    assert 'href="/user/profile"' in stu_html
    assert "Profile &amp; Password\n          </span>" not in stu_html
    client.post("/logout")

    # Faculty sidebar has Support link and clickable user chip
    client.post(
        "/login",
        data={
            "login_role": "faculty",
            "email": "targetfac@sasi.ac.in",
            "department_id": str(dept_id),
            "password": "FacPass123",
        },
    )
    fac_html = client.get("/faculty/dashboard").data.decode("utf-8")
    assert 'href="/support/"' in fac_html
    assert "user-chip-link" in fac_html
    client.post("/logout")


def test_support_email_with_image_attachment_and_error_cause(app, client):
    app.config["RESEND_API_KEY"] = "re_test_key"
    app.config["MAIL_FROM"] = "ResolveDesk <verify@mythai.sbs>"
    app.config["SUPPORT_EMAIL"] = "owner@example.com"

    with app.app_context():
        _seed_actors()

    client.post(
        "/login",
        data={"login_role": "student", "email": "secretstudent@sasi.ac.in", "password": "SecretPass1"},
    )

    # Reject bad/fake attachment
    bad = client.post(
        "/support/",
        data={
            "issue_type": "Bug / Technical Issue",
            "subject": "Bad file test",
            "description": "Trying to upload a text file disguised as png.",
            "attachment": (io.BytesIO(b"not a real image"), "fake.png"),
        },
        content_type="multipart/form-data",
    )
    assert bad.status_code == 200
    assert b"does not appear to be a valid image" in bad.data

    # Successful send with real PNG screenshot attachment
    captured = {}

    class _FakeResp:
        status = 200
        def read(self):
            return json.dumps({"id": "sup_123"}).encode("utf-8")
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    def _fake_urlopen(req, timeout=15):
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return _FakeResp()

    with patch("app.services.email_service.urllib.request.urlopen", side_effect=_fake_urlopen):
        ok = client.post(
            "/support/",
            data={
                "issue_type": "Bug / Technical Issue",
                "subject": "Mobile alignment glitch",
                "description": "On narrow screens the button slightly touches the card border.",
                "attachment": (io.BytesIO(PNG_BYTES), "bug_shot.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
    assert ok.status_code == 200
    assert b"support request has been sent" in ok.data
    payload = captured["payload"]
    assert payload["to"] == ["owner@example.com"]
    assert payload["reply_to"] == "secretstudent@sasi.ac.in"
    assert len(payload["attachments"]) == 1
    assert payload["attachments"][0]["filename"] == "bug_shot.png"
    assert base64.b64decode(payload["attachments"][0]["content"]) == PNG_BYTES

    # Exact error cause shown when Resend returns HTTP 403
    err_body = io.BytesIO(json.dumps({"message": "Domain not verified for sending"}).encode("utf-8"))
    http_err = urllib.error.HTTPError("https://api.resend.com/emails", 403, "Forbidden", {}, err_body)
    with patch("app.services.email_service.urllib.request.urlopen", side_effect=http_err):
        fail = client.post(
            "/support/",
            data={
                "issue_type": "Feature Request / Update Suggestion",
                "subject": "Dark mode accent",
                "description": "Please consider an export button on mobile dashboard.",
            },
        )
    assert fail.status_code == 200
    assert b"HTTP 403: Domain not verified for sending" in fail.data
