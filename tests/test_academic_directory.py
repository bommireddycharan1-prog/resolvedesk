"""Comprehensive tests for the SASI Institute 11-department & 24-programme directory."""

from app.extensions import db
from app.models import AcademicProgramme, Department, User
from app.services import otp_service


def _capture_emails(monkeypatch):
    sent = []

    def fake_send(*, to_email, otp_code, purpose, recipient_name=None):
        sent.append({"to": to_email, "otp": otp_code, "purpose": purpose})

    monkeypatch.setattr(otp_service, "send_otp_email", fake_send)
    return sent


def test_exact_11_departments_and_24_programmes_with_cic(app):
    with app.app_context():
        # 11 Official Departments
        dept_codes = {d.department_code for d in Department.query.all()}
        expected_depts = {"ASH", "CE", "CSE", "CST", "ECE", "EEE", "ECT", "IT", "AIML", "ME", "MBA"}
        assert len(dept_codes) == 11
        assert dept_codes == expected_depts

        # 24 Official Programmes — zero duplicates
        progs = AcademicProgramme.query.all()
        assert len(progs) == 24
        codes = [p.programme_code for p in progs]
        assert len(codes) == len(set(codes))

        by_level = {}
        for p in progs:
            by_level.setdefault(p.academic_level, set()).add(p.programme_code)

        assert by_level["B.Tech"] == {"CSE", "CSM", "CSD", "CIC", "AIM", "INF", "ECE", "EEE", "MEC", "CIV"}
        assert by_level["MBA"] == {"MBA"}
        assert by_level["M.Tech"] == {"JKVLES", "JKCSEG", "JKPWEC", "JKCADM"}
        assert by_level["Ph.D."] == {"PHD-PHY", "PHD-CSE", "PHD-EEE", "PHD-ECE", "PHD-ME"}
        assert by_level["Diploma"] == {"DECE", "DEEE", "DME", "DCME"}

        # CIC MUST be present as a distinct B.Tech programme
        cic = AcademicProgramme.query.filter_by(programme_code="CIC").first()
        assert cic is not None and cic.academic_level == "B.Tech" and cic.is_active is True


def test_programmes_dependent_api_counts(client):
    expected_counts = {
        "B.Tech": (10, 4),
        "MBA": (1, 2),
        "M.Tech": (4, 2),
        "Ph.D.": (5, 1),
        "Diploma": (4, 3),
    }
    for level, (prog_count, year_count) in expected_counts.items():
        res = client.get(f"/api/programmes?level={level}")
        assert res.status_code == 200
        data = res.get_json()
        assert len(data["programmes"]) == prog_count
        assert len(data["years"]) == year_count
        assert all(p["academic_level"] == level for p in data["programmes"])

    # Invalid level rejected
    assert client.get("/api/programmes?level=InvalidLevel").status_code == 400


def test_register_cic_student_and_reject_mismatched_level(client, app, monkeypatch):
    sent = _capture_emails(monkeypatch)
    with app.app_context():
        cic = AcademicProgramme.query.filter_by(programme_code="CIC").first()
        cic_id = cic.id

    # Mismatched level (claiming MBA while sending B.Tech CIC ID) MUST be rejected server-side
    mismatch = client.post(
        "/register",
        data={
            "account_type": "student",
            "full_name": "Bad Combo",
            "email": "badcombo@sasi.ac.in",
            "academic_level": "MBA",
            "academic_programme_id": str(cic_id),
            "year_of_study": "1st Year",
            "roll_number": "23K61A4701",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert b"does not belong to MBA" in mismatch.data
    assert len(sent) == 0

    # Valid CIC student registration + OTP activation saves exact academic details
    ok = client.post(
        "/register",
        data={
            "account_type": "student",
            "full_name": "CIC Student",
            "email": "cicstudent@sasi.ac.in",
            "academic_level": "B.Tech",
            "academic_programme_id": str(cic_id),
            "year_of_study": "3rd Year",
            "section": "b",
            "roll_number": "23k61a4702",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=True,
    )
    assert ok.status_code == 200 and len(sent) == 1
    client.post("/verify-email", data={"otp": sent[0]["otp"]}, follow_redirects=True)

    with app.app_context():
        u = User.query.filter_by(email="cicstudent@sasi.ac.in").first()
        assert u is not None
        assert u.academic_programme_id == cic_id
        assert u.programme.programme_code == "CIC"
        assert u.year_of_study == "3rd Year"
        assert u.section == "B"
        assert u.roll_number == "23K61A4702"
        assert u.department.department_code == "CSE"


def test_admin_programmes_management_and_academic_filters(client, app, sample_users):
    with app.app_context():
        cic = AcademicProgramme.query.filter_by(programme_code="CIC").first()
        alice = User.query.filter_by(email="alice@sasi.ac.in").first()
        alice.academic_programme_id = cic.id
        alice.year_of_study = "3rd Year"
        alice.section = "A"
        db.session.commit()
        cic_id = cic.id

    client.post(
        "/login",
        data={"email": "admin@resolvedesk.local", "password": "AdminPass9", "login_role": "admin"},
    )

    # Programmes directory page lists all 24 and CIC
    page = client.get("/admin/programmes")
    assert page.status_code == 200
    assert b"CIC" in page.data
    assert b"JKVLES" in page.data
    assert b"DCME" in page.data
    assert b"PHD-PHY" in page.data

    # Filter students by CIC programme & year
    users_cic = client.get(f"/admin/users?programme_id={cic_id}&year_of_study=3rd+Year")
    assert users_cic.status_code == 200
    assert b"Alice Patel" in users_cic.data
    assert b"Bob Nair" not in users_cic.data

    # Toggle deactivate/reactivate programme safely
    client.post(f"/admin/programmes/{cic_id}/toggle")
    with app.app_context():
        assert db.session.get(AcademicProgramme, cic_id).is_active is False
    client.post(f"/admin/programmes/{cic_id}/toggle")
    with app.app_context():
        assert db.session.get(AcademicProgramme, cic_id).is_active is True

    # Programme CSV export
    csv_res = client.get("/admin/reports/export?type=programme")
    assert csv_res.status_code == 200
    assert b"CIC" in csv_res.data
    assert b"text/csv" not in b""  # header check below
    assert "text/csv" in csv_res.headers["Content-Type"]
