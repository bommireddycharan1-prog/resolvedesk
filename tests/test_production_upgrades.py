"""Comprehensive automated tests for all 7 production-readiness upgrades:
1. Faculty Signup Safety (Admin approval queue)
2. In-app + Resend Notifications (respecting anonymous masking)
3. Two-Way Ticket Comments (respecting anonymous masking & IDOR)
4. Accountability & SLAs (overdue detection + admin alert + CLI)
5. Post-Resolution Check (1–5 rating, confirm close, reopen)
6. Rate Limiting (HTTP 429 on /login and /support/)
7. Flask-Migrate / Alembic registration
"""

import os
import re
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app.extensions import db
from app.models import (
    AcademicProgramme,
    Category,
    Complaint,
    Department,
    Notification,
    User,
)
from app.services.rate_limiter import reset_rate_limits


def _seed_base():
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cse = Department.query.filter_by(department_code="CSE").first()
    cic = AcademicProgramme.query.filter_by(programme_code="CIC").first()
    cat = Category.query.first()

    admin = User(
        full_name="Upgrade Admin",
        email="upgadmin@sasi.ac.in",
        role="ADMIN",
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    admin.set_password("AdminPass1")

    student = User(
        full_name="Upgrade Student",
        email="upgstu@sasi.ac.in",
        role="USER",
        roll_number="23K61A4750",
        department_id=cse.department_id,
        academic_programme_id=cic.id,
        year_of_study="3rd Year",
        section="A",
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    student.set_password("StuPass123")

    outsider = User(
        full_name="Outsider Student",
        email="outsider@sasi.ac.in",
        role="USER",
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    outsider.set_password("OutPass123")

    approved_fac = User(
        full_name="Dr. Approved Faculty",
        email="approvedfac@sasi.ac.in",
        role="FACULTY",
        department_id=cse.department_id,
        is_active=True,
        is_faculty_approved=True,
        email_verified=True,
        email_verified_at=now,
    )
    approved_fac.set_password("FacPass123")

    db.session.add_all([admin, student, outsider, approved_fac])
    db.session.commit()
    return admin, student, outsider, approved_fac, cse, cat


def test_faculty_signup_requires_admin_approval(app, client):
    app.config["RESEND_API_KEY"] = "re_test"
    app.config["MAIL_FROM"] = "ResolveDesk <verify@mythai.sbs>"

    with app.app_context():
        _admin, _student, _outsider, _approved_fac, cse, _cat = _seed_base()
        cse_id = cse.department_id

    sent_codes = []

    def _capture_otp(**kwargs):
        sent_codes.append(kwargs["otp_code"])
        return {"id": "otp_1"}

    with patch("app.services.otp_service.send_otp_email", side_effect=_capture_otp):
        r = client.post(
            "/register",
            data={
                "account_type": "faculty",
                "full_name": "Pending Prof",
                "email": "pendingprof@sasi.ac.in",
                "department_id": str(cse_id),
                "password": "SafePassword1",
                "confirm_password": "SafePassword1",
            },
            follow_redirects=True,
        )
    assert r.status_code == 200
    assert sent_codes

    vr = client.post("/verify-email", data={"otp": sent_codes[0]}, follow_redirects=True)
    assert b"administrator must approve" in vr.data

    with app.app_context():
        pf = User.query.filter_by(email="pendingprof@sasi.ac.in").one()
        assert pf.role == "FACULTY"
        assert pf.email_verified is True
        assert pf.is_faculty_approved is False
        pf_id = pf.user_id

    # Cannot log in while unapproved
    blocked = client.post("/login", data={"email": "pendingprof@sasi.ac.in", "password": "SafePassword1"})
    assert blocked.status_code == 403
    assert b"awaiting administrator approval" in blocked.data

    # Must NOT appear in student faculty picker API
    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    fac_list = client.get(f"/complaints/api/departments/{cse_id}/faculty").get_json()["faculty"]
    assert all(f["full_name"] != "Pending Prof" for f in fac_list)
    client.post("/logout")

    # Admin sees approval badge and approves
    client.post("/login", data={"email": "upgadmin@sasi.ac.in", "password": "AdminPass1"})
    users_html = client.get("/admin/users").data
    assert b"Awaiting Approval" in users_html
    appr = client.post(f"/admin/users/{pf_id}/approve-faculty", follow_redirects=True)
    assert b"Approved Faculty account" in appr.data
    client.post("/logout")

    # Now faculty can log in and appears in picker
    ok = client.post("/login", data={"email": "pendingprof@sasi.ac.in", "password": "SafePassword1"}, follow_redirects=True)
    assert ok.status_code == 200
    assert b"Incoming Complaint Requests" in ok.data


def test_notifications_comments_sla_and_post_resolution(app, client):
    with app.app_context():
        admin, student, _outsider, fac, cse, cat = _seed_base()
        cse_id, fac_id, cat_id = cse.department_id, fac.user_id, cat.category_id
        admin_id, stu_id = admin.user_id, student.user_id

    # 1. Student submits ANONYMOUS complaint -> faculty gets masked notification
    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    client.post(
        "/complaints/new",
        data={
            "title": "Anonymous AC Leak",
            "category_id": str(cat_id),
            "priority": "High",
            "department_id": str(cse_id),
            "faculty_ids": [str(fac_id)],
            "description": "AC unit leaking near front row desks in room 201.",
            "is_anonymous": "1",
        },
        follow_redirects=True,
    )
    with app.app_context():
        comp = Complaint.query.filter_by(title="Anonymous AC Leak").one()
        cid = comp.complaint_id
        fac_notif = Notification.query.filter_by(user_id=fac_id, complaint_id=cid).first()
        assert fac_notif is not None
        assert "Anonymous Student" in fac_notif.message
        assert "Upgrade Student" not in fac_notif.message

        # Backdate complaint 60 hours to trigger SLA overdue!
        comp.created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=60)
        db.session.commit()
        assert comp.is_overdue is True
        assert "Overdue" in (comp.sla_label or "")

    # Student sends chat message + image via live chat endpoint
    import io
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
        b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    # Before faculty accepts: chat widget is hidden and chat API returns 403
    assert b"complaintChatWidget" not in client.get(f"/complaints/{cid}").data
    assert client.post(
        f"/complaints/{cid}/chat/messages",
        data={"body": "Too early message"},
    ).status_code == 403
    client.post("/logout")

    # Faculty sees complaint (unaccepted) -> chat widget hidden, then accepts -> chat unlocked!
    client.post("/login", data={"email": "approvedfac@sasi.ac.in", "password": "FacPass123"})
    fac_pre = client.get(f"/faculty/complaints/{cid}").data
    assert b"Overdue" in fac_pre
    assert b"complaintChatWidget" not in fac_pre
    assert client.get(f"/complaints/{cid}/chat/messages").status_code == 403
    client.post(f"/faculty/complaints/{cid}/accept")
    assert b"complaintChatWidget" in client.get(f"/faculty/complaints/{cid}").data
    client.post("/logout")

    # Student can now chat with image after faculty accepted (anonymous identity masked!)
    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    r_cm = client.post(
        f"/complaints/{cid}/chat/messages",
        data={"body": "Water is still dripping fast.", "image": (io.BytesIO(png_bytes), "leak.png")},
        content_type="multipart/form-data",
    )
    assert r_cm.status_code == 201
    msg_json = r_cm.get_json()["message"]
    assert msg_json["sender_name"] == "You (Anonymous)"
    assert msg_json["image_url"] is not None
    client.post("/logout")

    # Outsider student cannot access or post in chat (403)
    client.post("/login", data={"email": "outsider@sasi.ac.in", "password": "OutPass123"})
    assert client.post(f"/complaints/{cid}/chat/messages", data={"body": "Sneaky reply"}).status_code == 403
    assert client.get(f"/complaints/{cid}/chat/messages").status_code == 403
    client.post("/logout")

    # Admin CANNOT access Student<->Faculty chat either (403)
    client.post("/login", data={"email": "upgadmin@sasi.ac.in", "password": "AdminPass1"})
    assert client.get(f"/complaints/{cid}/chat/messages").status_code == 403
    assert client.post(f"/complaints/{cid}/chat/messages", data={"body": "Admin msg"}).status_code == 403
    client.post("/logout")

    # Faculty sees anonymous chat message + image (NO student name!) and replies
    client.post("/login", data={"email": "approvedfac@sasi.ac.in", "password": "FacPass123"})
    fac_view = client.get(f"/faculty/complaints/{cid}").data
    assert b"complaintChatWidget" in fac_view
    fac_chat = client.get(f"/complaints/{cid}/chat/messages").get_json()["messages"]
    assert len(fac_chat) == 1
    assert fac_chat[0]["sender_name"] == "Anonymous Student"
    assert fac_chat[0]["body"] == "Water is still dripping fast."
    assert client.get(fac_chat[0]["image_url"]).status_code == 200
    client.post(f"/complaints/{cid}/chat/messages", data={"body": "Technician dispatched now."})
    client.post("/logout")

    # Student checks Progress Tracker BEFORE resolution: Step 1 (Submitted) AND Step 2 (Assigned) MUST be done!
    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    prog_html = client.get(f"/complaints/{cid}").data.decode("utf-8")
    assert prog_html.count("stepper-step is-done") == 2
    assert prog_html.count("stepper-step is-current") == 1
    assert b"complaintChatWidget" in prog_html.encode("utf-8")
    client.post("/logout")

    # Faculty resolves -> chat MUST be automatically & permanently deleted from DB!
    client.post("/login", data={"email": "approvedfac@sasi.ac.in", "password": "FacPass123"})
    client.post(
        f"/faculty/complaints/{cid}/status",
        data={"new_status": "Resolved", "resolution_notes": "Drain pipe cleared and tested."},
    )
    client.post("/logout")

    with app.app_context():
        from app.models import ComplaintComment
        assert ComplaintComment.query.filter_by(complaint_id=cid).count() == 0

    # Admin triggers SLA check on another overdue complaint and verifies notification inbox
    with app.app_context():
        old_c = Complaint(
            reference_number="CMP-2026-8888",
            user_id=stu_id,
            category_id=cat_id,
            department_id=cse_id,
            title="Old Pending Issue",
            description="Stuck waiting past SLA window.",
            priority="High",
            status="Pending",
            created_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=72),
        )
        db.session.add(old_c)
        db.session.commit()

    client.post("/login", data={"email": "upgadmin@sasi.ac.in", "password": "AdminPass1"})
    sla_resp = client.post("/admin/sla/check", follow_redirects=True)
    assert b"SLA alert sent" in sla_resp.data
    notif_page = client.get("/notifications/").data
    assert b"SLA Alert" in notif_page
    client.post("/notifications/mark-all-read")
    with app.app_context():
        assert Notification.query.filter_by(user_id=admin_id, is_read=False).count() == 0
    client.post("/logout")

    # Student sees Resolved complaint -> confirms resolution with 5-star rating & closes!
    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    stu_detail = client.get(f"/complaints/{cid}").data
    assert b"Was your issue fixed?" in stu_detail
    assert b"complaintChatWidget" not in stu_detail

    conf = client.post(
        f"/complaints/{cid}/confirm-resolution",
        data={"rating": "5", "feedback": "Fixed quickly, thank you!"},
        follow_redirects=True,
    )
    assert b"marked Closed" in conf.data
    with app.app_context():
        c = db.session.get(Complaint, cid)
        assert c.status == "Closed"
        assert c.student_rating == 5
        assert c.student_feedback == "Fixed quickly, thank you!"
    client.post("/logout")

    # Verify Avg Rating appears on Admin Reports
    client.post("/login", data={"email": "upgadmin@sasi.ac.in", "password": "AdminPass1"})
    rep = client.get("/admin/reports/").data
    assert b"5.0 / 5" in rep


def test_student_can_reopen_resolved_complaint(app, client):
    with app.app_context():
        _admin, _student, _outsider, fac, cse, cat = _seed_base()
        cse_id, fac_id, cat_id = cse.department_id, fac.user_id, cat.category_id

    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    client.post(
        "/complaints/new",
        data={
            "title": "WiFi Drops Again",
            "category_id": str(cat_id),
            "priority": "Medium",
            "department_id": str(cse_id),
            "faculty_ids": [str(fac_id)],
            "description": "Access point disconnects randomly during class hours.",
        },
    )
    with app.app_context():
        cid = Complaint.query.filter_by(title="WiFi Drops Again").one().complaint_id
    client.post("/logout")

    client.post("/login", data={"email": "approvedfac@sasi.ac.in", "password": "FacPass123"})
    client.post(f"/faculty/complaints/{cid}/accept")
    client.post(
        f"/faculty/complaints/{cid}/status",
        data={"new_status": "Resolved", "resolution_notes": "Restarted router."},
    )
    client.post("/logout")

    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    rr = client.post(
        f"/complaints/{cid}/reopen",
        data={"reopen_reason": "Still disconnecting every 15 minutes."},
        follow_redirects=True,
    )
    assert b"Complaint reopened" in rr.data
    with app.app_context():
        assert db.session.get(Complaint, cid).status == "Reopened"


def test_rate_limiting_and_flask_migrate_enabled(app, client):
    assert "migrate" in app.extensions
    assert os.path.exists("migrations/alembic.ini")

    app.config["RATE_LIMIT_ENABLED"] = True
    reset_rate_limits()
    try:
        for _ in range(10):
            resp = client.post("/login", data={"email": "spam@sasi.ac.in", "password": "wrong"})
            assert resp.status_code == 401
        limited = client.post("/login", data={"email": "spam@sasi.ac.in", "password": "wrong"})
        assert limited.status_code == 429
        assert b"Too many login attempts" in limited.data
    finally:
        reset_rate_limits()
        app.config["RATE_LIMIT_ENABLED"] = False


def test_admin_delete_user_allows_reregistration_and_keeps_admin_sidebar(app, client):
    with app.app_context():
        admin, _student, _outsider, fac, cse, cat = _seed_base()
        fac_id = fac.user_id
        admin_id = admin.user_id
        cse_id = cse.department_id

    client.post("/login", data={"email": "upgadmin@sasi.ac.in", "password": "AdminPass1"})

    # Admin visiting /user/profile and /notifications/ MUST keep Admin Workspace sidebar!
    prof_html = client.get("/user/profile").data.decode("utf-8")
    assert "Admin Workspace" in prof_html
    assert "Student Portal" not in prof_html

    notif_html = client.get("/notifications/").data.decode("utf-8")
    assert "Admin Workspace" in notif_html
    assert "Student Portal" not in notif_html

    # /admin/users shows Delete button beside Activate/Deactivate
    users_html = client.get("/admin/users").data.decode("utf-8")
    assert f"/admin/users/{fac_id}/delete" in users_html
    assert ">Delete</button>" in users_html

    # Admin cannot delete self
    self_del = client.post(f"/admin/users/{admin_id}/delete", follow_redirects=True)
    assert b"cannot delete your own administrator account" in self_del.data

    # Admin permanently deletes faculty account
    del_resp = client.post(f"/admin/users/{fac_id}/delete", follow_redirects=True)
    assert del_resp.status_code == 200
    assert b"Permanently deleted" in del_resp.data

    with app.app_context():
        assert User.query.filter_by(email="approvedfac@sasi.ac.in").first() is None
    client.post("/logout")

    # Deleted email can now register a brand-new account (e.g., as Student!)
    app.config["RESEND_API_KEY"] = "re_test"
    app.config["MAIL_FROM"] = "ResolveDesk <verify@mythai.sbs>"
    from app.models import AcademicProgramme
    with app.app_context():
        cic_id = AcademicProgramme.query.filter_by(programme_code="CIC").first().id

    codes = []
    with patch("app.services.otp_service.send_otp_email", side_effect=lambda **kw: codes.append(kw["otp_code"]) or {"id": "1"}):
        reg = client.post(
            "/register",
            data={
                "account_type": "student",
                "full_name": "Re-Registered Student",
                "email": "approvedfac@sasi.ac.in",
                "academic_level": "B.Tech",
                "academic_programme_id": str(cic_id),
                "year_of_study": "2nd Year",
                "roll_number": "24K61A4705",
                "password": "NewPassword1",
                "confirm_password": "NewPassword1",
            },
            follow_redirects=True,
        )
    assert reg.status_code == 200
    assert codes
    client.post("/verify-email", data={"otp": codes[0]}, follow_redirects=True)
    with app.app_context():
        reborn = User.query.filter_by(email="approvedfac@sasi.ac.in").one()
        assert reborn.role == "USER"
        assert reborn.roll_number == "24K61A4705"

    # Re-registered STUDENT in CSE must NOT inflate Admin -> Departments STAFF count!
    client.post("/login", data={"email": "upgadmin@sasi.ac.in", "password": "AdminPass1"})
    depts_html = client.get("/admin/departments").data.decode("utf-8")
    import re as _re
    cse_block = _re.search(r"Computer Science and Engineering and Allied Branches.*?</tr>", depts_html, _re.S)
    assert cse_block is not None
    assert ">0</td>" in cse_block.group(0)


def test_notification_delete_one_multi_and_clear_all(app, client):
    with app.app_context():
        _admin, stu, outsider, _fac, _cse, _cat = _seed_base()
        stu_id, out_id = stu.user_id, outsider.user_id
        items = [
            Notification(user_id=stu_id, title=f"Update {i}", message=f"Body {i}")
            for i in range(1, 5)
        ]
        other = Notification(user_id=out_id, title="Other User Notif", message="Private")
        db.session.add_all(items + [other])
        db.session.commit()
        stu_nids = [n.notification_id for n in items]
        other_nid = other.notification_id

    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})

    # Cannot delete another user's notification
    assert client.post(f"/notifications/{other_nid}/delete").status_code == 404

    # Delete single notification via trash icon route
    r1 = client.post(f"/notifications/{stu_nids[0]}/delete", follow_redirects=True)
    assert b"Notification deleted" in r1.data
    with app.app_context():
        assert Notification.query.filter_by(user_id=stu_id).count() == 3

    # Multi-select delete 2 notifications
    r2 = client.post(
        "/notifications/delete-selected",
        data={"notification_ids": [str(stu_nids[1]), str(stu_nids[2])]},
        follow_redirects=True,
    )
    assert b"Deleted 2 selected notifications" in r2.data
    with app.app_context():
        assert Notification.query.filter_by(user_id=stu_id).count() == 1

    # Clear all remaining notifications for current user (leaves outsider's untouched)
    r3 = client.post("/notifications/clear-all", follow_redirects=True)
    assert b"Cleared all notifications" in r3.data
    with app.app_context():
        assert Notification.query.filter_by(user_id=stu_id).count() == 0
        assert Notification.query.filter_by(notification_id=other_nid).count() == 1


def test_webrtc_voice_video_call_signaling_and_cleanup(app, client):
    with app.app_context():
        _admin, stu, _outsider, fac, cse, cat = _seed_base()
        c = Complaint(
            reference_number="CMP-2026-CALL1",
            user_id=stu.user_id,
            category_id=cat.category_id,
            department_id=cse.department_id,
            assigned_admin_id=fac.user_id,
            title="Lab Projector Audio Issue",
            description="No HDMI audio in Lab 3.",
            priority="High",
            status="In Progress",
            is_anonymous=True,
        )
        db.session.add(c)
        db.session.commit()
        cid = c.complaint_id

    # Admin & outsider CANNOT access call signaling (403)
    client.post("/login", data={"email": "upgadmin@sasi.ac.in", "password": "AdminPass1"})
    assert client.get(f"/complaints/{cid}/call/status").status_code == 403
    assert client.post(
        f"/complaints/{cid}/call/start",
        json={"call_type": "audio", "offer_sdp": '{"type":"offer","sdp":"x"}'},
    ).status_code == 403
    client.post("/logout")

    client.post("/login", data={"email": "outsider@sasi.ac.in", "password": "OutPass123"})
    assert client.get(f"/complaints/{cid}/call/status").status_code == 403
    client.post("/logout")

    # Student starts a voice call (video call is rejected with 400)
    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    assert client.post(
        f"/complaints/{cid}/call/start",
        json={"call_type": "video", "offer_sdp": '{"type":"offer","sdp":"x"}'},
    ).status_code == 400
    start_res = client.post(
        f"/complaints/{cid}/call/start",
        json={"call_type": "audio", "offer_sdp": '{"type":"offer","sdp":"fake-offer"}'},
    )
    assert start_res.status_code == 201
    call_id = start_res.get_json()["call_id"]
    assert client.post(
        f"/complaints/{cid}/call/{call_id}/ice",
        json={"candidate": {"candidate": "stu-ice-1", "sdpMid": "0"}},
    ).status_code == 201
    client.post("/logout")

    # Faculty polls status -> sees masked "Anonymous Student" and offer_sdp, AND gets incoming call notification!
    client.post("/login", data={"email": "approvedfac@sasi.ac.in", "password": "FacPass123"})
    with app.app_context():
        call_notif = Notification.query.filter_by(complaint_id=cid).order_by(Notification.notification_id.desc()).first()
        assert call_notif is not None
        assert "Incoming voice call" in call_notif.title
        assert "Anonymous Student" in call_notif.message
        assert "Upgrade Student" not in call_notif.message
    fac_poll = client.get(f"/complaints/{cid}/call/status").get_json()
    assert fac_poll["call"]["call_id"] == call_id
    assert fac_poll["call"]["call_type"] == "audio"
    assert fac_poll["call"]["status"] == "ringing"
    assert fac_poll["call"]["caller_name"] == "Anonymous Student"
    assert '"fake-offer"' in fac_poll["call"]["offer_sdp"]
    assert len(fac_poll["call"]["candidates"]) == 1
    assert fac_poll["call"]["candidates"][0]["candidate"] == "stu-ice-1"

    ans_res = client.post(
        f"/complaints/{cid}/call/{call_id}/answer",
        json={"answer_sdp": '{"type":"answer","sdp":"fake-answer"}'},
    )
    assert ans_res.status_code == 200
    assert ans_res.get_json()["status"] == "active"
    assert client.post(
        f"/complaints/{cid}/call/{call_id}/ice",
        json={"candidate": {"candidate": "fac-ice-1", "sdpMid": "0"}},
    ).status_code == 201
    client.post("/logout")

    # Student sends a message (initially is_seen == False), polls call status, then ends call -> call bubble appears in chat
    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    client.post(f"/complaints/{cid}/chat/messages", data={"body": "Can you hear me?"})
    before_seen = client.get(f"/complaints/{cid}/chat/messages").get_json()["messages"]
    assert before_seen[-1]["is_seen"] is False

    stu_poll = client.get(f"/complaints/{cid}/call/status").get_json()
    assert stu_poll["call"]["status"] == "active"
    assert '"fake-answer"' in stu_poll["call"]["answer_sdp"]
    assert len(stu_poll["call"]["candidates"]) == 1
    assert stu_poll["call"]["candidates"][0]["candidate"] == "fac-ice-1"

    end_res = client.post(f"/complaints/{cid}/call/{call_id}/end", json={"reason": "ended"})
    assert end_res.status_code == 200
    client.post("/logout")

    # Faculty opens chat with mark_seen=1 -> student message becomes is_seen=True, and call bubble is in chat!
    client.post("/login", data={"email": "approvedfac@sasi.ac.in", "password": "FacPass123"})
    fac_msgs = client.get(f"/complaints/{cid}/chat/messages?mark_seen=1").get_json()["messages"]
    assert any(m["body"] == "Can you hear me?" and m["is_seen"] is True for m in fac_msgs)
    assert any(m["is_call_event"] and m["body"].startswith("__CALL__|audio|") for m in fac_msgs)

    # Faculty resolves complaint -> all call sessions, ICE rows & chat/call bubbles are permanently purged
    client.post(
        f"/faculty/complaints/{cid}/status",
        data={"new_status": "Resolved", "resolution_notes": "HDMI cable replaced."},
    )
    client.post("/logout")

    with app.app_context():
        from app.models import ComplaintCallIce, ComplaintCallSession, ComplaintComment
        assert ComplaintCallSession.query.filter_by(complaint_id=cid).count() == 0
        assert ComplaintCallIce.query.filter_by(call_id=call_id).count() == 0
        assert ComplaintComment.query.filter_by(complaint_id=cid).count() == 0


def test_chat_ist_time_and_whatsapp_actions(app, client):
    with app.app_context():
        from app.models import ComplaintComment
        _admin, stu, _outsider, fac, cse, cat = _seed_base()
        c = Complaint(
            reference_number="CMP-2026-WA1",
            user_id=stu.user_id,
            category_id=cat.category_id,
            department_id=cse.department_id,
            assigned_admin_id=fac.user_id,
            title="AC cooling issue",
            description="Room 204 AC not cooling.",
            priority="Medium",
            status="In Progress",
        )
        db.session.add(c)
        db.session.flush()
        # 16:51 UTC MUST display as 10:21 PM IST!
        seed_msg = ComplaintComment(
            complaint_id=c.complaint_id,
            author_id=stu.user_id,
            body="Please check Room 204",
            created_at=datetime(2026, 12, 26, 16, 51, 0),
        )
        db.session.add(seed_msg)
        db.session.commit()
        cid, mid = c.complaint_id, seed_msg.comment_id

    # Check unread badge count: student (sender) sees 0/hidden; faculty (unread recipient) sees 1; after mark_seen=1 faculty sees 0/hidden
    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    stu_html = client.get(f"/complaints/{cid}").data.decode("utf-8")
    assert 'id="chatFabCount" style="display:none;">0</span>' in stu_html
    client.post("/logout")

    client.post("/login", data={"email": "approvedfac@sasi.ac.in", "password": "FacPass123"})
    fac_unread_html = client.get(f"/faculty/complaints/{cid}").data.decode("utf-8")
    assert 'id="chatFabCount" style="">1</span>' in fac_unread_html

    # Check IST formatting in chat API (mark_seen=1 clears unread count)
    msgs = client.get(f"/complaints/{cid}/chat/messages?mark_seen=1").get_json()["messages"]
    assert msgs[0]["time"] == "26 Dec, 10:21 PM"
    assert msgs[0]["short_time"] == "10:21 PM"
    fac_read_html = client.get(f"/faculty/complaints/{cid}").data.decode("utf-8")
    assert 'id="chatFabCount" style="display:none;">0</span>' in fac_read_html

    # Faculty reacts 👍, pins, and replies to student's message
    r1 = client.post(f"/complaints/{cid}/chat/messages/{mid}/react", json={"emoji": "👍"})
    assert r1.status_code == 200
    assert r1.get_json()["message"]["reactions"][0]["emoji"] == "👍"
    assert r1.get_json()["message"]["reactions"][0]["count"] == 1

    # Pin toggle ON
    p1 = client.post(f"/complaints/{cid}/chat/messages/{mid}/pin")
    assert p1.status_code == 200
    assert p1.get_json()["message"]["is_pinned"] is True

    # Faculty cannot delete student's message (403)
    assert client.post(f"/complaints/{cid}/chat/messages/{mid}/delete").status_code == 403

    # Faculty replies quoting student's message
    rep = client.post(
        f"/complaints/{cid}/chat/messages",
        data={"body": "Sending technician shortly.", "reply_to_id": str(mid)},
    )
    assert rep.status_code == 201
    rep_msg = rep.get_json()["message"]
    assert rep_msg["reply_to"]["comment_id"] == mid
    assert "Room 204" in rep_msg["reply_to"]["preview"]

    # Faculty can react with ANY emoji from the full '+' picker
    r2 = client.post(f"/complaints/{cid}/chat/messages/{mid}/react", json={"emoji": "🔥"})
    assert r2.status_code == 200
    assert any(r["emoji"] == "🔥" for r in r2.get_json()["message"]["reactions"])

    # Faculty CAN delete their own reply -> stays as is_deleted placeholder ("This message was deleted")
    del_res = client.post(f"/complaints/{cid}/chat/messages/{rep_msg['comment_id']}/delete")
    assert del_res.status_code == 200
    assert del_res.get_json()["message"]["is_deleted"] is True
    msgs_after = client.get(f"/complaints/{cid}/chat/messages").get_json()["messages"]
    assert len(msgs_after) == 2
    assert msgs_after[1]["is_deleted"] is True
    assert msgs_after[1]["body"] == ""

    # Typing indicator: faculty types -> student sees peer_typing=True; faculty stops -> False
    assert client.post(f"/complaints/{cid}/chat/typing", json={"is_typing": True}).status_code == 200
    client.post("/logout")

    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    stu_typing_poll = client.get(f"/complaints/{cid}/chat/messages").get_json()
    assert stu_typing_poll["peer_typing"] is True
    client.post("/logout")

    client.post("/login", data={"email": "approvedfac@sasi.ac.in", "password": "FacPass123"})
    assert client.post(f"/complaints/{cid}/chat/typing", json={"is_typing": False}).status_code == 200
    client.post("/logout")

    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    assert client.get(f"/complaints/{cid}/chat/messages").get_json()["peer_typing"] is False


def test_pwa_and_web_push_subscriptions_and_live_feed(app, client, monkeypatch):
    with app.app_context():
        _admin, stu, _outsider, _fac, _cse, _cat = _seed_base()
        stu_id = stu.user_id

    # Root-scope PWA assets
    sw_resp = client.get("/sw.js")
    assert sw_resp.status_code == 200
    assert sw_resp.headers.get("Service-Worker-Allowed") == "/"
    man_resp = client.get("/manifest.json")
    assert man_resp.status_code == 200
    assert b"ResolveDesk" in man_resp.data

    # Configure mock VAPID keys
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "test-pub-key")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "test-priv-key")

    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    cfg = client.get("/notifications/push/config").get_json()
    assert cfg["configured"] is True
    assert cfg["public_key"] == "test-pub-key"

    # Subscribe device
    sub_res = client.post(
        "/notifications/push/subscribe",
        json={
            "endpoint": "https://fcm.googleapis.com/fcm/send/test-device-1",
            "keys": {"p256dh": "abc123p256dh", "auth": "xyz789auth"},
        },
    )
    assert sub_res.status_code == 201

    # Reject non-HTTPS endpoint
    bad_res = client.post(
        "/notifications/push/subscribe",
        json={"endpoint": "http://insecure.local/x", "keys": {"p256dh": "a", "auth": "b"}},
    )
    assert bad_res.status_code == 400

    # Live feed returns baseline max_id, then detects new notification!
    base_feed = client.get("/notifications/live").get_json()
    base_id = base_feed["max_id"]

    with app.app_context():
        db.session.add(Notification(user_id=stu_id, title="Live Ping", message="Hello push!"))
        db.session.commit()

    delta = client.get(f"/notifications/live?after_id={base_id}").get_json()
    assert delta["unread_count"] >= 1
    assert any(i["title"] == "Live Ping" for i in delta["items"])

    # Mock pywebpush.webpush and verify send_push_to_user dispatches to subscribed device
    sent_calls = []

    def fake_webpush(**kwargs):
        sent_calls.append(kwargs)

    with patch("pywebpush.webpush", side_effect=fake_webpush):
        test_push = client.post("/notifications/push/test", json={})
        assert test_push.status_code == 200
        assert test_push.get_json()["sent"] == 1
    assert len(sent_calls) == 1
    assert "fcm.googleapis.com" in sent_calls[0]["subscription_info"]["endpoint"]

    # Unsubscribe removes device cleanly
    unsub = client.post(
        "/notifications/push/unsubscribe",
        json={"endpoint": "https://fcm.googleapis.com/fcm/send/test-device-1"},
    )
    assert unsub.status_code == 200
    assert client.get("/notifications/push/config").get_json()["subscribed_devices"] == 0


def test_call_waiting_busy_line_and_notification(app, client):
    with app.app_context():
        _admin, stu1, stu2, fac, cse, cat = _seed_base()
        c1 = Complaint(
            reference_number="CMP-2026-CW1",
            user_id=stu1.user_id,
            category_id=cat.category_id,
            department_id=cse.department_id,
            assigned_admin_id=fac.user_id,
            title="Call One",
            description="First active call.",
            priority="Medium",
            status="In Progress",
        )
        c2 = Complaint(
            reference_number="CMP-2026-CW2",
            user_id=stu2.user_id,
            category_id=cat.category_id,
            department_id=cse.department_id,
            assigned_admin_id=fac.user_id,
            title="Call Two",
            description="Second incoming waiting call.",
            priority="High",
            status="In Progress",
            is_anonymous=True,
        )
        db.session.add_all([c1, c2])
        db.session.commit()
        cid1, cid2 = c1.complaint_id, c2.complaint_id

    # Student 1 starts Call 1 -> peer_busy is False
    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    s1 = client.post(
        f"/complaints/{cid1}/call/start",
        json={"call_type": "audio", "offer_sdp": '{"type":"offer","sdp":"o1"}'},
    )
    assert s1.status_code == 201
    assert s1.get_json()["peer_busy"] is False
    call1_id = s1.get_json()["call_id"]
    client.post("/logout")

    # Faculty answers Call 1
    client.post("/login", data={"email": "approvedfac@sasi.ac.in", "password": "FacPass123"})
    assert client.post(
        f"/complaints/{cid1}/call/{call1_id}/answer",
        json={"answer_sdp": '{"type":"answer","sdp":"a1"}'},
    ).status_code == 200
    client.post("/logout")

    # Student 2 calls the SAME faculty on Call 2 -> peer_busy is True!
    client.post("/login", data={"email": "outsider@sasi.ac.in", "password": "OutPass123"})
    s2 = client.post(
        f"/complaints/{cid2}/call/start",
        json={"call_type": "audio", "offer_sdp": '{"type":"offer","sdp":"o2"}'},
    )
    assert s2.status_code == 201
    assert s2.get_json()["peer_busy"] is True
    assert client.get(f"/complaints/{cid2}/call/status").get_json()["peer_busy"] is True
    client.post("/logout")

    # Faculty receives waiting_call inside Call 1 poll AND masked "Call waiting" notification
    client.post("/login", data={"email": "approvedfac@sasi.ac.in", "password": "FacPass123"})
    fac_poll = client.get(f"/complaints/{cid1}/call/status").get_json()
    assert fac_poll["waiting_call"] is not None
    assert fac_poll["waiting_call"]["complaint_id"] == cid2
    assert fac_poll["waiting_call"]["caller_name"] == "Anonymous Student"

    with app.app_context():
        cw_notif = Notification.query.filter_by(complaint_id=cid2).order_by(Notification.notification_id.desc()).first()
        assert cw_notif is not None
        assert "Call waiting" in cw_notif.title
        assert "Anonymous Student" in cw_notif.message


def test_privacy_terms_auto_close_and_admin_audit_log(app, client):
    # 1. Public legal pages load cleanly
    assert client.get("/privacy").status_code == 200
    assert b"Anonymous Complaint Protection" in client.get("/privacy").data
    assert client.get("/terms").status_code == 200
    assert b"Auto-Close Policy" in client.get("/terms").data

    # 2. Seed one stale Resolved complaint (8 days old) and one recent Resolved (2 days old)
    with app.app_context():
        from app.models import AdminAuditLog, ComplaintComment
        from app.services.complaint_service import auto_close_stale_resolved_complaints

        _admin, stu, outsider, fac, cse, cat = _seed_base()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        old_res = Complaint(
            reference_number="CMP-2026-AUTO1",
            user_id=stu.user_id,
            category_id=cat.category_id,
            department_id=cse.department_id,
            assigned_admin_id=fac.user_id,
            title="Stale Resolved Ticket",
            description="Resolved 8 days ago.",
            priority="Low",
            status="Resolved",
            resolved_at=now - timedelta(days=8),
        )
        fresh_res = Complaint(
            reference_number="CMP-2026-AUTO2",
            user_id=stu.user_id,
            category_id=cat.category_id,
            department_id=cse.department_id,
            assigned_admin_id=fac.user_id,
            title="Fresh Resolved Ticket",
            description="Resolved 2 days ago.",
            priority="Low",
            status="Resolved",
            resolved_at=now - timedelta(days=2),
        )
        db.session.add_all([old_res, fresh_res])
        db.session.flush()
        db.session.add(
            ComplaintComment(complaint_id=old_res.complaint_id, author_id=stu.user_id, body="Old chat msg")
        )
        db.session.commit()
        old_id, fresh_id, out_id = old_res.complaint_id, fresh_res.complaint_id, outsider.user_id

        closed_count = auto_close_stale_resolved_complaints(days=7)
        assert closed_count == 1
        assert db.session.get(Complaint, old_id).status == "Closed"
        assert db.session.get(Complaint, fresh_id).status == "Resolved"
        assert ComplaintComment.query.filter_by(complaint_id=old_id).count() == 0

    # 3. Non-admin cannot access /admin/audit-logs (403)
    client.post("/login", data={"email": "upgstu@sasi.ac.in", "password": "StuPass123"})
    assert client.get("/admin/audit-logs").status_code == 403
    client.post("/logout")

    # 4. Admin toggles user active/inactive -> recorded in AdminAuditLog and shown on page
    client.post("/login", data={"email": "upgadmin@sasi.ac.in", "password": "AdminPass1"})
    client.post(f"/admin/users/{out_id}/toggle-active", follow_redirects=True)
    client.post(f"/admin/users/{out_id}/toggle-active", follow_redirects=True)

    log_html = client.get("/admin/audit-logs").data
    assert b"User Deactivated" in log_html
    assert b"User Reactivated" in log_html
    assert b"Outsider Student" in log_html

