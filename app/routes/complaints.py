"""Complaint blueprint: submit with mandatory dept -> multi-faculty routing,
list, filter, track details, safe delete, and live department faculty API.
"""

import json
import os
from datetime import datetime, timedelta, timezone

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user
from app.extensions import db
from app.models import (
    Category,
    Complaint,
    ComplaintCallIce,
    ComplaintCallSession,
    ComplaintComment,
    ComplaintRecipient,
    Department,
    PRIORITIES,
    STATUSES,
    User,
)
from app.services.complaint_service import (
    apply_complaint_filters,
    create_complaint,
    delete_complaint,
    update_complaint_status,
)
from app.services.notification_service import notify_comment_added, notify_incoming_call
from app.services.rate_limiter import check_rate_limit
from app.services.storage_service import (
    AttachmentValidationError,
    delete_complaint_attachment,
    fetch_complaint_attachment,
    save_chat_image,
    save_complaint_attachment,
)
from app.services.validation import user_required

complaints_bp = Blueprint("complaints", __name__, url_prefix="/complaints")


@complaints_bp.route("/api/departments/<int:department_id>/faculty")
@user_required
def department_faculty_api(department_id: int):
    """Return ONLY active registered FACULTY belonging to the selected department.

    No dummy data, no students, no inactive accounts, no private contact info.
    """
    dept = db.session.get(Department, department_id)
    if dept is None or not dept.is_active:
        return jsonify({"department_id": department_id, "faculty": []}), 404

    faculty_rows = (
        User.query.filter(
            User.role == "FACULTY",
            User.department_id == department_id,
            User.is_active.is_(True),
            User.is_faculty_approved.is_(True),
            User.user_id != current_user.user_id,
        )
        .order_by(User.full_name.asc())
        .all()
    )
    return jsonify(
        {
            "department_id": department_id,
            "department_name": dept.department_name,
            "faculty": [
                {"user_id": f.user_id, "full_name": f.full_name}
                for f in faculty_rows
            ],
        }
    )


@complaints_bp.route("/")
@user_required
def my_complaints():
    search = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    category_id = request.args.get("category_id", "").strip()
    priority = request.args.get("priority", "").strip()
    sort = request.args.get("sort", "newest").strip()
    page = request.args.get("page", 1, type=int)

    query = Complaint.query.options(
        db.joinedload(Complaint.category),
        db.joinedload(Complaint.department),
        db.joinedload(Complaint.assigned_admin),
    ).filter(Complaint.user_id == current_user.user_id)

    query = apply_complaint_filters(
        query,
        search=search,
        status=status,
        category_id=category_id,
        priority=priority,
        sort=sort,
        include_user_search=False,
    )

    per_page = current_app.config.get("ITEMS_PER_PAGE", 10)
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    categories = Category.query.filter_by(is_active=True).order_by(Category.category_name).all()

    return render_template(
        "user/my_complaints.html",
        complaints=pagination.items,
        pagination=pagination,
        categories=categories,
        statuses=STATUSES,
        priorities=PRIORITIES,
        filters={
            "q": search,
            "status": status,
            "category_id": category_id,
            "priority": priority,
            "sort": sort,
        },
    )


@complaints_bp.route("/new", methods=["GET", "POST"])
@user_required
def submit():
    categories = Category.query.filter_by(is_active=True).order_by(Category.category_name).all()
    departments = Department.query.filter_by(is_active=True).order_by(Department.department_name).all()
    errors: dict[str, str] = {}
    form_data = {
        "title": "",
        "category_id": "",
        "priority": "Medium",
        "department_id": str(current_user.department_id) if current_user.department_id else "",
        "faculty_ids": [],
        "location": "",
        "description": "",
        "is_anonymous": False,
    }

    if request.method == "POST":
        allowed, retry_after = check_rate_limit(
            f"complaint_new:{current_user.user_id}", limit=15, window_seconds=900
        )
        if not allowed:
            flash(f"You are submitting complaints too quickly. Please wait {retry_after} seconds.", "danger")
            return render_template(
                "user/submit_complaint.html",
                categories=categories,
                departments=departments,
                priorities=PRIORITIES,
                initial_faculty=[],
                form_data=form_data,
                errors=errors,
            ), 429

        title = request.form.get("title", "").strip()
        category_raw = request.form.get("category_id", "").strip()
        priority = request.form.get("priority", "Medium").strip()
        department_raw = request.form.get("department_id", "").strip()
        faculty_raw_list = [v.strip() for v in request.form.getlist("faculty_ids") if v.strip()]
        location = request.form.get("location", "").strip()
        description = request.form.get("description", "").strip()
        is_anonymous = request.form.get("is_anonymous") in ("1", "on", "true")

        form_data = {
            "title": title,
            "category_id": category_raw,
            "priority": priority,
            "department_id": department_raw,
            "faculty_ids": faculty_raw_list,
            "location": location,
            "description": description,
            "is_anonymous": is_anonymous,
        }

        if not title:
            errors["title"] = "Complaint title is required."
        elif len(title) < 5 or len(title) > 160:
            errors["title"] = "Title must be between 5 and 160 characters."

        category_id = None
        if not category_raw.isdigit():
            errors["category_id"] = "Please select a valid category."
        else:
            category_id = int(category_raw)
            cat = db.session.get(Category, category_id)
            if cat is None or not cat.is_active:
                errors["category_id"] = "Selected category is not available."

        department_id = None
        if not department_raw.isdigit():
            errors["department_id"] = "Please select a department."
        else:
            department_id = int(department_raw)
            dept = db.session.get(Department, department_id)
            if dept is None or not dept.is_active:
                errors["department_id"] = "Selected department is not available."
                department_id = None

        faculty_ids: list[int] = []
        if not faculty_raw_list:
            errors["faculty_ids"] = "Please select at least one registered faculty member from the selected department."
        else:
            for raw in faculty_raw_list:
                if raw.isdigit():
                    faculty_ids.append(int(raw))
            if not faculty_ids:
                errors["faculty_ids"] = "Please select valid registered faculty members."

        if priority not in PRIORITIES:
            errors["priority"] = "Please select a valid priority level."

        if len(location) > 160:
            errors["location"] = "Location must not exceed 160 characters."

        if not description:
            errors["description"] = "Please describe the issue in detail."
        elif len(description) < 15:
            errors["description"] = "Description must be at least 15 characters."
        elif len(description) > 4000:
            errors["description"] = "Description must not exceed 4,000 characters."

        attachment_key = None
        attachment_name = None
        upload = request.files.get("attachment")
        if not errors and upload and upload.filename:
            try:
                attachment_key, attachment_name = save_complaint_attachment(upload)
            except AttachmentValidationError as exc:
                errors["attachment"] = str(exc)

        if not errors and category_id is not None and department_id is not None:
            try:
                complaint = create_complaint(
                    user=current_user,
                    title=title,
                    description=description,
                    category_id=category_id,
                    priority=priority,
                    department_id=department_id,
                    faculty_ids=faculty_ids,
                    location=location,
                    is_anonymous=is_anonymous,
                    attachment_key=attachment_key,
                    attachment_name=attachment_name,
                )
                privacy_note = " Your identity is hidden from faculty and administrators." if is_anonymous else ""
                flash(
                    f"Complaint submitted successfully ({complaint.reference_number}). Waiting for a selected faculty member to accept.{privacy_note}",
                    "success",
                )
                return redirect(url_for("complaints.detail", complaint_id=complaint.complaint_id))
            except ValueError as exc:
                delete_complaint_attachment(attachment_key)
                errors["faculty_ids"] = str(exc)
                flash(str(exc), "danger")
        else:
            delete_complaint_attachment(attachment_key)
            flash("Please review the highlighted fields before submitting.", "danger")

    # Preload faculty for currently selected department (for initial render or form redisplay)
    initial_faculty = []
    if form_data["department_id"].isdigit():
        initial_faculty = (
            User.query.filter(
                User.role == "FACULTY",
                User.department_id == int(form_data["department_id"]),
                User.is_active.is_(True),
                User.is_faculty_approved.is_(True),
                User.user_id != current_user.user_id,
            )
            .order_by(User.full_name.asc())
            .all()
        )

    return render_template(
        "user/submit_complaint.html",
        categories=categories,
        departments=departments,
        priorities=PRIORITIES,
        initial_faculty=initial_faculty,
        form_data=form_data,
        errors=errors,
    )


@complaints_bp.route("/<int:complaint_id>")
@user_required
def detail(complaint_id: int):
    complaint = (
        Complaint.query.options(
            db.joinedload(Complaint.category),
            db.joinedload(Complaint.department),
            db.joinedload(Complaint.assigned_admin),
            db.joinedload(Complaint.user),
            db.joinedload(Complaint.recipients).joinedload(ComplaintRecipient.faculty),
        )
        .filter_by(complaint_id=complaint_id)
        .first_or_404()
    )

    is_owner = complaint.user_id == current_user.user_id
    is_claimer = complaint.assigned_admin_id == current_user.user_id
    pending_recipient = (
        ComplaintRecipient.query.filter_by(
            complaint_id=complaint_id,
            faculty_id=current_user.user_id,
            response_status="Pending",
        ).first()
        is not None
    )

    # Strict ownership/routing enforcement
    if not current_user.is_admin and not is_owner and not is_claimer and not pending_recipient:
        abort(403)

    if current_user.is_admin and not is_owner:
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint.complaint_id))
    if current_user.is_faculty and not is_owner:
        return redirect(url_for("faculty.complaint_detail", complaint_id=complaint.complaint_id))

    timeline_stages = ["Pending", "Assigned", "In Progress", "Resolved", "Closed"]
    reached_statuses = {log.new_status for log in complaint.status_logs}
    current_stage_index = (
        timeline_stages.index(complaint.status)
        if complaint.status in timeline_stages
        else 1
    )

    return render_template(
        "user/complaint_details.html",
        complaint=complaint,
        timeline_stages=timeline_stages,
        reached_statuses=reached_statuses,
        current_stage_index=current_stage_index,
    )


@complaints_bp.route("/<int:complaint_id>/delete", methods=["POST"])
@user_required
def withdraw(complaint_id: int):
    """Allow students to withdraw their own complaint ONLY while it is still Pending."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if complaint.user_id != current_user.user_id:
        abort(403)
    if complaint.status != "Pending":
        flash(
            "Only Pending complaints that have not yet been accepted can be withdrawn.",
            "warning",
        )
        return redirect(url_for("complaints.detail", complaint_id=complaint_id))

    ref = delete_complaint(complaint)
    flash(f"Complaint {ref} has been withdrawn and removed.", "success")
    return redirect(url_for("complaints.my_complaints"))


def _can_participate_in_complaint(complaint: Complaint, user: User) -> bool:
    if user.is_admin or complaint.user_id == user.user_id:
        return True
    if complaint.assigned_admin_id == user.user_id:
        return True
    return (
        ComplaintRecipient.query.filter_by(
            complaint_id=complaint.complaint_id,
            faculty_id=user.user_id,
            response_status="Pending",
        ).first()
        is not None
    )


@complaints_bp.route("/<int:complaint_id>/attachment")
@user_required
def attachment(complaint_id: int):
    """Serve complaint image attachment ONLY to authorized participants (owner/faculty/admin)."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_participate_in_complaint(complaint, current_user):
        abort(403)
    if not complaint.attachment_key:
        abort(404)
    fetched = fetch_complaint_attachment(complaint.attachment_key)
    if fetched is None:
        abort(404)
    raw_bytes, content_type = fetched
    return Response(
        raw_bytes,
        mimetype=content_type,
        headers={
            "Content-Disposition": f'inline; filename="{complaint.reference_number}-evidence"',
            "Cache-Control": "private, max-age=300",
        },
    )


def _can_chat_in_complaint(complaint: Complaint, user: User) -> bool:
    """Chat & calls are strictly unlocked only AFTER a Faculty member accepts the complaint."""
    if complaint.assigned_admin_id is None:
        return False
    if complaint.user_id == user.user_id:
        return True
    return bool(user.is_faculty and complaint.assigned_admin_id == user.user_id)


ALLOWED_CHAT_REACTIONS = ("👍", "❤️", "😂", "😮", "😢", "🙏")
_IST_TZ = timezone(timedelta(hours=5, minutes=30))


def _format_ist_dt(dt: datetime | None, fmt: str) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_IST_TZ).strftime(fmt)


def _display_sender_name(complaint: Complaint, author_id: int, author_obj: User | None, viewer: User) -> str:
    is_mine = author_id == viewer.user_id
    is_student_msg = author_id == complaint.user_id
    if complaint.is_anonymous and is_student_msg and not is_mine:
        return "Anonymous Student"
    if complaint.is_anonymous and is_student_msg and is_mine:
        return "You (Anonymous)"
    return "You" if is_mine else (author_obj.full_name if author_obj else "User")


def _serialize_chat_message(msg: ComplaintComment, complaint: Complaint, viewer: User) -> dict:
    is_mine = msg.author_id == viewer.user_id
    is_student_msg = msg.author_id == complaint.user_id
    sender_name = _display_sender_name(complaint, msg.author_id, msg.author, viewer)
    if complaint.is_anonymous and is_student_msg:
        sender_role = "Student"
    else:
        sender_role = msg.author.role_label if msg.author else ""
    raw_body = msg.body or ""
    is_deleted = raw_body == "__DELETED__"
    is_call_event = (not is_deleted) and raw_body.startswith("__CALL__|")

    # Reply quote metadata
    reply_payload = None
    if not is_deleted and msg.reply_to is not None:
        parent = msg.reply_to
        p_body = parent.body or ""
        if p_body == "__DELETED__":
            preview = "This message was deleted"
        elif p_body.startswith("__CALL__|"):
            parts = p_body.split("|")
            preview = f"{'Video' if len(parts) > 1 and parts[1] == 'video' else 'Voice'} call"
        elif p_body:
            preview = p_body[:80] + ("..." if len(p_body) > 80 else "")
        elif parent.image_key:
            preview = "Photo"
        else:
            preview = "Message"
        reply_payload = {
            "comment_id": parent.comment_id,
            "sender_name": _display_sender_name(complaint, parent.author_id, parent.author, viewer),
            "preview": preview,
        }

    # Emoji reactions metadata
    reactions_list = []
    if not is_deleted and msg.reactions_json:
        try:
            rmap = json.loads(msg.reactions_json)
            if isinstance(rmap, dict):
                for emoji, uids in rmap.items():
                    if isinstance(uids, list) and uids:
                        reactions_list.append(
                            {
                                "emoji": emoji,
                                "count": len(uids),
                                "mine": viewer.user_id in uids,
                            }
                        )
        except ValueError:
            pass

    return {
        "comment_id": msg.comment_id,
        "is_mine": is_mine,
        "is_deleted": is_deleted,
        "is_call_event": is_call_event,
        "is_seen": bool(msg.seen_at),
        "seen_at": _format_ist_dt(msg.seen_at, "%I:%M %p") if msg.seen_at else None,
        "is_pinned": False if is_deleted else bool(msg.is_pinned),
        "reply_to": reply_payload,
        "reactions": reactions_list,
        "sender_name": sender_name,
        "sender_role": sender_role,
        "body": "" if is_deleted else raw_body,
        "image_url": (
            url_for("complaints.chat_image", complaint_id=complaint.complaint_id, comment_id=msg.comment_id)
            if (msg.image_key and not is_deleted)
            else None
        ),
        "time": _format_ist_dt(msg.created_at, "%d %b, %I:%M %p"),
        "short_time": _format_ist_dt(msg.created_at, "%I:%M %p"),
    }


@complaints_bp.route("/<int:complaint_id>/chat/messages", methods=["GET", "POST"])
@user_required
def chat_messages(complaint_id: int):
    """Live Student <-> Faculty direct chat API (supports text + image upload)."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)

    is_completed = complaint.status in ("Resolved", "Closed")

    if request.method == "GET":
        if not is_completed and request.args.get("mark_seen") == "1":
            now_seen = _utcnow_naive()
            unseen = ComplaintComment.query.filter(
                ComplaintComment.complaint_id == complaint.complaint_id,
                ComplaintComment.author_id != current_user.user_id,
                ComplaintComment.seen_at.is_(None),
            ).all()
            if unseen:
                for u_msg in unseen:
                    u_msg.seen_at = now_seen
                db.session.commit()

        msgs = (
            ComplaintComment.query.options(
                db.joinedload(ComplaintComment.author),
                db.joinedload(ComplaintComment.reply_to).joinedload(ComplaintComment.author),
            )
            .filter_by(complaint_id=complaint.complaint_id)
            .order_by(ComplaintComment.created_at.asc(), ComplaintComment.comment_id.asc())
            .all()
        )
        now_check = _utcnow_naive()
        is_student_viewer = current_user.user_id == complaint.user_id
        peer_ts = complaint.faculty_typing_at if is_student_viewer else complaint.student_typing_at
        peer_typing = bool(peer_ts and (now_check - peer_ts).total_seconds() <= 4.5)
        return jsonify(
            {
                "is_completed": is_completed,
                "peer_typing": peer_typing,
                "messages": [_serialize_chat_message(m, complaint, current_user) for m in msgs],
            }
        )

    if is_completed:
        return jsonify({"error": "This complaint is completed and chat is closed."}), 400

    body = request.form.get("body", "").strip()
    upload = request.files.get("image")
    image_key = None
    if upload and upload.filename:
        try:
            image_key = save_chat_image(upload, complaint.complaint_id)
        except AttachmentValidationError as exc:
            return jsonify({"error": str(exc)}), 400

    if not body and not image_key:
        return jsonify({"error": "Please type a message or attach an image."}), 400
    if len(body) > 2000:
        if image_key:
            delete_complaint_attachment(image_key)
        return jsonify({"error": "Message must not exceed 2,000 characters."}), 400

    reply_to_id = request.form.get("reply_to_id", type=int)
    if reply_to_id:
        valid_parent = ComplaintComment.query.filter_by(
            comment_id=reply_to_id, complaint_id=complaint.complaint_id
        ).first()
        if valid_parent is None:
            reply_to_id = None

    msg = ComplaintComment(
        complaint_id=complaint.complaint_id,
        author_id=current_user.user_id,
        body=body,
        image_key=image_key,
        reply_to_id=reply_to_id,
    )
    db.session.add(msg)
    if current_user.user_id == complaint.user_id:
        complaint.student_typing_at = None
    else:
        complaint.faculty_typing_at = None
    db.session.commit()
    notify_comment_added(complaint, current_user)
    return jsonify({"message": _serialize_chat_message(msg, complaint, current_user)}), 201


@complaints_bp.route("/<int:complaint_id>/chat/typing", methods=["POST"])
@user_required
def chat_typing(complaint_id: int):
    """Update the caller's live typing timestamp for Instagram/WhatsApp-style dots."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)
    if complaint.status in ("Resolved", "Closed"):
        return jsonify({"ok": False}), 400

    data = request.get_json(silent=True) or {}
    is_typing = bool(data.get("is_typing", False))
    stamp = _utcnow_naive() if is_typing else None
    if current_user.user_id == complaint.user_id:
        complaint.student_typing_at = stamp
    else:
        complaint.faculty_typing_at = stamp
    db.session.commit()
    return jsonify({"ok": True})


@complaints_bp.route("/<int:complaint_id>/chat/messages/<int:comment_id>/react", methods=["POST"])
@user_required
def chat_react(complaint_id: int, comment_id: int):
    """Toggle an emoji reaction on a chat message."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)
    if complaint.status in ("Resolved", "Closed"):
        return jsonify({"error": "Chat is closed."}), 400

    msg = ComplaintComment.query.filter_by(
        comment_id=comment_id, complaint_id=complaint.complaint_id
    ).first_or_404()
    data = request.get_json(silent=True) or {}
    emoji = str(data.get("emoji", "")).strip()
    if (
        not emoji
        or len(emoji) > 16
        or any(ch.isascii() and (ch.isalnum() or ch.isspace()) for ch in emoji)
    ):
        return jsonify({"error": "Invalid emoji reaction."}), 400
    if msg.body == "__DELETED__":
        return jsonify({"error": "Cannot react to a deleted message."}), 400

    rmap: dict[str, list[int]] = {}
    if msg.reactions_json:
        try:
            loaded = json.loads(msg.reactions_json)
            if isinstance(loaded, dict):
                rmap = {k: list(v) for k, v in loaded.items() if isinstance(v, list)}
        except ValueError:
            rmap = {}

    uid = current_user.user_id
    users_for_emoji = rmap.get(emoji, [])
    if uid in users_for_emoji:
        users_for_emoji = [u for u in users_for_emoji if u != uid]
    else:
        users_for_emoji.append(uid)
    if users_for_emoji:
        rmap[emoji] = users_for_emoji
    else:
        rmap.pop(emoji, None)

    msg.reactions_json = json.dumps(rmap, ensure_ascii=False) if rmap else None
    db.session.commit()
    return jsonify({"message": _serialize_chat_message(msg, complaint, current_user)})


@complaints_bp.route("/<int:complaint_id>/chat/messages/<int:comment_id>/pin", methods=["POST"])
@user_required
def chat_pin(complaint_id: int, comment_id: int):
    """Toggle pin status for a message in the chat."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)
    if complaint.status in ("Resolved", "Closed"):
        return jsonify({"error": "Chat is closed."}), 400

    msg = ComplaintComment.query.filter_by(
        comment_id=comment_id, complaint_id=complaint.complaint_id
    ).first_or_404()
    msg.is_pinned = not bool(msg.is_pinned)
    db.session.commit()
    return jsonify({"message": _serialize_chat_message(msg, complaint, current_user)})


@complaints_bp.route("/<int:complaint_id>/chat/messages/<int:comment_id>/delete", methods=["POST"])
@user_required
def chat_delete(complaint_id: int, comment_id: int):
    """Allow the author to delete their own chat message (and its image if any)."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)
    if complaint.status in ("Resolved", "Closed"):
        return jsonify({"error": "Chat is closed."}), 400

    msg = ComplaintComment.query.filter_by(
        comment_id=comment_id, complaint_id=complaint.complaint_id
    ).first_or_404()
    if msg.author_id != current_user.user_id:
        return jsonify({"error": "You can only delete your own messages."}), 403

    img_key = msg.image_key
    msg.body = "__DELETED__"
    msg.image_key = None
    msg.reactions_json = None
    msg.is_pinned = False
    if msg.seen_at is None:
        msg.seen_at = _utcnow_naive()
    db.session.commit()
    if img_key:
        delete_complaint_attachment(img_key)
    return jsonify({"ok": True, "deleted_id": comment_id, "message": _serialize_chat_message(msg, complaint, current_user)})


@complaints_bp.route("/<int:complaint_id>/chat/images/<int:comment_id>")
@user_required
def chat_image(complaint_id: int, comment_id: int):
    """Serve a chat image strictly to the Student owner or targeted/assigned Faculty."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)
    msg = ComplaintComment.query.filter_by(
        comment_id=comment_id, complaint_id=complaint.complaint_id
    ).first_or_404()
    if not msg.image_key:
        abort(404)
    fetched = fetch_complaint_attachment(msg.image_key)
    if fetched is None:
        abort(404)
    raw_bytes, content_type = fetched
    return Response(
        raw_bytes,
        mimetype=content_type,
        headers={"Cache-Control": "private, max-age=300"},
    )


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _get_ice_servers() -> list[dict]:
    servers: list[dict] = [
        {
            "urls": [
                "stun:stun.l.google.com:19302",
                "stun:stun1.l.google.com:19302",
                "stun:stun2.l.google.com:19302",
                "stun:global.stun.twilio.com:3478",
            ]
        }
    ]
    turn_url = os.environ.get("TURN_URL", "").strip()
    if turn_url:
        entry: dict = {"urls": [u.strip() for u in turn_url.split(",") if u.strip()]}
        turn_user = os.environ.get("TURN_USERNAME", "").strip()
        turn_cred = os.environ.get("TURN_CREDENTIAL", "").strip()
        if turn_user:
            entry["username"] = turn_user
        if turn_cred:
            entry["credential"] = turn_cred
        servers.append(entry)
    return servers


def _log_call_event(session: ComplaintCallSession, label: str) -> None:
    """Record a call summary bubble inside the complaint chat timeline."""
    db.session.add(
        ComplaintComment(
            complaint_id=session.complaint_id,
            author_id=session.caller_id,
            body=f"__CALL__|{session.call_type}|{label}",
            seen_at=_utcnow_naive(),
        )
    )


def _expire_stale_calls(complaint_id: int) -> None:
    cutoff = _utcnow_naive() - timedelta(seconds=60)
    stale = ComplaintCallSession.query.filter(
        ComplaintCallSession.complaint_id == complaint_id,
        ComplaintCallSession.status == "ringing",
        ComplaintCallSession.started_at < cutoff,
    ).all()
    if stale:
        now = _utcnow_naive()
        for row in stale:
            row.status = "missed"
            row.ended_at = now
            _log_call_event(row, "Missed")
        db.session.commit()


def _get_call_peer_id(complaint: Complaint, user_id: int) -> int | None:
    if user_id == complaint.user_id:
        return complaint.assigned_admin_id
    return complaint.user_id


def _is_user_in_other_call(user_id: int | None, exclude_complaint_id: int) -> bool:
    """Return True if `user_id` is currently ringing or active in a call on another complaint."""
    if not user_id:
        return False
    cutoff = _utcnow_naive() - timedelta(seconds=60)
    rows = (
        ComplaintCallSession.query.join(
            Complaint, ComplaintCallSession.complaint_id == Complaint.complaint_id
        )
        .filter(
            ComplaintCallSession.complaint_id != exclude_complaint_id,
            db.or_(
                ComplaintCallSession.status == "active",
                db.and_(
                    ComplaintCallSession.status == "ringing",
                    ComplaintCallSession.started_at >= cutoff,
                ),
            ),
            db.or_(
                Complaint.user_id == user_id,
                Complaint.assigned_admin_id == user_id,
                ComplaintCallSession.caller_id == user_id,
            ),
        )
        .first()
    )
    return rows is not None


def _get_waiting_call_for_user(viewer: User, exclude_complaint_id: int) -> dict | None:
    """Return details of another complaint's ringing call targeting `viewer` (Call Waiting)."""
    cutoff = _utcnow_naive() - timedelta(seconds=60)
    row = (
        ComplaintCallSession.query.join(
            Complaint, ComplaintCallSession.complaint_id == Complaint.complaint_id
        )
        .filter(
            ComplaintCallSession.complaint_id != exclude_complaint_id,
            ComplaintCallSession.status == "ringing",
            ComplaintCallSession.started_at >= cutoff,
            ComplaintCallSession.caller_id != viewer.user_id,
            db.or_(
                Complaint.user_id == viewer.user_id,
                Complaint.assigned_admin_id == viewer.user_id,
            ),
        )
        .order_by(ComplaintCallSession.call_id.desc())
        .first()
    )
    if not row:
        return None
    other_c = db.session.get(Complaint, row.complaint_id)
    if not other_c:
        return None
    target_url = (
        url_for("faculty.complaint_detail", complaint_id=other_c.complaint_id)
        if viewer.is_faculty
        else url_for("complaints.detail", complaint_id=other_c.complaint_id)
    )
    return {
        "call_id": row.call_id,
        "complaint_id": other_c.complaint_id,
        "reference_number": other_c.reference_number,
        "caller_name": _masked_caller_name(other_c, row.caller, viewer),
        "url": target_url,
    }


def _masked_caller_name(complaint: Complaint, caller: User, viewer: User) -> str:
    if complaint.is_anonymous and viewer.is_faculty and caller.is_student:
        return "Anonymous Student"
    return caller.full_name


@complaints_bp.route("/<int:complaint_id>/call/status", methods=["GET"])
@user_required
def call_status(complaint_id: int):
    """Poll active/ringing WebRTC call state & trickle ICE candidates."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)

    is_completed = complaint.status in ("Resolved", "Closed")
    if is_completed:
        return jsonify({"is_completed": True, "call": None, "ice_servers": []})

    _expire_stale_calls(complaint.complaint_id)

    active_call = (
        ComplaintCallSession.query.filter(
            ComplaintCallSession.complaint_id == complaint.complaint_id,
            ComplaintCallSession.status.in_(("ringing", "active")),
        )
        .order_by(ComplaintCallSession.call_id.desc())
        .first()
    )

    last_call_id = request.args.get("last_call_id", type=int)
    after_ice_id = request.args.get("after_ice_id", default=0, type=int) or 0

    if active_call is None:
        last_status = None
        if last_call_id:
            prev = ComplaintCallSession.query.filter_by(
                call_id=last_call_id, complaint_id=complaint.complaint_id
            ).first()
            if prev:
                last_status = prev.status
        return jsonify(
            {
                "is_completed": False,
                "call": None,
                "last_call_status": last_status,
                "ice_servers": _get_ice_servers(),
            }
        )

    is_caller = active_call.caller_id == current_user.user_id
    ice_rows = (
        ComplaintCallIce.query.filter(
            ComplaintCallIce.call_id == active_call.call_id,
            ComplaintCallIce.sender_id != current_user.user_id,
            ComplaintCallIce.ice_id > after_ice_id,
        )
        .order_by(ComplaintCallIce.ice_id.asc())
        .all()
    )

    candidates = []
    max_ice_id = after_ice_id
    for row in ice_rows:
        max_ice_id = max(max_ice_id, row.ice_id)
        try:
            candidates.append(json.loads(row.candidate_json))
        except ValueError:
            continue

    peer_id = _get_call_peer_id(complaint, current_user.user_id)
    peer_busy = bool(
        is_caller
        and active_call.status == "ringing"
        and _is_user_in_other_call(peer_id, complaint.complaint_id)
    )
    waiting_call = (
        _get_waiting_call_for_user(current_user, complaint.complaint_id)
        if active_call.status in ("ringing", "active")
        else None
    )

    return jsonify(
        {
            "is_completed": False,
            "ice_servers": _get_ice_servers(),
            "peer_busy": peer_busy,
            "waiting_call": waiting_call,
            "call": {
                "call_id": active_call.call_id,
                "call_type": active_call.call_type,
                "status": active_call.status,
                "is_caller": is_caller,
                "caller_name": _masked_caller_name(
                    complaint, active_call.caller, current_user
                ),
                "offer_sdp": None if is_caller else active_call.offer_sdp,
                "answer_sdp": active_call.answer_sdp if is_caller else None,
                "candidates": candidates,
                "last_ice_id": max_ice_id,
            },
        }
    )


@complaints_bp.route("/<int:complaint_id>/call/start", methods=["POST"])
@user_required
def call_start(complaint_id: int):
    """Initiate a Student <-> Faculty WebRTC voice or video call."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)
    if complaint.status in ("Resolved", "Closed"):
        return jsonify({"error": "Cannot start a call on a completed complaint."}), 400

    data = request.get_json(silent=True) or {}
    call_type = str(data.get("call_type", "audio")).strip().lower()
    offer_sdp = str(data.get("offer_sdp", "")).strip()
    if call_type != "audio":
        return jsonify({"error": "Only voice calls are supported."}), 400
    if not offer_sdp:
        return jsonify({"error": "Missing WebRTC offer."}), 400

    _expire_stale_calls(complaint.complaint_id)

    existing = ComplaintCallSession.query.filter(
        ComplaintCallSession.complaint_id == complaint.complaint_id,
        ComplaintCallSession.status.in_(("ringing", "active")),
    ).all()
    now = _utcnow_naive()
    for row in existing:
        if row.caller_id != current_user.user_id:
            return jsonify({"error": "A call is already in progress."}), 409
        row.status = "ended"
        row.ended_at = now

    session = ComplaintCallSession(
        complaint_id=complaint.complaint_id,
        caller_id=current_user.user_id,
        call_type=call_type,
        status="ringing",
        offer_sdp=offer_sdp,
        started_at=now,
    )
    peer_id = _get_call_peer_id(complaint, current_user.user_id)
    peer_busy = _is_user_in_other_call(peer_id, complaint.complaint_id)

    db.session.add(session)
    db.session.commit()
    notify_incoming_call(complaint, current_user, is_call_waiting=peer_busy)
    return jsonify(
        {
            "call_id": session.call_id,
            "status": session.status,
            "peer_busy": peer_busy,
        }
    ), 201


@complaints_bp.route("/<int:complaint_id>/call/<int:call_id>/answer", methods=["POST"])
@user_required
def call_answer(complaint_id: int, call_id: int):
    """Accept an incoming WebRTC call and store the SDP answer."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)

    session = ComplaintCallSession.query.filter_by(
        call_id=call_id, complaint_id=complaint.complaint_id
    ).first_or_404()
    if session.caller_id == current_user.user_id:
        abort(403)
    if session.status != "ringing":
        return jsonify({"error": "Call is no longer ringing."}), 400

    data = request.get_json(silent=True) or {}
    answer_sdp = str(data.get("answer_sdp", "")).strip()
    if not answer_sdp:
        return jsonify({"error": "Missing WebRTC answer."}), 400

    now = _utcnow_naive()
    session.answer_sdp = answer_sdp
    session.status = "active"
    session.answered_at = now
    db.session.commit()
    return jsonify({"call_id": session.call_id, "status": session.status})


@complaints_bp.route("/<int:complaint_id>/call/<int:call_id>/ice", methods=["POST"])
@user_required
def call_ice(complaint_id: int, call_id: int):
    """Store a trickle ICE candidate for the peer to fetch."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)

    session = ComplaintCallSession.query.filter_by(
        call_id=call_id, complaint_id=complaint.complaint_id
    ).first_or_404()
    if session.status not in ("ringing", "active"):
        return jsonify({"error": "Call has ended."}), 400

    data = request.get_json(silent=True) or {}
    candidate = data.get("candidate")
    if not candidate:
        return jsonify({"error": "Missing ICE candidate."}), 400

    db.session.add(
        ComplaintCallIce(
            call_id=session.call_id,
            sender_id=current_user.user_id,
            candidate_json=json.dumps(candidate),
        )
    )
    db.session.commit()
    return jsonify({"ok": True}), 201


@complaints_bp.route("/<int:complaint_id>/call/<int:call_id>/end", methods=["POST"])
@user_required
def call_end(complaint_id: int, call_id: int):
    """End or decline a WebRTC call."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)

    session = ComplaintCallSession.query.filter_by(
        call_id=call_id, complaint_id=complaint.complaint_id
    ).first_or_404()
    data = request.get_json(silent=True) or {}
    reason = str(data.get("reason", "ended")).strip().lower()
    if reason not in ("ended", "declined"):
        reason = "ended"

    if session.status in ("ringing", "active"):
        was_ringing = session.status == "ringing"
        session.status = "declined" if (reason == "declined" and was_ringing) else "ended"
        session.ended_at = _utcnow_naive()
        if session.status == "declined":
            _log_call_event(session, "Declined")
        elif session.answered_at:
            secs = max(0, int((session.ended_at - session.answered_at).total_seconds()))
            mins, rem = divmod(secs, 60)
            _log_call_event(session, f"{mins:02d}:{rem:02d}")
        else:
            _log_call_event(session, "No answer")
        db.session.commit()
    return jsonify({"call_id": session.call_id, "status": session.status})


@complaints_bp.route("/<int:complaint_id>/comments", methods=["POST"])
@user_required
def add_comment(complaint_id: int):
    """Fallback form POST for Student <-> Faculty chat."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if not _can_chat_in_complaint(complaint, current_user):
        abort(403)
    if complaint.status in ("Resolved", "Closed"):
        flash("This complaint is completed and chat is closed.", "warning")
        return redirect(url_for("complaints.detail", complaint_id=complaint_id))

    body = request.form.get("body", "").strip()
    if not body or len(body) < 1:
        flash("Please enter a message before posting.", "danger")
    elif len(body) > 2000:
        flash("Message must not exceed 2,000 characters.", "danger")
    else:
        db.session.add(
            ComplaintComment(
                complaint_id=complaint.complaint_id,
                author_id=current_user.user_id,
                body=body,
            )
        )
        db.session.commit()
        notify_comment_added(complaint, current_user)
        flash("Message sent.", "success")

    if current_user.is_faculty and complaint.user_id != current_user.user_id:
        return redirect(url_for("faculty.complaint_detail", complaint_id=complaint_id))
    return redirect(url_for("complaints.detail", complaint_id=complaint_id))


@complaints_bp.route("/<int:complaint_id>/confirm-resolution", methods=["POST"])
@user_required
def confirm_resolution(complaint_id: int):
    """Student confirms a Resolved complaint is fixed, rates 1–5, and closes it."""
    from datetime import datetime, timezone
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if complaint.user_id != current_user.user_id:
        abort(403)
    if complaint.status != "Resolved":
        flash("Only Resolved complaints can be confirmed and closed.", "warning")
        return redirect(url_for("complaints.detail", complaint_id=complaint_id))

    rating_raw = request.form.get("rating", "").strip()
    feedback = request.form.get("feedback", "").strip()[:500]
    rating = int(rating_raw) if rating_raw.isdigit() and 1 <= int(rating_raw) <= 5 else None
    if rating_raw and rating is None:
        flash("Rating must be between 1 and 5.", "danger")
        return redirect(url_for("complaints.detail", complaint_id=complaint_id))

    if rating is not None:
        complaint.student_rating = rating
        complaint.rated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    if feedback:
        complaint.student_feedback = feedback

    note = "Student confirmed the issue is resolved and closed the complaint."
    if rating:
        note = f"Student confirmed resolution ({rating}/5 stars) and closed the complaint."
    update_complaint_status(
        complaint=complaint,
        actor=current_user,
        new_status="Closed",
        note=note,
    )
    flash("Thank you! Your complaint has been marked Closed.", "success")
    return redirect(url_for("complaints.detail", complaint_id=complaint_id))


@complaints_bp.route("/<int:complaint_id>/reopen", methods=["POST"])
@user_required
def reopen_by_student(complaint_id: int):
    """Student reopens a Resolved complaint if the issue is still not fixed."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    if complaint.user_id != current_user.user_id:
        abort(403)
    if complaint.status != "Resolved":
        flash("Only Resolved complaints can be reopened by the submitter.", "warning")
        return redirect(url_for("complaints.detail", complaint_id=complaint_id))

    reason = request.form.get("reopen_reason", "").strip()
    if len(reason) < 5:
        flash("Please provide a brief reason (at least 5 characters) for reopening.", "danger")
        return redirect(url_for("complaints.detail", complaint_id=complaint_id))

    update_complaint_status(
        complaint=complaint,
        actor=current_user,
        new_status="Reopened",
        note=f"Reopened by submitter: {reason[:450]}",
    )
    flash("Complaint reopened. The assigned faculty/admin has been notified.", "info")
    return redirect(url_for("complaints.detail", complaint_id=complaint_id))
