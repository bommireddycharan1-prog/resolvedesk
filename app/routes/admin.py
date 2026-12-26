"""Administrator portal blueprint."""

from datetime import datetime, timezone
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func
from app.extensions import db
from app.models import (
    ACADEMIC_LEVELS,
    AcademicProgramme,
    AdminAuditLog,
    Category,
    Complaint,
    Department,
    PRIORITIES,
    STATUSES,
    User,
    YEARS_BY_LEVEL,
)
from app.services.audit_service import record_admin_action
from app.services.complaint_service import (
    apply_complaint_filters,
    assign_complaint,
    delete_complaint,
    get_admin_dashboard_stats,
    run_periodic_maintenance,
    update_complaint_status,
)
from app.services.validation import admin_required, validate_email

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    try:
        run_periodic_maintenance(interval_seconds=21600)
    except Exception:
        db.session.rollback()
    data = get_admin_dashboard_stats()
    return render_template("admin/dashboard.html", data=data)


@admin_bp.route("/complaints")
@admin_required
def complaints():
    search = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    category_id = request.args.get("category_id", "").strip()
    priority = request.args.get("priority", "").strip()
    department_id = request.args.get("department_id", "").strip()
    academic_level = request.args.get("academic_level", "").strip()
    programme_id = request.args.get("programme_id", "").strip()
    year_of_study = request.args.get("year_of_study", "").strip()
    sort = request.args.get("sort", "newest").strip()
    page = request.args.get("page", 1, type=int)

    query = Complaint.query.options(
        db.joinedload(Complaint.user).joinedload(User.programme),
        db.joinedload(Complaint.category),
        db.joinedload(Complaint.department),
        db.joinedload(Complaint.assigned_admin),
    )

    query = apply_complaint_filters(
        query,
        search=search,
        status=status,
        category_id=category_id,
        priority=priority,
        department_id=department_id,
        academic_level=academic_level,
        programme_id=programme_id,
        year_of_study=year_of_study,
        sort=sort,
        include_user_search=True,
    )

    per_page = current_app.config.get("ITEMS_PER_PAGE", 10)
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    categories = Category.query.filter_by(is_active=True).order_by(Category.category_name).all()
    departments = Department.query.filter_by(is_active=True).order_by(Department.department_name).all()
    programmes = AcademicProgramme.query.order_by(AcademicProgramme.academic_level, AcademicProgramme.programme_name).all()
    all_years = ("1st Year", "2nd Year", "3rd Year", "4th Year", "Research Scholar")

    return render_template(
        "admin/complaints.html",
        complaints=pagination.items,
        pagination=pagination,
        categories=categories,
        departments=departments,
        programmes=programmes,
        academic_levels=ACADEMIC_LEVELS,
        all_years=all_years,
        statuses=STATUSES,
        priorities=PRIORITIES,
        filters={
            "q": search,
            "status": status,
            "category_id": category_id,
            "priority": priority,
            "department_id": department_id,
            "academic_level": academic_level,
            "programme_id": programme_id,
            "year_of_study": year_of_study,
            "sort": sort,
        },
    )


@admin_bp.route("/complaints/<int:complaint_id>")
@admin_required
def complaint_detail(complaint_id: int):
    complaint = (
        Complaint.query.options(
            db.joinedload(Complaint.user),
            db.joinedload(Complaint.category),
            db.joinedload(Complaint.department),
            db.joinedload(Complaint.assigned_admin),
        )
        .filter_by(complaint_id=complaint_id)
        .first_or_404()
    )
    admins = User.query.filter_by(role="ADMIN", is_active=True).order_by(User.full_name).all()
    departments = Department.query.filter_by(is_active=True).order_by(Department.department_name).all()
    next_statuses = complaint.allowed_next_statuses()

    return render_template(
        "admin/complaint_details.html",
        complaint=complaint,
        admins=admins,
        departments=departments,
        next_statuses=next_statuses,
    )


@admin_bp.route("/complaints/<int:complaint_id>/assign", methods=["POST"])
@admin_required
def assign(complaint_id: int):
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)

    admin_raw = request.form.get("assigned_admin_id", "").strip()
    dept_raw = request.form.get("department_id", "").strip()
    note = request.form.get("assignment_note", "").strip()

    assigned_admin_id = int(admin_raw) if admin_raw.isdigit() else None
    department_id = int(dept_raw) if dept_raw.isdigit() else None

    try:
        assign_complaint(
            complaint=complaint,
            actor=current_user,
            assigned_admin_id=assigned_admin_id,
            department_id=department_id,
            note=note,
        )
        flash("Assignment saved and recorded in history.", "success")
    except ValueError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.complaint_detail", complaint_id=complaint_id))


@admin_bp.route("/complaints/<int:complaint_id>/status", methods=["POST"])
@admin_required
def change_status(complaint_id: int):
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)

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

    return redirect(url_for("admin.complaint_detail", complaint_id=complaint_id))


@admin_bp.route("/complaints/<int:complaint_id>/resolution", methods=["POST"])
@admin_required
def save_resolution(complaint_id: int):
    """Update resolution notes without forcing a status change."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)

    notes = request.form.get("resolution_notes", "").strip()
    if not notes:
        flash("Resolution notes cannot be empty.", "danger")
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint_id))

    complaint.resolution_notes = notes
    db.session.commit()
    flash("Resolution notes updated.", "success")
    return redirect(url_for("admin.complaint_detail", complaint_id=complaint_id))


@admin_bp.route("/complaints/<int:complaint_id>/delete", methods=["POST"])
@admin_required
def remove_complaint(complaint_id: int):
    """Explicit admin deletion for duplicate/invalid complaints."""
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)
    ref = delete_complaint(complaint)
    flash(f"Complaint {ref} and its history logs have been permanently deleted.", "success")
    return redirect(url_for("admin.complaints"))


@admin_bp.route("/users")
@admin_required
def users():
    search = request.args.get("q", "").strip()
    role_filter = request.args.get("role", "").strip().upper()
    department_id = request.args.get("department_id", "").strip()
    programme_id = request.args.get("programme_id", "").strip()
    year_of_study = request.args.get("year_of_study", "").strip()
    page = request.args.get("page", 1, type=int)

    counts_subq = (
        db.session.query(
            Complaint.user_id,
            func.count(Complaint.complaint_id).label("complaint_count"),
        )
        .filter(Complaint.is_anonymous.is_(False))
        .group_by(Complaint.user_id)
        .subquery()
    )

    query = (
        db.session.query(User, func.coalesce(counts_subq.c.complaint_count, 0).label("complaint_count"))
        .options(db.joinedload(User.department), db.joinedload(User.programme))
        .outerjoin(counts_subq, User.user_id == counts_subq.c.user_id)
    )

    if search:
        term = f"%{search}%"
        query = query.filter(
            (User.full_name.ilike(term))
            | (User.email.ilike(term))
            | (User.phone.ilike(term))
            | (User.roll_number.ilike(term))
        )
    if role_filter in ("USER", "FACULTY", "ADMIN"):
        query = query.filter(User.role == role_filter)
    if department_id.isdigit():
        query = query.filter(User.department_id == int(department_id))
    if programme_id.isdigit():
        query = query.filter(User.academic_programme_id == int(programme_id))
    if year_of_study:
        query = query.filter(User.year_of_study == year_of_study)

    query = query.order_by(User.created_at.desc())
    per_page = current_app.config.get("ITEMS_PER_PAGE", 10)
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    departments = Department.query.order_by(Department.department_name).all()
    programmes = AcademicProgramme.query.order_by(AcademicProgramme.academic_level, AcademicProgramme.programme_name).all()
    all_years = ("1st Year", "2nd Year", "3rd Year", "4th Year", "Research Scholar")

    return render_template(
        "admin/users.html",
        user_rows=pagination.items,
        pagination=pagination,
        departments=departments,
        programmes=programmes,
        all_years=all_years,
        filters={
            "q": search,
            "role": role_filter,
            "department_id": department_id,
            "programme_id": programme_id,
            "year_of_study": year_of_study,
        },
    )


@admin_bp.route("/users/<int:user_id>")
@admin_required
def user_detail(user_id: int):
    target_user = db.session.get(User, user_id)
    if target_user is None:
        abort(404)
    user_complaints = (
        Complaint.query.options(
            db.joinedload(Complaint.category),
            db.joinedload(Complaint.department),
        )
        .filter_by(user_id=user_id, is_anonymous=False)
        .order_by(Complaint.created_at.desc())
        .all()
    )
    return render_template(
        "admin/user_detail.html",
        target_user=target_user,
        complaints=user_complaints,
    )


@admin_bp.route("/users/<int:user_id>/toggle-active", methods=["POST"])
@admin_required
def toggle_user_active(user_id: int):
    target = db.session.get(User, user_id)
    if target is None:
        abort(404)
    if target.user_id == current_user.user_id:
        flash("You cannot deactivate your own administrator account.", "warning")
        return redirect(url_for("admin.users"))

    target.is_active = not target.is_active
    db.session.commit()
    state = "reactivated" if target.is_active else "deactivated"
    record_admin_action(
        current_user,
        "USER_REACTIVATED" if target.is_active else "USER_DEACTIVATED",
        "User",
        f"{target.full_name} ({target.email})",
        f"Account {state}.",
    )
    flash(f"Account for {target.full_name} has been {state}.", "success")
    return redirect(request.referrer or url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def delete_user(user_id: int):
    """Permanently delete a user and all associated records/attachments so their email can re-register fresh."""
    from app.models import (
        Assignment,
        ComplaintComment,
        ComplaintRecipient,
        EmailOtpToken,
        Notification,
        PendingRegistration,
        StatusLog,
    )
    from app.services.storage_service import delete_complaint_attachment

    target = db.session.get(User, user_id)
    if target is None:
        abort(404)
    if target.user_id == current_user.user_id:
        flash("You cannot delete your own administrator account.", "warning")
        return redirect(url_for("admin.users"))

    deleted_email = target.email
    deleted_name = target.full_name

    # Collect attachment keys of owned complaints so B2/local files are also cleaned up
    owned_complaints = Complaint.query.filter_by(user_id=target.user_id).all()
    owned_cids = [c.complaint_id for c in owned_complaints]
    attachment_keys = [c.attachment_key for c in owned_complaints if c.attachment_key]

    # Detach any complaints assigned to this user (when deleting a faculty/staff member)
    Complaint.query.filter_by(assigned_admin_id=target.user_id).update(
        {"assigned_admin_id": None}, synchronize_session=False
    )

    # Remove dependent rows in FK-safe order
    if owned_cids:
        ComplaintRecipient.query.filter(ComplaintRecipient.complaint_id.in_(owned_cids)).delete(synchronize_session=False)
        ComplaintComment.query.filter(ComplaintComment.complaint_id.in_(owned_cids)).delete(synchronize_session=False)
        Assignment.query.filter(Assignment.complaint_id.in_(owned_cids)).delete(synchronize_session=False)
        StatusLog.query.filter(StatusLog.complaint_id.in_(owned_cids)).delete(synchronize_session=False)
        Notification.query.filter(Notification.complaint_id.in_(owned_cids)).delete(synchronize_session=False)
        Complaint.query.filter(Complaint.complaint_id.in_(owned_cids)).delete(synchronize_session=False)

    ComplaintRecipient.query.filter_by(faculty_id=target.user_id).delete(synchronize_session=False)
    ComplaintComment.query.filter_by(author_id=target.user_id).delete(synchronize_session=False)
    Assignment.query.filter_by(assigned_to=target.user_id).update({"assigned_to": None}, synchronize_session=False)
    Assignment.query.filter_by(assigned_by=target.user_id).delete(synchronize_session=False)
    StatusLog.query.filter_by(changed_by=target.user_id).delete(synchronize_session=False)
    Notification.query.filter_by(user_id=target.user_id).delete(synchronize_session=False)
    EmailOtpToken.query.filter_by(email=deleted_email).delete(synchronize_session=False)
    PendingRegistration.query.filter_by(email=deleted_email).delete(synchronize_session=False)

    db.session.delete(target)
    db.session.commit()

    for key in attachment_keys:
        delete_complaint_attachment(key)

    record_admin_action(
        current_user,
        "USER_DELETED",
        "User",
        f"{deleted_name} ({deleted_email})",
        f"Permanently deleted account and {len(owned_cids)} owned complaint(s).",
    )
    flash(
        f"Permanently deleted {deleted_name} ({deleted_email}) and all associated records. That email can now register a new account.",
        "success",
    )
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/verify-email", methods=["POST"])
@admin_required
def verify_user_email(user_id: int):
    """Explicit admin-managed verification for migrated/legacy accounts."""
    from app.services.notification_service import notify_faculty_approved
    target = db.session.get(User, user_id)
    if target is None:
        abort(404)
    if target.email_verified:
        flash(f"{target.email} is already verified.", "info")
    else:
        target.email_verified = True
        target.email_verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.session.commit()
        record_admin_action(
            current_user,
            "EMAIL_MANUALLY_VERIFIED",
            "User",
            f"{target.full_name} ({target.email})",
            "Verified email manually by administrator.",
        )
        flash(f"Email verified manually for {target.full_name}.", "success")
    return redirect(request.referrer or url_for("admin.user_detail", user_id=user_id))


@admin_bp.route("/users/<int:user_id>/approve-faculty", methods=["POST"])
@admin_required
def approve_faculty(user_id: int):
    """Approve a verified self-registered Faculty account."""
    from app.services.notification_service import notify_faculty_approved
    target = db.session.get(User, user_id)
    if target is None:
        abort(404)
    if not target.is_faculty:
        flash("Only Faculty accounts require faculty approval.", "info")
    elif target.is_faculty_approved:
        flash(f"{target.full_name} is already approved as Faculty.", "info")
    else:
        target.is_faculty_approved = True
        db.session.commit()
        notify_faculty_approved(target)
        record_admin_action(
            current_user,
            "FACULTY_APPROVED",
            "User",
            f"{target.full_name} ({target.email})",
            "Approved Faculty account for complaint routing.",
        )
        flash(f"Approved Faculty account for {target.full_name}. They can now log in and receive complaints.", "success")
    return redirect(request.referrer or url_for("admin.users"))


@admin_bp.route("/sla/check", methods=["POST"])
@admin_required
def check_sla():
    """Manually trigger SLA overdue escalation check and alert admins."""
    from app.services.notification_service import notify_sla_overdue
    open_items = Complaint.query.filter(
        Complaint.status.in_(("Pending", "Assigned", "In Progress", "Reopened"))
    ).all()
    overdue = [c for c in open_items if c.is_overdue]
    if not overdue:
        flash("All open complaints are currently within SLA thresholds.", "success")
    else:
        notified = notify_sla_overdue(overdue)
        record_admin_action(
            current_user,
            "SLA_CHECK_TRIGGERED",
            "System",
            f"{len(overdue)} overdue complaint(s)",
            f"Alerted {notified} administrator(s).",
        )
        flash(f"SLA alert sent for {len(overdue)} overdue complaint(s) to {notified} administrator(s).", "warning")
    return redirect(request.referrer or url_for("admin.dashboard"))


@admin_bp.route("/departments", methods=["GET", "POST"])
@admin_required
def departments():
    """List, create, and manage operational departments."""
    if request.method == "POST":
        name = request.form.get("department_name", "").strip()
        description = request.form.get("description", "").strip()
        contact_email = request.form.get("contact_email", "").strip().lower()

        if not name or len(name) < 2 or len(name) > 100:
            flash("Department name must be between 2 and 100 characters.", "danger")
        elif Department.query.filter(func.lower(Department.department_name) == name.lower()).first():
            flash("A department with that name already exists.", "danger")
        elif contact_email and validate_email(contact_email):
            flash("Please provide a valid department contact email.", "danger")
        else:
            dept = Department(
                department_name=name,
                description=description or None,
                contact_email=contact_email or None,
                is_active=True,
            )
            db.session.add(dept)
            db.session.commit()
            flash(f"Department '{name}' added successfully.", "success")
            return redirect(url_for("admin.departments"))

    counts_subq = (
        db.session.query(
            Complaint.department_id,
            func.count(Complaint.complaint_id).label("complaint_count"),
        )
        .group_by(Complaint.department_id)
        .subquery()
    )
    staff_subq = (
        db.session.query(
            User.department_id,
            func.count(User.user_id).label("staff_count"),
        )
        .filter(
            User.role == "FACULTY",
            User.is_active.is_(True),
            User.is_faculty_approved.is_(True),
        )
        .group_by(User.department_id)
        .subquery()
    )
    rows = (
        db.session.query(
            Department,
            func.coalesce(counts_subq.c.complaint_count, 0).label("complaint_count"),
            func.coalesce(staff_subq.c.staff_count, 0).label("staff_count"),
        )
        .outerjoin(counts_subq, Department.department_id == counts_subq.c.department_id)
        .outerjoin(staff_subq, Department.department_id == staff_subq.c.department_id)
        .order_by(Department.department_name.asc())
        .all()
    )
    return render_template("admin/departments.html", department_rows=rows)


@admin_bp.route("/departments/<int:department_id>/toggle", methods=["POST"])
@admin_required
def toggle_department(department_id: int):
    dept = db.session.get(Department, department_id)
    if dept is None:
        abort(404)
    dept.is_active = not dept.is_active
    db.session.commit()
    state = "activated" if dept.is_active else "deactivated"
    flash(f"Department '{dept.department_name}' {state}.", "success")
    return redirect(url_for("admin.departments"))


@admin_bp.route("/programmes")
@admin_required
def programmes():
    """Complete directory of all 11 official departments and 24 programmes."""
    level_filter = request.args.get("level", "").strip()

    prog_student_subq = (
        db.session.query(
            User.academic_programme_id,
            func.count(User.user_id).label("student_count"),
        )
        .group_by(User.academic_programme_id)
        .subquery()
    )

    prog_query = (
        db.session.query(
            AcademicProgramme,
            Department,
            func.coalesce(prog_student_subq.c.student_count, 0).label("student_count"),
        )
        .join(Department, AcademicProgramme.department_id == Department.department_id)
        .outerjoin(prog_student_subq, AcademicProgramme.id == prog_student_subq.c.academic_programme_id)
    )
    if level_filter and level_filter in ACADEMIC_LEVELS:
        prog_query = prog_query.filter(AcademicProgramme.academic_level == level_filter)

    programme_rows = prog_query.order_by(
        AcademicProgramme.academic_level.asc(),
        AcademicProgramme.programme_name.asc(),
    ).all()

    dept_prog_subq = (
        db.session.query(
            AcademicProgramme.department_id,
            func.count(AcademicProgramme.id).label("programme_count"),
        )
        .group_by(AcademicProgramme.department_id)
        .subquery()
    )
    dept_rows = (
        db.session.query(
            Department,
            func.coalesce(dept_prog_subq.c.programme_count, 0).label("programme_count"),
        )
        .outerjoin(dept_prog_subq, Department.department_id == dept_prog_subq.c.department_id)
        .order_by(Department.department_name.asc())
        .all()
    )

    level_counts = {
        lvl: cnt
        for lvl, cnt in db.session.query(
            AcademicProgramme.academic_level, func.count(AcademicProgramme.id)
        )
        .group_by(AcademicProgramme.academic_level)
        .all()
    }
    total_programmes = AcademicProgramme.query.count()

    return render_template(
        "admin/programmes.html",
        programme_rows=programme_rows,
        dept_rows=dept_rows,
        academic_levels=ACADEMIC_LEVELS,
        level_counts=level_counts,
        total_programmes=total_programmes,
        level_filter=level_filter,
    )


@admin_bp.route("/programmes/<int:programme_id>/toggle", methods=["POST"])
@admin_required
def toggle_programme(programme_id: int):
    """Safely activate/deactivate a programme without deleting referenced data."""
    prog = db.session.get(AcademicProgramme, programme_id)
    if prog is None:
        abort(404)
    prog.is_active = not prog.is_active
    db.session.commit()
    state = "activated" if prog.is_active else "deactivated"
    record_admin_action(
        current_user,
        "PROGRAMME_TOGGLED",
        "Programme",
        f"{prog.programme_code} — {prog.programme_name}",
        f"Programme {state}.",
    )
    flash(f"Programme '{prog.programme_code}' {state}.", "success")
    return redirect(request.referrer or url_for("admin.programmes"))


@admin_bp.route("/audit-logs")
@admin_required
def audit_logs():
    """Display the immutable log of sensitive administrator actions."""
    action_filter = request.args.get("action", "").strip()
    q = AdminAuditLog.query
    if action_filter:
        q = q.filter(AdminAuditLog.action == action_filter)
    logs = q.order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.audit_id.desc()).limit(200).all()
    actions = [
        r[0]
        for r in db.session.query(AdminAuditLog.action).distinct().order_by(AdminAuditLog.action.asc()).all()
    ]
    return render_template(
        "admin/audit_logs.html",
        logs=logs,
        actions=actions,
        action_filter=action_filter,
    )
