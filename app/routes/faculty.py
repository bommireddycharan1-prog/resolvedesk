"""Faculty portal blueprint: incoming targeted requests, atomic first-to-accept,
and resolution updates for accepted complaints.
"""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from app.extensions import db
from app.models import Complaint, ComplaintRecipient
from app.services.complaint_service import (
    accept_complaint,
    get_faculty_dashboard_data,
    update_complaint_status,
)
from app.services.validation import faculty_required

faculty_bp = Blueprint("faculty", __name__, url_prefix="/faculty")


@faculty_bp.route("/dashboard")
@faculty_required
def dashboard():
    data = get_faculty_dashboard_data(current_user.user_id)
    return render_template("faculty/dashboard.html", data=data)


@faculty_bp.route("/complaints/<int:complaint_id>")
@faculty_required
def complaint_detail(complaint_id: int):
    complaint = (
        Complaint.query.options(
            db.joinedload(Complaint.user),
            db.joinedload(Complaint.category),
            db.joinedload(Complaint.department),
            db.joinedload(Complaint.assigned_admin),
            db.joinedload(Complaint.recipients).joinedload(ComplaintRecipient.faculty),
        )
        .filter_by(complaint_id=complaint_id)
        .first_or_404()
    )

    recipient_row = ComplaintRecipient.query.filter_by(
        complaint_id=complaint_id, faculty_id=current_user.user_id
    ).first()

    is_claimer = complaint.assigned_admin_id == current_user.user_id
    can_accept = (
        recipient_row is not None
        and recipient_row.response_status == "Pending"
        and complaint.assigned_admin_id is None
        and complaint.status == "Pending"
    )

    # Strict access: only claiming faculty, pending targeted recipient, or admin
    if not current_user.is_admin and not is_claimer and not can_accept:
        if recipient_row is not None and recipient_row.response_status == "Dismissed":
            flash("This complaint was already accepted by another faculty member.", "info")
            return redirect(url_for("faculty.dashboard"))
        abort(403)

    next_statuses = complaint.allowed_next_statuses() if (is_claimer or current_user.is_admin) else ()
    return render_template(
        "faculty/complaint_details.html",
        complaint=complaint,
        can_accept=can_accept,
        is_claimer=is_claimer,
        next_statuses=next_statuses,
    )


@faculty_bp.route("/complaints/<int:complaint_id>/accept", methods=["POST"])
@faculty_required
def accept(complaint_id: int):
    try:
        complaint = accept_complaint(complaint_id=complaint_id, faculty=current_user)
        flash(
            f"You accepted {complaint.reference_number}. Status is now In Progress and it has been removed from other faculty queues.",
            "success",
        )
        return redirect(url_for("faculty.complaint_detail", complaint_id=complaint_id))
    except PermissionError:
        abort(403)
    except ValueError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("faculty.dashboard"))


@faculty_bp.route("/complaints/<int:complaint_id>/status", methods=["POST"])
@faculty_required
def change_status(complaint_id: int):
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)

    if not current_user.is_admin and complaint.assigned_admin_id != current_user.user_id:
        abort(403)

    new_status = request.form.get("new_status", "").strip()
    note = request.form.get("status_note", "").strip()
    resolution_notes = request.form.get("resolution_notes", "").strip()

    try:
        update_complaint_status(
            complaint=complaint,
            actor=current_user,
            new_status=new_status,
            note=note,
            resolution_notes=resolution_notes or None,
        )
        flash(f"Complaint status updated to {new_status}.", "success")
    except ValueError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("faculty.complaint_detail", complaint_id=complaint_id))
