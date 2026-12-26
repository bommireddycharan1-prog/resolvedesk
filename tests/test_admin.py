"""Admin workflow tests: assignment, lifecycle transitions, reports, CSV export, users."""

from app.extensions import db
from app.models import Assignment, Category, Complaint, StatusLog, User


def _login(client, email, password, role="student"):
    return client.post("/login", data={"email": email, "password": password, "login_role": role}, follow_redirects=True)


def test_admin_full_complaint_lifecycle(client, app, sample_users):
    with app.app_context():
        cat_id = Category.query.filter_by(category_name="Electricity").first().category_id
        dept_id = sample_users["cse"].department_id
        fac1_id = sample_users["fac1"].user_id
        admin_id = sample_users["admin"].user_id

    _login(client, "alice@sasi.ac.in", "StrongPass1", role="student")
    client.post(
        "/complaints/new",
        data={
            "title": "Flickering tube lights in Hall C",
            "category_id": str(cat_id),
            "priority": "Urgent",
            "department_id": str(dept_id),
            "faculty_ids": [str(fac1_id)],
            "location": "Main Block Hall C",
            "description": "Four fluorescent fixtures flicker constantly during afternoon lectures.",
        },
    )
    client.post("/logout")

    with app.app_context():
        cid = Complaint.query.filter_by(title="Flickering tube lights in Hall C").first().complaint_id

    _login(client, "admin@resolvedesk.local", "AdminPass9", role="admin")
    assert client.get("/admin/dashboard").status_code == 200

    # Assign complaint -> Pending -> Assigned
    assign_resp = client.post(
        f"/admin/complaints/{cid}/assign",
        data={
            "department_id": str(dept_id),
            "assigned_admin_id": str(admin_id),
            "assignment_note": "Dispatch electrician before 4 PM.",
        },
        follow_redirects=True,
    )
    assert b"Assignment saved" in assign_resp.data

    # Invalid transition rejected
    invalid = client.post(
        f"/admin/complaints/{cid}/status",
        data={"new_status": "Reopened", "status_note": "Invalid jump"},
        follow_redirects=True,
    )
    assert b"Cannot transition" in invalid.data

    # Assigned -> In Progress -> Resolved -> Closed -> Reopened
    client.post(f"/admin/complaints/{cid}/status", data={"new_status": "In Progress"})
    no_notes = client.post(
        f"/admin/complaints/{cid}/status",
        data={"new_status": "Resolved", "resolution_notes": ""},
        follow_redirects=True,
    )
    assert b"provide resolution notes" in no_notes.data
    client.post(
        f"/admin/complaints/{cid}/status",
        data={"new_status": "Resolved", "resolution_notes": "Replaced ballasts."},
    )
    client.post(f"/admin/complaints/{cid}/status", data={"new_status": "Closed"})
    client.post(f"/admin/complaints/{cid}/status", data={"new_status": "Reopened"})

    with app.app_context():
        c = db.session.get(Complaint, cid)
        assert c.status == "Reopened"
        assert c.resolved_at is not None and c.closed_at is None
        assert Assignment.query.filter_by(complaint_id=cid).count() == 1
        assert StatusLog.query.filter_by(complaint_id=cid).count() == 6


def test_admin_reports_csv_and_user_management(client, app, sample_users):
    _login(client, "admin@resolvedesk.local", "AdminPass9", role="admin")

    rep = client.get("/admin/reports/")
    assert rep.status_code == 200
    assert b"Department-Wise Workload" in rep.data

    users_page = client.get("/admin/users")
    assert users_page.status_code == 200
    assert b"pbkdf2:sha256" not in users_page.data
    assert b"Alice Patel" in users_page.data

    for kind in ("complaints", "category", "department"):
        csv_resp = client.get(f"/admin/reports/export?type={kind}")
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["Content-Type"]

    with app.app_context():
        tid = sample_users["user1"].user_id
    client.post(f"/admin/users/{tid}/toggle-active")
    with app.app_context():
        assert db.session.get(User, tid).is_active is False
    client.post(f"/admin/users/{tid}/toggle-active")
    with app.app_context():
        assert db.session.get(User, tid).is_active is True
