"""Persistent in-app notification service + Web Push alerts.

Email delivery via Resend is intentionally reserved ONLY for:
- Sign-up / resend email verification OTP
- Forgot password OTP
- Support / Feedback submissions

Respects anonymous complaint privacy strictly: never includes a student's name,
roll number, email, or department inside faculty/admin notifications for
anonymous complaints.
"""

import logging
from app.extensions import db
from app.models import Notification, User
from app.services.push_service import send_push_to_user

logger = logging.getLogger("complaint_management.events")


def _safe_create_notification(
    *,
    user_id: int,
    title: str,
    message: str,
    complaint_id: int | None = None,
    is_call: bool = False,
) -> None:
    try:
        db.session.add(
            Notification(
                user_id=user_id,
                complaint_id=complaint_id,
                title=title[:140],
                message=message[:400],
            )
        )
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        logger.warning("Failed to persist notification: %s", type(exc).__name__)

    # Deliver via unlimited In-App + Web Push (reserves Resend email quota for OTP & Support)
    try:
        send_push_to_user(
            user_id=user_id,
            title=title,
            message=message,
            complaint_id=complaint_id,
            is_call=is_call,
        )
    except Exception as exc:
        logger.warning("Push dispatch skipped: %s", type(exc).__name__)


def notify_complaint_created(complaint, recipient_users: list[User] | None = None) -> None:
    logger.info(
        "EVENT=complaint_created ref=%s anonymous=%s category_id=%s priority=%s",
        complaint.reference_number,
        bool(complaint.is_anonymous),
        complaint.category_id,
        complaint.priority,
    )
    sender_label = "Anonymous Student" if complaint.is_anonymous else (
        complaint.user.full_name if complaint.user else "A student"
    )
    for fac in recipient_users or []:
        _safe_create_notification(
            user_id=fac.user_id,
            complaint_id=complaint.complaint_id,
            title=f"New complaint request: {complaint.reference_number}",
            message=f"{sender_label} submitted '{complaint.title}' ({complaint.priority} priority). Open your Faculty Dashboard to review and accept.",
        )


def notify_complaint_assigned(complaint, actor, assignee, department) -> None:
    logger.info(
        "EVENT=complaint_assigned ref=%s by_user=%s to_admin=%s department=%s",
        complaint.reference_number,
        actor.user_id,
        assignee.user_id if assignee else None,
        department.department_name if department else None,
    )
    if assignee and assignee.user_id != actor.user_id:
        _safe_create_notification(
            user_id=assignee.user_id,
            complaint_id=complaint.complaint_id,
            title=f"Complaint assigned: {complaint.reference_number}",
            message=f"{actor.full_name} assigned '{complaint.title}' to you.",
        )


def notify_status_changed(complaint, actor, old_status: str | None, new_status: str) -> None:
    logger.info(
        "EVENT=status_changed ref=%s by_user=%s from=%s to=%s",
        complaint.reference_number,
        actor.user_id,
        old_status,
        new_status,
    )
    # Notify student when staff/admin updates status
    if complaint.user and complaint.user_id != actor.user_id:
        _safe_create_notification(
            user_id=complaint.user_id,
            complaint_id=complaint.complaint_id,
            title=f"{complaint.reference_number} is now {new_status}",
            message=f"Your complaint '{complaint.title}' changed from {old_status or 'New'} to {new_status}.",
        )
    # Notify assigned faculty/admin when student confirms close or reopens
    elif complaint.assigned_admin and complaint.assigned_admin_id != actor.user_id:
        actor_label = "Anonymous Student" if complaint.is_anonymous else actor.full_name
        _safe_create_notification(
            user_id=complaint.assigned_admin_id,
            complaint_id=complaint.complaint_id,
            title=f"{complaint.reference_number} {new_status.lower()} by submitter",
            message=f"{actor_label} updated '{complaint.title}' to {new_status}.",
        )


def notify_comment_added(complaint, author: User) -> None:
    """Notify the opposite party on a new ticket comment (respecting anonymity)."""
    is_student_author = author.user_id == complaint.user_id
    if is_student_author:
        label = "Anonymous Student" if complaint.is_anonymous else author.full_name
        targets = []
        if complaint.assigned_admin:
            targets.append(complaint.assigned_admin)
        else:
            targets.extend(r.faculty for r in complaint.recipients if r.faculty and r.response_status == "Pending")
        for target in targets:
            _safe_create_notification(
                user_id=target.user_id,
                complaint_id=complaint.complaint_id,
                title=f"New reply on {complaint.reference_number}",
                message=f"{label} posted a new message on '{complaint.title}'.",
            )
    else:
        if complaint.user and complaint.user_id != author.user_id:
            _safe_create_notification(
                user_id=complaint.user_id,
                complaint_id=complaint.complaint_id,
                title=f"New reply on {complaint.reference_number}",
                message=f"{author.full_name} replied to your complaint '{complaint.title}'.",
            )


def notify_incoming_call(complaint, caller: User, *, is_call_waiting: bool = False) -> None:
    """Send an instant In-App + Web Push alert for an incoming voice call (no email)."""
    is_student_caller = caller.user_id == complaint.user_id
    if is_student_caller:
        target = complaint.assigned_admin
        caller_label = "Anonymous Student" if complaint.is_anonymous else caller.full_name
    else:
        target = complaint.user
        caller_label = caller.full_name
    if target and target.user_id != caller.user_id:
        if is_call_waiting:
            title = f"Call waiting · {complaint.reference_number}"
            message = f"{caller_label} is calling on '{complaint.title}' while you are on another call. Tap to switch."
        else:
            title = f"Incoming voice call · {complaint.reference_number}"
            message = f"{caller_label} is calling you about '{complaint.title}'. Tap to answer."
        _safe_create_notification(
            user_id=target.user_id,
            complaint_id=complaint.complaint_id,
            title=title,
            message=message,
            is_call=True,
        )


def notify_faculty_pending_approval(faculty_user: User) -> None:
    admins = User.query.filter_by(role="ADMIN", is_active=True).all()
    for admin in admins:
        _safe_create_notification(
            user_id=admin.user_id,
            title="New faculty account awaiting approval",
            message=f"{faculty_user.full_name} ({faculty_user.email}) verified their email and awaits Faculty approval.",
        )


def notify_faculty_approved(faculty_user: User) -> None:
    _safe_create_notification(
        user_id=faculty_user.user_id,
        title="Your Faculty account is approved",
        message="An administrator has approved your ResolveDesk Faculty account. You can now log in and receive complaints.",
    )


def notify_sla_overdue(overdue_complaints: list) -> int:
    if not overdue_complaints:
        return 0
    admins = User.query.filter_by(role="ADMIN", is_active=True).all()
    refs = ", ".join(c.reference_number for c in overdue_complaints[:10])
    extra = f" (+{len(overdue_complaints) - 10} more)" if len(overdue_complaints) > 10 else ""
    msg = f"{len(overdue_complaints)} complaint(s) have exceeded SLA thresholds: {refs}{extra}."
    count = 0
    for admin in admins:
        _safe_create_notification(
            user_id=admin.user_id,
            title=f"SLA Alert: {len(overdue_complaints)} overdue complaint(s)",
            message=msg,
        )
        count += 1
    return count
