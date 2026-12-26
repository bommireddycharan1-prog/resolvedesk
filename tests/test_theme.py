"""Automated verification that light/dark theme support and toggle controls
render consistently across every public, auth, student, faculty, admin, reports,
and error page in ResolveDesk.
"""

from datetime import datetime, timezone
from app.extensions import db
from app.models import AcademicProgramme, Category, Complaint, Department, User


def _seed_theme_users():
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cse_dept = Department.query.filter_by(department_code="CSE").first()
    cse_prog = AcademicProgramme.query.filter_by(programme_code="CSE").first()
    cat = Category.query.first()

    student = User(
        full_name="Theme Student",
        email="themestudent@sasi.ac.in",
        role="USER",
        roll_number="23K61A0599",
        department_id=cse_dept.department_id,
        academic_programme_id=cse_prog.id,
        year_of_study="3rd Year",
        section="A",
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    student.set_password("ThemePass1")

    faculty = User(
        full_name="Theme Faculty",
        email="themefaculty@sasi.ac.in",
        role="FACULTY",
        department_id=cse_dept.department_id,
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    faculty.set_password("ThemePass1")

    admin = User(
        full_name="Theme Admin",
        email="themeadmin@sasi.ac.in",
        role="ADMIN",
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    admin.set_password("ThemePass1")

    db.session.add_all([student, faculty, admin])
    db.session.flush()

    complaint = Complaint(
        reference_number="CMP-2026-9901",
        user_id=student.user_id,
        category_id=cat.category_id,
        department_id=cse_dept.department_id,
        assigned_admin_id=faculty.user_id,
        title="Projector bulb issue in Lab 3",
        description="The ceiling projector flickers intermittently during lectures.",
        priority="High",
        status="In Progress",
    )
    db.session.add(complaint)
    db.session.commit()
    return student, faculty, admin, complaint, cse_dept


def _assert_theme_ready(html: bytes, url: str):
    text = html.decode("utf-8", errors="ignore")
    assert 'data-theme="light"' in text, f"Missing data-theme attr on {url}"
    assert "resolvedesk_theme" in text, f"Missing FOUC-safe theme script on {url}"
    assert "data-theme-toggle" in text, f"Missing theme toggle button on {url}"
    assert "css/style.css" in text, f"Missing style.css on {url}"
    assert "js/main.js" in text, f"Missing main.js on {url}"


def test_theme_toggle_and_script_on_all_pages(app, client):
    with app.app_context():
        student, faculty, admin, complaint, dept = _seed_theme_users()
        cid = complaint.complaint_id
        student_id = student.user_id
        dept_id = dept.department_id

    # 1. Public & Auth pages + 404 error page
    for url in [
        "/",
        "/login",
        "/register",
        "/forgot-password",
        "/verify-existing",
        "/nonexistent-page-check",
    ]:
        resp = client.get(url)
        expected = 404 if url == "/nonexistent-page-check" else 200
        assert resp.status_code == expected, f"{url} returned {resp.status_code}"
        _assert_theme_ready(resp.data, url)

    # 2. Student pages (also checks 403 error page on /admin/dashboard)
    client.post(
        "/login",
        data={
            "login_role": "student",
            "email": "themestudent@sasi.ac.in",
            "password": "ThemePass1",
        },
    )
    for url in [
        "/user/dashboard",
        "/complaints/new",
        "/complaints/",
        f"/complaints/{cid}",
        "/user/profile",
        "/support/",
        "/admin/dashboard",  # returns 403
    ]:
        resp = client.get(url)
        expected = 403 if url == "/admin/dashboard" else 200
        assert resp.status_code == expected, f"Student {url} returned {resp.status_code}"
        _assert_theme_ready(resp.data, f"Student {url}")
    client.post("/logout")

    # 3. Faculty pages
    client.post(
        "/login",
        data={
            "login_role": "faculty",
            "email": "themefaculty@sasi.ac.in",
            "department_id": str(dept_id),
            "password": "ThemePass1",
        },
    )
    for url in ["/faculty/dashboard", f"/faculty/complaints/{cid}", "/user/profile"]:
        resp = client.get(url)
        assert resp.status_code == 200, f"Faculty {url} returned {resp.status_code}"
        _assert_theme_ready(resp.data, f"Faculty {url}")
    client.post("/logout")

    # 4. Admin & Reports pages
    client.post(
        "/login",
        data={
            "login_role": "admin",
            "email": "themeadmin@sasi.ac.in",
            "password": "ThemePass1",
        },
    )
    for url in [
        "/admin/dashboard",
        "/admin/complaints",
        f"/admin/complaints/{cid}",
        "/admin/departments",
        "/admin/programmes",
        "/admin/users",
        f"/admin/users/{student_id}",
        "/admin/reports/",
        "/user/profile",
    ]:
        resp = client.get(url)
        assert resp.status_code == 200, f"Admin {url} returned {resp.status_code}"
        _assert_theme_ready(resp.data, f"Admin {url}")
    client.post("/logout")


def test_dark_mode_css_tokens_present(app):
    css_dir = app.static_folder + "/css"
    style_css = open(f"{css_dir}/style.css", encoding="utf-8").read()
    dashboard_css = open(f"{css_dir}/dashboard.css", encoding="utf-8").read()
    auth_css = open(f"{css_dir}/auth.css", encoding="utf-8").read()
    main_js = open(f"{app.static_folder}/js/main.js", encoding="utf-8").read()
    dashboard_js = open(f"{app.static_folder}/js/dashboard.js", encoding="utf-8").read()

    assert '[data-theme="dark"]' in style_css
    assert "color-scheme: dark;" in style_css
    assert "var(--table-row-hover)" in dashboard_css
    assert "var(--auth-accent-border)" in auth_css
    assert "resolvedesk:themechange" in main_js
    assert "resolvedesk:themechange" in dashboard_js
