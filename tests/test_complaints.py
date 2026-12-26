"""Tests for mandatory dept -> multi-faculty routing, atomic first-to-accept,
student isolation, and profile updates.
"""

from app.extensions import db
from app.models import Assignment, Category, Complaint, ComplaintRecipient, StatusLog, User


def _login(client, email, password, role="student", department_id=None, roll_number=None):
    data = {"email": email, "password": password, "login_role": role}
    if department_id is not None:
        data["department_id"] = str(department_id)
    if roll_number is not None:
        data["roll_number"] = roll_number
    return client.post("/login", data=data, follow_redirects=True)


def test_mandatory_faculty_and_empty_department_api(client, app, sample_users):
    with app.app_context():
        cse_id = sample_users["cse"].department_id
        from app.models import Department
        mech = Department.query.filter_by(department_code="ME").first()
        mech_id = mech.department_id
        cat_id = Category.query.first().category_id

    _login(client, "alice@sasi.ac.in", "StrongPass1", role="student")

    # API returns ONLY registered active CSE faculty (never students, never ECE faculty)
    api_cse = client.get(f"/complaints/api/departments/{cse_id}/faculty").get_json()
    names = [f["full_name"] for f in api_cse["faculty"]]
    assert "Dr. Ramesh Rao" in names
    assert "Prof. Sunitha Devi" in names
    assert "Dr. Vijay ECE" not in names
    assert "Alice Patel" not in names
    assert "Bob Nair" not in names

    # Department with zero registered faculty returns empty list (no dummy faculty!)
    api_mech = client.get(f"/complaints/api/departments/{mech_id}/faculty").get_json()
    assert api_mech["faculty"] == []

    # Submitting WITHOUT selecting faculty is rejected server-side (mandatory!)
    missing = client.post(
        "/complaints/new",
        data={
            "title": "No faculty selected ticket",
            "category_id": str(cat_id),
            "priority": "Medium",
            "department_id": str(cse_id),
            "description": "Trying to submit without selecting any faculty member.",
        },
    )
    assert b"at least one registered faculty member" in missing.data


def test_multi_faculty_first_to_accept_and_disappear_for_others(client, app, sample_users):
    with app.app_context():
        cse_id = sample_users["cse"].department_id
        fac1_id = sample_users["fac1"].user_id
        fac2_id = sample_users["fac2"].user_id
        cat_id = Category.query.filter_by(category_name="Academics").first().category_id

    # 1. Student Alice submits complaint to BOTH CSE faculty members
    _login(client, "alice@sasi.ac.in", "StrongPass1", role="student")
    resp = client.post(
        "/complaints/new",
        data={
            "title": "Lab 2 projector flickering",
            "category_id": str(cat_id),
            "priority": "High",
            "department_id": str(cse_id),
            "faculty_ids": [str(fac1_id), str(fac2_id)],
            "location": "CSE Block Lab 2",
            "description": "Ceiling projector loses signal intermittently during lab classes.",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Waiting for faculty acceptance" in resp.data

    with app.app_context():
        c = Complaint.query.filter_by(title="Lab 2 projector flickering").first()
        assert c is not None
        assert c.status == "Pending"
        assert c.assigned_admin_id is None
        assert ComplaintRecipient.query.filter_by(complaint_id=c.complaint_id).count() == 2
        cid = c.complaint_id
    client.post("/logout")

    # 2. Non-selected ECE faculty CANNOT see or accept it
    _login(client, "vijay.ece@sasi.ac.in", "FacultyPass3", role="faculty", department_id=sample_users["ece"].department_id)
    assert b"Lab 2 projector flickering" not in client.get("/faculty/dashboard").data
    assert client.get(f"/faculty/complaints/{cid}").status_code == 403
    assert client.post(f"/faculty/complaints/{cid}/accept").status_code == 403
    client.post("/logout")

    # 3. BOTH selected faculty see it initially as Pending
    _login(client, "sunitha.devi@sasi.ac.in", "FacultyPass2", role="faculty", department_id=cse_id)
    assert b"Lab 2 projector flickering" in client.get("/faculty/dashboard").data
    client.post("/logout")

    # 4. Faculty 1 (Dr. Ramesh Rao) ACCEPTS FIRST!
    _login(client, "ramesh.rao@sasi.ac.in", "FacultyPass1", role="faculty", department_id=cse_id)
    assert b"Lab 2 projector flickering" in client.get("/faculty/dashboard").data
    acc = client.post(f"/faculty/complaints/{cid}/accept", follow_redirects=True)
    assert acc.status_code == 200
    assert b"In Progress" in acc.data
    assert b"removed from other faculty queues" in acc.data

    with app.app_context():
        c = db.session.get(Complaint, cid)
        assert c.status == "In Progress"
        assert c.assigned_admin_id == fac1_id
        r1 = ComplaintRecipient.query.filter_by(complaint_id=cid, faculty_id=fac1_id).first()
        r2 = ComplaintRecipient.query.filter_by(complaint_id=cid, faculty_id=fac2_id).first()
        assert r1.response_status == "Accepted"
        assert r2.response_status == "Dismissed"
        assert Assignment.query.filter_by(complaint_id=cid).count() == 1
        assert StatusLog.query.filter_by(complaint_id=cid).count() == 2

    # Faculty 1 resolves it
    client.post(
        f"/faculty/complaints/{cid}/status",
        data={"new_status": "Resolved", "resolution_notes": "Replaced HDMI cable and tested."},
        follow_redirects=True,
    )
    client.post("/logout")

    # 5. For Faculty 2 (Prof. Sunitha Devi), it DISAPPEARED from dashboard & cannot be claimed!
    _login(client, "sunitha.devi@sasi.ac.in", "FacultyPass2", role="faculty", department_id=cse_id)
    assert b"Lab 2 projector flickering" not in client.get("/faculty/dashboard").data
    re_acc = client.post(f"/faculty/complaints/{cid}/accept", follow_redirects=True)
    assert b"already been accepted" in re_acc.data
    client.post("/logout")

    # 6. Student Alice sees WHICH faculty accepted her complaint & resolution details
    _login(client, "alice@sasi.ac.in", "StrongPass1", role="student")
    detail = client.get(f"/complaints/{cid}")
    assert detail.status_code == 200
    assert b"Dr. Ramesh Rao" in detail.data
    assert b"Accepted" in detail.data
    assert b"Replaced HDMI cable" in detail.data


def test_student_withdraw_pending_and_idor_blocked(client, app, sample_users):
    with app.app_context():
        cse_id = sample_users["cse"].department_id
        fac1_id = sample_users["fac1"].user_id
        cat_id = Category.query.first().category_id

    _login(client, "alice@sasi.ac.in", "StrongPass1", role="student")
    client.post(
        "/complaints/new",
        data={
            "title": "Private issue for Ramesh",
            "category_id": str(cat_id),
            "priority": "Medium",
            "department_id": str(cse_id),
            "faculty_ids": [str(fac1_id)],
            "description": "Water leak inside classroom near window sill.",
        },
    )
    with app.app_context():
        cid = Complaint.query.filter_by(title="Private issue for Ramesh").first().complaint_id

    # Bob (unrelated student) gets 403
    client.post("/logout")
    _login(client, "bob@sasi.ac.in", "StrongPass2", role="student")
    assert client.get(f"/complaints/{cid}").status_code == 403
    assert client.post(f"/complaints/{cid}/delete").status_code == 403

    # Alice can withdraw while still Pending
    client.post("/logout")
    _login(client, "alice@sasi.ac.in", "StrongPass1", role="student")
    w = client.post(f"/complaints/{cid}/delete", follow_redirects=True)
    assert b"withdrawn and removed" in w.data
    with app.app_context():
        assert db.session.get(Complaint, cid) is None


def test_login_email_password_only_routes_by_role(client, sample_users):
    # Faculty logs in with ONLY email + password (no department or role tab needed)
    fac_ok = client.post(
        "/login",
        data={"email": "ramesh.rao@sasi.ac.in", "password": "FacultyPass1"},
        follow_redirects=True,
    )
    assert fac_ok.status_code == 200
    assert b"Incoming Complaint Requests" in fac_ok.data
    client.post("/logout")

    # Student logs in with ONLY email + password (no roll number or department needed)
    stu_ok = client.post(
        "/login",
        data={"email": "alice@sasi.ac.in", "password": "StrongPass1"},
        follow_redirects=True,
    )
    assert stu_ok.status_code == 200
    assert b"Academic Profile" in stu_ok.data
    client.post("/logout")

    # Login page no longer shows role tabs, department dropdown, or roll number input
    login_html = client.get("/login").data.decode("utf-8")
    assert 'name="login_role"' not in login_html
    assert 'name="department_id"' not in login_html
    assert 'name="roll_number"' not in login_html


def test_profile_update_roll_number_and_department(client, app, sample_users):
    _login(client, "alice@sasi.ac.in", "StrongPass1", role="student")
    resp = client.post(
        "/user/profile",
        data={
            "action": "profile",
            "full_name": "Alice P. Patel",
            "phone": "9988776655",
            "roll_number": "23K61A0599",
            "department_id": str(sample_users["ece"].department_id),
        },
        follow_redirects=True,
    )
    assert b"profile details have been updated" in resp.data
    with app.app_context():
        u = User.query.filter_by(email="alice@sasi.ac.in").first()
        assert u.full_name == "Alice P. Patel"
        assert u.roll_number == "23K61A0599"
        assert u.department_id == sample_users["ece"].department_id
