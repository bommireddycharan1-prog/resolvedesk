"""Pytest fixtures (uses isolated in-memory SQLite dummy data; NEVER touches live MySQL)."""

from datetime import datetime, timezone
import pytest
from app import create_app
from app.extensions import db
from app.models import Department, User
from app.seed import seed_reference_data


@pytest.fixture()
def app():
    app = create_app("testing")
    app.config["RESEND_API_KEY"] = "re_test_key_placeholder"
    app.config["MAIL_FROM"] = "ResolveDesk <verify@example-myth-domain.com>"
    app.config["ALLOWED_EMAIL_DOMAIN"] = "sasi.ac.in"
    with app.app_context():
        db.create_all()
        seed_reference_data()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def sample_users(app):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cse = Department.query.filter_by(department_code="CSE").first()
    ece = Department.query.filter_by(department_code="ECE").first()

    student1 = User(
        full_name="Alice Patel",
        email="alice@sasi.ac.in",
        phone="9876500001",
        roll_number="23K61A0501",
        role="USER",
        department_id=cse.department_id,
        is_active=True,
        email_verified=True,
        email_verified_at=now,
        session_version=1,
    )
    student1.set_password("StrongPass1")

    student2 = User(
        full_name="Bob Nair",
        email="bob@sasi.ac.in",
        phone="9876500002",
        roll_number="23K61A0502",
        role="USER",
        department_id=cse.department_id,
        is_active=True,
        email_verified=True,
        email_verified_at=now,
        session_version=1,
    )
    student2.set_password("StrongPass2")

    fac1 = User(
        full_name="Dr. Ramesh Rao",
        email="ramesh.rao@sasi.ac.in",
        role="FACULTY",
        department_id=cse.department_id,
        is_active=True,
        email_verified=True,
        email_verified_at=now,
        session_version=1,
    )
    fac1.set_password("FacultyPass1")

    fac2 = User(
        full_name="Prof. Sunitha Devi",
        email="sunitha.devi@sasi.ac.in",
        role="FACULTY",
        department_id=cse.department_id,
        is_active=True,
        email_verified=True,
        email_verified_at=now,
        session_version=1,
    )
    fac2.set_password("FacultyPass2")

    fac_other = User(
        full_name="Dr. Vijay ECE",
        email="vijay.ece@sasi.ac.in",
        role="FACULTY",
        department_id=ece.department_id,
        is_active=True,
        email_verified=True,
        email_verified_at=now,
        session_version=1,
    )
    fac_other.set_password("FacultyPass3")

    admin = User(
        full_name="Admin Officer",
        email="admin@resolvedesk.local",
        phone="9876500099",
        role="ADMIN",
        is_active=True,
        email_verified=False,
        session_version=1,
    )
    admin.set_password("AdminPass9")

    db.session.add_all([student1, student2, fac1, fac2, fac_other, admin])
    db.session.commit()
    return {
        "user1": student1,
        "user2": student2,
        "fac1": fac1,
        "fac2": fac2,
        "fac_other": fac_other,
        "admin": admin,
        "cse": cse,
        "ece": ece,
    }
