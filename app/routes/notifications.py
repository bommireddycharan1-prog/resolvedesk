"""In-app notifications blueprint for Student, Faculty, and Admin portals."""

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from app.extensions import db
from app.models import Notification, PushSubscription
from app.services.push_service import (
    get_vapid_public_key,
    is_push_configured,
    resolve_notification_url,
    send_push_to_user,
)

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


@notifications_bp.route("/live", methods=["GET"])
@login_required
def live_feed():
    """Return unread count and latest notification IDs for instant in-app toast alerts."""
    has_after_id = "after_id" in request.args
    after_id = request.args.get("after_id", default=0, type=int) or 0
    unread_count = Notification.query.filter_by(
        user_id=current_user.user_id, is_read=False
    ).count()

    latest_items = []
    if has_after_id:
        rows = (
            Notification.query.filter(
                Notification.user_id == current_user.user_id,
                Notification.notification_id > after_id,
            )
            .order_by(Notification.notification_id.asc())
            .limit(5)
            .all()
        )
        for n in rows:
            latest_items.append(
                {
                    "id": n.notification_id,
                    "title": n.title,
                    "message": n.message,
                    "url": resolve_notification_url(current_user, n.complaint_id),
                }
            )
    else:
        top = (
            Notification.query.filter_by(user_id=current_user.user_id)
            .order_by(Notification.notification_id.desc())
            .first()
        )
        max_id = top.notification_id if top else 0
        return jsonify(
            {
                "unread_count": unread_count,
                "max_id": max_id,
                "items": [],
            }
        )

    max_id = after_id
    if latest_items:
        max_id = max(max_id, latest_items[-1]["id"])
    return jsonify(
        {
            "unread_count": unread_count,
            "max_id": max_id,
            "items": latest_items,
        }
    )


@notifications_bp.route("/push/config", methods=["GET"])
@login_required
def push_config():
    """Expose public VAPID key (safe to share publicly) & push subscription state."""
    sub_count = PushSubscription.query.filter_by(user_id=current_user.user_id).count()
    return jsonify(
        {
            "configured": is_push_configured(),
            "public_key": get_vapid_public_key() if is_push_configured() else "",
            "subscribed_devices": sub_count,
        }
    )


@notifications_bp.route("/push/subscribe", methods=["POST"])
@login_required
def push_subscribe():
    """Save or update a browser Web Push subscription for the current user."""
    data = request.get_json(silent=True) or {}
    endpoint = str(data.get("endpoint", "")).strip()
    keys = data.get("keys") or {}
    p256dh = str(keys.get("p256dh", "")).strip()
    auth = str(keys.get("auth", "")).strip()
    if not endpoint or not p256dh or not auth or not endpoint.startswith("https://"):
        return jsonify({"error": "Invalid push subscription payload."}), 400
    if len(endpoint) > 700:
        return jsonify({"error": "Subscription endpoint too long."}), 400

    existing = PushSubscription.query.filter_by(endpoint=endpoint).first()
    ua = (request.user_agent.string or "")[:255]
    if existing:
        existing.user_id = current_user.user_id
        existing.p256dh = p256dh
        existing.auth = auth
        existing.user_agent = ua
    else:
        db.session.add(
            PushSubscription(
                user_id=current_user.user_id,
                endpoint=endpoint,
                p256dh=p256dh,
                auth=auth,
                user_agent=ua,
            )
        )
    db.session.commit()
    return jsonify({"ok": True}), 201


@notifications_bp.route("/push/unsubscribe", methods=["POST"])
@login_required
def push_unsubscribe():
    """Remove a browser Web Push subscription belonging to the current user."""
    data = request.get_json(silent=True) or {}
    endpoint = str(data.get("endpoint", "")).strip()
    if endpoint:
        PushSubscription.query.filter_by(
            user_id=current_user.user_id, endpoint=endpoint
        ).delete(synchronize_session=False)
        db.session.commit()
    return jsonify({"ok": True})


@notifications_bp.route("/push/test", methods=["POST"])
@login_required
def push_test():
    """Send a test push notification to the signed-in user's subscribed devices."""
    if not is_push_configured():
        return jsonify({"error": "Push keys (VAPID) are not configured on the server yet."}), 400
    sent = send_push_to_user(
        user_id=current_user.user_id,
        title="ResolveDesk Alerts Active",
        message="You will now receive instant notifications for complaints, updates, and chat messages.",
        url="/notifications/",
    )
    if sent == 0:
        return jsonify({"error": "No subscribed devices found. Click Enable Alerts first."}), 400
    return jsonify({"ok": True, "sent": sent})
