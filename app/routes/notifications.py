"""In-app notifications blueprint for Student, Faculty, and Admin portals."""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from app.extensions import db
from app.models import Notification

notifications_bp = Blueprint("notifications", __name__, url_prefix="/notifications")


@notifications_bp.route("/")
@login_required
def index():
    items = (
        Notification.query.filter_by(user_id=current_user.user_id)
        .order_by(Notification.created_at.desc(), Notification.notification_id.desc())
        .limit(60)
        .all()
    )
    unread_count = sum(1 for n in items if not n.is_read)
    return render_template("notifications/index.html", notifications=items, unread_count=unread_count)


@notifications_bp.route("/<int:notification_id>/read", methods=["POST"])
@login_required
def mark_read(notification_id: int):
    notif = Notification.query.filter_by(
        notification_id=notification_id, user_id=current_user.user_id
    ).first_or_404()
    notif.is_read = True
    db.session.commit()
    if notif.complaint_id:
        if current_user.is_admin:
            return redirect(url_for("admin.complaint_detail", complaint_id=notif.complaint_id))
        if current_user.is_faculty:
            return redirect(url_for("faculty.complaint_detail", complaint_id=notif.complaint_id))
        return redirect(url_for("complaints.detail", complaint_id=notif.complaint_id))
    return redirect(request.referrer or url_for("notifications.index"))


@notifications_bp.route("/mark-all-read", methods=["POST"])
@login_required
def mark_all_read():
    Notification.query.filter_by(user_id=current_user.user_id, is_read=False).update(
        {"is_read": True}, synchronize_session=False
    )
    db.session.commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("notifications.index"))


@notifications_bp.route("/<int:notification_id>/delete", methods=["POST"])
@login_required
def delete_one(notification_id: int):
    """Permanently delete a single notification belonging to the current user."""
    notif = Notification.query.filter_by(
        notification_id=notification_id, user_id=current_user.user_id
    ).first_or_404()
    db.session.delete(notif)
    db.session.commit()
    flash("Notification deleted.", "success")
    return redirect(url_for("notifications.index"))


@notifications_bp.route("/delete-selected", methods=["POST"])
@login_required
def delete_selected():
    """Permanently delete multiple selected notifications owned by the current user."""
    raw_ids = request.form.getlist("notification_ids")
    ids = [int(x) for x in raw_ids if str(x).isdigit()]
    if not ids:
        flash("Select at least one notification to delete.", "warning")
        return redirect(url_for("notifications.index"))

    deleted = Notification.query.filter(
        Notification.user_id == current_user.user_id,
        Notification.notification_id.in_(ids),
    ).delete(synchronize_session=False)
    db.session.commit()
    flash(f"Deleted {deleted} selected notification{'' if deleted == 1 else 's'}.", "success")
    return redirect(url_for("notifications.index"))


@notifications_bp.route("/clear-all", methods=["POST"])
@login_required
def clear_all():
    """Permanently delete ALL notifications belonging to the current user."""
    deleted = Notification.query.filter_by(user_id=current_user.user_id).delete(
        synchronize_session=False
    )
    db.session.commit()
    flash(f"Cleared all notifications ({deleted} removed).", "success")
    return redirect(url_for("notifications.index"))
