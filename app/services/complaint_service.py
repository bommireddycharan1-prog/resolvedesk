"""Business logic and SQL analytics service for complaints."""

from datetime import datetime, timezone
from sqlalchemy import case, func, or_, text, update
from app.extensions import db
from app.models import (
    ACADEMIC_LEVELS,
    AcademicProgramme,
    Assignment,
    Category,
    Complaint,
    ComplaintRecipient,
    Department,
    PRIORITIES,
    STATUSES,
    StatusLog,
    User,
)
from app.services.notification_service import (
    notify_complaint_assigned,
    notify_complaint_created,
    notify_status_changed,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def generate_reference_number() -> str:
    """Generate a unique human-readable reference like CMP-2026-0001."""
    year = _utcnow().year
    prefix = f"CMP-{year}-"
    last = (
        db.session.query(Complaint.reference_number)
        .filter(Complaint.reference_number.like(f"{prefix}%"))
        .order_by(Complaint.complaint_id.desc())
        .first()
    )
    seq = 1
    if last and last[0]:
        tail = last[0].replace(prefix, "")
        if tail.isdigit():
            seq = int(tail) + 1
    candidate = f"{prefix}{seq:04d}"
    while Complaint.query.filter_by(reference_number=candidate).first() is not None:
        seq += 1
        candidate = f"{prefix}{seq:04d}"
    return candidate


def create_complaint(
    *,
    user: User,
    title: str,
    description: str,
    category_id: int,
    priority: str,
    department_id: int,
    faculty_ids: list[int],
    location: str | None = None,
    is_anonymous: bool = False,
    attachment_key: str | None = None,
    attachment_name: str | None = None,
) -> Complaint:
    """Create a complaint routed ONLY to explicitly selected registered faculty
    within the mandatory target department.

    Starts with status `Pending` and `assigned_admin_id = None` until a
    selected faculty member accepts it.
    """
    if priority not in PRIORITIES:
        raise ValueError("Invalid priority selected.")
    category = db.session.get(Category, category_id)
    if category is None or not category.is_active:
        raise ValueError("Invalid category selected.")

    department = db.session.get(Department, department_id)
    if department is None or not department.is_active:
        raise ValueError("Please select a valid active department.")

    unique_ids = list(dict.fromkeys(int(fid) for fid in faculty_ids if int(fid) > 0))
    if not unique_ids:
        raise ValueError("Please select at least one registered faculty member from the chosen department.")

    recipients = (
        User.query.filter(
            User.user_id.in_(unique_ids),
            User.role == "FACULTY",
            User.department_id == department.department_id,
            User.is_active.is_(True),
            User.is_faculty_approved.is_(True),
        )
        .order_by(User.full_name.asc())
        .all()
    )
    if len(recipients) != len(unique_ids):
        raise ValueError(
            "One or more selected faculty members are not registered active faculty in the selected department."
        )

    now = _utcnow()
    complaint = Complaint(
        reference_number=generate_reference_number(),
        user_id=user.user_id,
        category_id=category.category_id,
        department_id=department.department_id,
        assigned_admin_id=None,  # Remains unclaimed until a faculty accepts!
        title=title.strip(),
        description=description.strip(),
        location=location.strip() if location else None,
        attachment_key=attachment_key,
        attachment_name=attachment_name,
        is_anonymous=bool(is_anonymous),
        priority=priority,
        status="Pending",
        created_at=now,
        updated_at=now,
    )
    db.session.add(complaint)
    db.session.flush()

    for fac in recipients:
        db.session.add(
            ComplaintRecipient(
                complaint_id=complaint.complaint_id,
                faculty_id=fac.user_id,
                response_status="Pending",
                created_at=now,
            )
        )

    names = ", ".join(f.full_name for f in recipients)
    prefix = "Anonymous complaint" if is_anonymous else "Complaint"
    initial_note = f"{prefix} submitted and sent to: {names} ({department.department_name})."
    log = StatusLog(
        complaint_id=complaint.complaint_id,
        changed_by=user.user_id,
        previous_status=None,
        new_status="Pending",
        note=initial_note[:500],
        changed_at=now,
    )
    db.session.add(log)
    db.session.commit()

    notify_complaint_created(complaint, recipient_users=recipients)
    return complaint


def accept_complaint(*, complaint_id: int, faculty: User) -> Complaint:
    """Atomically claim a Pending complaint for the FIRST selected faculty who accepts.

    - Strictly verifies `faculty` was targeted in `complaint_recipients`.
    - Uses a conditional SQL UPDATE (`assigned_admin_id IS NULL AND status = 'Pending'`)
      so concurrent clicks cannot double-claim.
    - Marks the accepting faculty row `Accepted` and ALL other recipients `Dismissed`
      so it disappears immediately from every other faculty queue.
    """
    recipient = ComplaintRecipient.query.filter_by(
        complaint_id=complaint_id, faculty_id=faculty.user_id
    ).first()
    if recipient is None:
        raise PermissionError("You are not a recipient of this complaint.")
    if recipient.response_status == "Dismissed":
        raise ValueError("This complaint has already been accepted by another faculty member.")
    if recipient.response_status == "Accepted":
        raise ValueError("You have already accepted this complaint.")

    now = _utcnow()
    result = db.session.execute(
        update(Complaint)
        .where(
            Complaint.complaint_id == complaint_id,
            Complaint.assigned_admin_id.is_(None),
            Complaint.status == "Pending",
        )
        .values(
            assigned_admin_id=faculty.user_id,
            status="In Progress",
            updated_at=now,
        )
    )
    if result.rowcount != 1:
        db.session.rollback()
        raise ValueError("This complaint has already been accepted by another faculty member.")

    # Mark this faculty Accepted and dismiss ALL other targeted faculty rows
    recipient.response_status = "Accepted"
    recipient.responded_at = now
    db.session.execute(
        update(ComplaintRecipient)
        .where(
            ComplaintRecipient.complaint_id == complaint_id,
            ComplaintRecipient.faculty_id != faculty.user_id,
        )
        .values(response_status="Dismissed", responded_at=now)
    )

    complaint = db.session.get(Complaint, complaint_id)
    db.session.add(
        Assignment(
            complaint_id=complaint.complaint_id,
            assigned_to=faculty.user_id,
            department_id=complaint.department_id,
            assigned_by=faculty.user_id,
            assignment_note=f"Accepted by {faculty.full_name}.",
            assigned_at=now,
        )
    )
    db.session.add(
        StatusLog(
            complaint_id=complaint.complaint_id,
            changed_by=faculty.user_id,
            previous_status="Pending",
            new_status="In Progress",
            note=f"Accepted by {faculty.full_name} — status changed to In Progress."[:500],
            changed_at=now,
        )
    )
    db.session.commit()
    notify_status_changed(complaint, faculty, "Pending", "In Progress")
    return complaint


def get_faculty_dashboard_data(faculty_id: int) -> dict:
    """Return pending targeted requests and accepted complaints strictly for `faculty_id`."""
    pending_requests = (
        Complaint.query.join(
            ComplaintRecipient, Complaint.complaint_id == ComplaintRecipient.complaint_id
        )
        .options(
            db.joinedload(Complaint.user),
            db.joinedload(Complaint.category),
            db.joinedload(Complaint.department),
        )
        .filter(
            ComplaintRecipient.faculty_id == faculty_id,
            ComplaintRecipient.response_status == "Pending",
            Complaint.assigned_admin_id.is_(None),
            Complaint.status == "Pending",
        )
        .order_by(Complaint.created_at.desc())
        .all()
    )

    accepted_complaints = (
        Complaint.query.options(
            db.joinedload(Complaint.user),
            db.joinedload(Complaint.category),
            db.joinedload(Complaint.department),
        )
        .filter(Complaint.assigned_admin_id == faculty_id)
        .order_by(Complaint.updated_at.desc())
        .all()
    )

    in_progress = sum(1 for c in accepted_complaints if c.status in ("Assigned", "In Progress", "Reopened"))
    resolved = sum(1 for c in accepted_complaints if c.status in ("Resolved", "Closed"))

    return {
        "pending_requests": pending_requests,
        "accepted_complaints": accepted_complaints,
        "stats": {
            "pending_requests": len(pending_requests),
            "in_progress": in_progress,
            "resolved": resolved,
            "total_accepted": len(accepted_complaints),
        },
    }


def assign_complaint(
    *,
    complaint: Complaint,
    actor: User,
    assigned_admin_id: int | None,
    department_id: int | None,
    note: str | None = None,
) -> Complaint:
    """Assign or reassign a complaint to an administrator and/or department."""
    if not assigned_admin_id and not department_id:
        raise ValueError("Please select an administrator or a department to assign.")

    assignee = None
    if assigned_admin_id:
        assignee = db.session.get(User, assigned_admin_id)
        if assignee is None or not assignee.is_admin or not assignee.is_active:
            raise ValueError("Selected administrator is invalid or inactive.")

    department = None
    if department_id:
        department = db.session.get(Department, department_id)
        if department is None or not department.is_active:
            raise ValueError("Selected department is invalid or inactive.")

    now = _utcnow()
    complaint.assigned_admin_id = assignee.user_id if assignee else None
    if department:
        complaint.department_id = department.department_id
    complaint.updated_at = now

    assignment = Assignment(
        complaint_id=complaint.complaint_id,
        assigned_to=assignee.user_id if assignee else None,
        department_id=department.department_id if department else None,
        assigned_by=actor.user_id,
        assignment_note=(note.strip() if note else None),
        assigned_at=now,
    )
    db.session.add(assignment)

    # Transition Pending / Reopened complaints cleanly to Assigned
    old_status = complaint.status
    if old_status in ("Pending", "Reopened"):
        complaint.status = "Assigned"
        parts = []
        if assignee:
            parts.append(assignee.full_name)
        if department:
            parts.append(department.department_name)
        summary = f"Assigned to {' / '.join(parts)}."
        if note and note.strip():
            summary = f"{summary} {note.strip()}"
        db.session.add(
            StatusLog(
                complaint_id=complaint.complaint_id,
                changed_by=actor.user_id,
                previous_status=old_status,
                new_status="Assigned",
                note=summary[:500],
                changed_at=now,
            )
        )
        notify_status_changed(complaint, actor, old_status, "Assigned")

    db.session.commit()
    notify_complaint_assigned(complaint, actor, assignee, department)
    return complaint


def update_complaint_status(
    *,
    complaint: Complaint,
    actor: User,
    new_status: str,
    note: str | None = None,
    resolution_notes: str | None = None,
) -> Complaint:
    """Validate and apply a status transition while preserving status_log history."""
    if new_status not in STATUSES:
        raise ValueError("Unknown complaint status.")
    old_status = complaint.status
    if new_status == old_status:
        raise ValueError(f"Complaint is already in '{old_status}' status.")
    if not complaint.can_transition_to(new_status):
        raise ValueError(
            f"Cannot transition complaint from '{old_status}' to '{new_status}'."
        )

    cleaned_resolution = resolution_notes.strip() if resolution_notes else None
    if new_status == "Resolved" and not (cleaned_resolution or complaint.resolution_notes):
        raise ValueError("Please provide resolution notes before marking as Resolved.")

    now = _utcnow()
    complaint.status = new_status
    complaint.updated_at = now

    if cleaned_resolution:
        complaint.resolution_notes = cleaned_resolution

    if new_status == "Resolved":
        complaint.resolved_at = now
    elif new_status == "Closed":
        if complaint.resolved_at is None:
            complaint.resolved_at = now
        complaint.closed_at = now
    elif new_status == "Reopened":
        complaint.closed_at = None

    log_note = note.strip() if note else None
    if not log_note:
        if new_status == "Resolved" and cleaned_resolution:
            log_note = f"Resolved: {cleaned_resolution}"[:500]
        else:
            log_note = f"Status changed from {old_status} to {new_status}."

    db.session.add(
        StatusLog(
            complaint_id=complaint.complaint_id,
            changed_by=actor.user_id,
            previous_status=old_status,
            new_status=new_status,
            note=log_note[:500],
            changed_at=now,
        )
    )
    db.session.commit()

    # Permanently delete Student-Faculty chat history & chat images once completed
    if new_status in ("Resolved", "Closed"):
        purge_complaint_chat(complaint.complaint_id)

    notify_status_changed(complaint, actor, old_status, new_status)
    return complaint


def purge_complaint_chat(complaint_id: int) -> int:
    """Permanently delete all chat messages, chat images, and call sessions for a completed complaint."""
    from app.models import ComplaintComment, ComplaintCallSession, ComplaintCallIce
    from app.services.storage_service import delete_complaint_attachment

    rows = ComplaintComment.query.filter_by(complaint_id=complaint_id).all()
    image_keys = [r.image_key for r in rows if r.image_key]
    deleted = ComplaintComment.query.filter_by(complaint_id=complaint_id).delete(
        synchronize_session=False
    )

    call_ids = [
        c.call_id
        for c in ComplaintCallSession.query.filter_by(complaint_id=complaint_id).all()
    ]
    if call_ids:
        ComplaintCallIce.query.filter(ComplaintCallIce.call_id.in_(call_ids)).delete(
            synchronize_session=False
        )
        ComplaintCallSession.query.filter(
            ComplaintCallSession.call_id.in_(call_ids)
        ).delete(synchronize_session=False)

    if deleted or call_ids:
        db.session.commit()
    for key in image_keys:
        delete_complaint_attachment(key)
    return int(deleted)


def delete_complaint(complaint: Complaint) -> str:
    """Permanently delete a complaint, its cascaded audit records, chat images, and attachment."""
    from app.services.storage_service import delete_complaint_attachment
    ref = complaint.reference_number
    obj_key = complaint.attachment_key
    purge_complaint_chat(complaint.complaint_id)
    db.session.delete(complaint)
    db.session.commit()
    delete_complaint_attachment(obj_key)
    return ref


def _avg_resolution_hours_query(extra_filter=None):
    """Compute AVG resolution time in hours using dialect-appropriate SQL."""
    dialect = db.engine.dialect.name
    if dialect == "mysql":
        sql_str = """
            SELECT ROUND(AVG(TIMESTAMPDIFF(MINUTE, created_at, resolved_at) / 60.0), 1)
            FROM complaints
            WHERE resolved_at IS NOT NULL
        """
        params = {}
        if extra_filter == "user" and False:  # handled by caller
            pass
        val = db.session.execute(text(sql_str), params).scalar()
        return float(val) if val is not None else 0.0

    # Portable Python calculation for SQLite test runs
    rows = db.session.query(Complaint.created_at, Complaint.resolved_at).filter(
        Complaint.resolved_at.isnot(None)
    ).all()
    if not rows:
        return 0.0
    hours = [(r.resolved_at - r.created_at).total_seconds() / 3600.0 for r in rows]
    return round(sum(max(h, 0.0) for h in hours) / len(hours), 1)


def get_user_stats(user_id: int) -> dict:
    """Aggregate real complaint counts for a single user dashboard."""
    row = (
        db.session.query(
            func.count(Complaint.complaint_id).label("total"),
            func.sum(case((Complaint.status == "Pending", 1), else_=0)).label("pending"),
            func.sum(
                case((Complaint.status.in_(("Assigned", "In Progress", "Reopened")), 1), else_=0)
            ).label("in_progress"),
            func.sum(
                case((Complaint.status.in_(("Resolved", "Closed")), 1), else_=0)
            ).label("resolved"),
        )
        .filter(Complaint.user_id == user_id)
        .one()
    )
    return {
        "total": int(row.total or 0),
        "pending": int(row.pending or 0),
        "in_progress": int(row.in_progress or 0),
        "resolved": int(row.resolved or 0),
    }


def get_admin_dashboard_stats() -> dict:
    """Aggregate real KPIs, status distribution, category counts, and monthly trends."""
    kpi_row = db.session.query(
        func.count(Complaint.complaint_id).label("total"),
        func.sum(case((Complaint.status == "Pending", 1), else_=0)).label("pending"),
        func.sum(case((Complaint.status == "Assigned", 1), else_=0)).label("assigned"),
        func.sum(case((Complaint.status == "In Progress", 1), else_=0)).label("in_progress"),
        func.sum(case((Complaint.status == "Resolved", 1), else_=0)).label("resolved"),
        func.sum(case((Complaint.status == "Closed", 1), else_=0)).label("closed"),
        func.sum(case((Complaint.status == "Reopened", 1), else_=0)).label("reopened"),
        func.sum(
            case(
                (
                    Complaint.priority.in_(("High", "Urgent"))
                    & Complaint.status.in_(("Pending", "Assigned", "In Progress", "Reopened")),
                    1,
                ),
                else_=0,
            )
        ).label("high_priority_open"),
    ).one()

    # Status distribution via GROUP BY
    status_rows = (
        db.session.query(Complaint.status, func.count(Complaint.complaint_id))
        .group_by(Complaint.status)
        .all()
    )
    status_map = {s: 0 for s in STATUSES}
    for st, cnt in status_rows:
        status_map[st] = int(cnt)

    # Category distribution via LEFT JOIN + GROUP BY
    category_rows = (
        db.session.query(
            Category.category_name,
            func.count(Complaint.complaint_id).label("total"),
        )
        .outerjoin(Complaint, Category.category_id == Complaint.category_id)
        .group_by(Category.category_id, Category.category_name)
        .order_by(func.count(Complaint.complaint_id).desc(), Category.category_name.asc())
        .all()
    )

    # Monthly trend (dialect-safe)
    dialect = db.engine.dialect.name
    if dialect == "mysql":
        month_expr = func.date_format(Complaint.created_at, "%Y-%m")
    else:
        month_expr = func.strftime("%Y-%m", Complaint.created_at)

    trend_rows = (
        db.session.query(
            month_expr.label("month_key"),
            func.count(Complaint.complaint_id).label("submitted"),
            func.sum(
                case((Complaint.status.in_(("Resolved", "Closed")), 1), else_=0)
            ).label("completed"),
        )
        .group_by(month_expr)
        .order_by(month_expr.asc())
        .all()
    )

    recent_complaints = (
        Complaint.query.options(
            db.joinedload(Complaint.user),
            db.joinedload(Complaint.category),
            db.joinedload(Complaint.department),
        )
        .order_by(Complaint.created_at.desc())
        .limit(8)
        .all()
    )

    open_for_sla = Complaint.query.filter(
        Complaint.status.in_(("Pending", "Assigned", "In Progress", "Reopened"))
    ).all()
    overdue_count = sum(1 for c in open_for_sla if c.is_overdue)

    rating_row = db.session.query(
        func.avg(Complaint.student_rating),
        func.count(Complaint.student_rating),
    ).filter(Complaint.student_rating.isnot(None)).one()

    return {
        "kpis": {
            "total": int(kpi_row.total or 0),
            "pending": int(kpi_row.pending or 0),
            "assigned": int(kpi_row.assigned or 0),
            "in_progress": int(kpi_row.in_progress or 0),
            "resolved": int(kpi_row.resolved or 0),
            "closed": int(kpi_row.closed or 0),
            "reopened": int(kpi_row.reopened or 0),
            "high_priority_open": int(kpi_row.high_priority_open or 0),
            "overdue": int(overdue_count),
            "avg_rating": round(float(rating_row[0]), 1) if rating_row[0] is not None else None,
            "rated_count": int(rating_row[1] or 0),
            "avg_resolution_hours": _avg_resolution_hours_query(),
        },
        "status_chart": {
            "labels": list(status_map.keys()),
            "values": list(status_map.values()),
        },
        "category_chart": {
            "labels": [r[0] for r in category_rows],
            "values": [int(r[1]) for r in category_rows],
        },
        "trend_chart": {
            "labels": [r[0] for r in trend_rows if r[0]],
            "submitted": [int(r[1]) for r in trend_rows if r[0]],
            "completed": [int(r[2] or 0) for r in trend_rows if r[0]],
        },
        "recent_complaints": recent_complaints,
    }


def get_report_analytics() -> dict:
    """Detailed SQL reports demonstrating JOIN, GROUP BY, HAVING, SUM, AVG, Subquery."""
    base = get_admin_dashboard_stats()

    # Priority breakdown
    priority_rows = (
        db.session.query(
            Complaint.priority,
            func.count(Complaint.complaint_id).label("total"),
            func.sum(
                case((Complaint.status.in_(("Resolved", "Closed")), 1), else_=0)
            ).label("completed"),
        )
        .group_by(Complaint.priority)
        .all()
    )
    priority_lookup = {r.priority: (int(r.total), int(r.completed or 0)) for r in priority_rows}
    by_priority = [
        {
            "priority": p,
            "total": priority_lookup.get(p, (0, 0))[0],
            "completed": priority_lookup.get(p, (0, 0))[1],
            "open": priority_lookup.get(p, (0, 0))[0] - priority_lookup.get(p, (0, 0))[1],
        }
        for p in PRIORITIES
    ]

    # Category detailed breakdown (LEFT JOIN + GROUP BY)
    category_rows = (
        db.session.query(
            Category.category_name,
            func.count(Complaint.complaint_id).label("total"),
            func.sum(
                case((Complaint.status.in_(("Pending", "Assigned", "In Progress", "Reopened")), 1), else_=0)
            ).label("active"),
            func.sum(
                case((Complaint.status.in_(("Resolved", "Closed")), 1), else_=0)
            ).label("completed"),
        )
        .outerjoin(Complaint, Category.category_id == Complaint.category_id)
        .group_by(Category.category_id, Category.category_name)
        .order_by(func.count(Complaint.complaint_id).desc(), Category.category_name.asc())
        .all()
    )
    by_category = [
        {
            "category_name": r.category_name,
            "total": int(r.total or 0),
            "active": int(r.active or 0),
            "completed": int(r.completed or 0),
        }
        for r in category_rows
    ]

    # Department breakdown with average resolution hours
    dept_rows = (
        db.session.query(
            Department.department_name,
            func.count(Complaint.complaint_id).label("total"),
            func.sum(
                case((Complaint.status.in_(("Resolved", "Closed")), 1), else_=0)
            ).label("completed"),
        )
        .outerjoin(Complaint, Department.department_id == Complaint.department_id)
        .group_by(Department.department_id, Department.department_name)
        .order_by(func.count(Complaint.complaint_id).desc(), Department.department_name.asc())
        .all()
    )

    # Calculate per-department avg resolution hours cleanly across dialects
    dept_resolved = (
        db.session.query(Department.department_name, Complaint.created_at, Complaint.resolved_at)
        .join(Complaint, Department.department_id == Complaint.department_id)
        .filter(Complaint.resolved_at.isnot(None))
        .all()
    )
    dept_hours: dict[str, list[float]] = {}
    for dname, created, resolved in dept_resolved:
        dept_hours.setdefault(dname, []).append(
            max((resolved - created).total_seconds() / 3600.0, 0.0)
        )

    by_department = [
        {
            "department_name": r.department_name,
            "total": int(r.total or 0),
            "completed": int(r.completed or 0),
            "avg_hours": (
                round(sum(dept_hours[r.department_name]) / len(dept_hours[r.department_name]), 1)
                if r.department_name in dept_hours
                else None
            ),
        }
        for r in dept_rows
    ]

    # HAVING query: high-volume departments (>= 2 complaints)
    busy_depts = (
        db.session.query(
            Department.department_name,
            func.count(Complaint.complaint_id).label("complaint_count"),
        )
        .join(Complaint, Department.department_id == Complaint.department_id)
        .group_by(Department.department_id, Department.department_name)
        .having(func.count(Complaint.complaint_id) >= 2)
        .order_by(func.count(Complaint.complaint_id).desc())
        .all()
    )

    # Subquery: count of unique users who have submitted at least one complaint
    active_submitters_subq = db.session.query(Complaint.user_id).distinct().subquery()
    submitters_count = (
        db.session.query(func.count(User.user_id))
        .filter(User.user_id.in_(db.session.query(active_submitters_subq.c.user_id)))
        .scalar()
        or 0
    )
    total_users = db.session.query(func.count(User.user_id)).filter(User.role == "USER").scalar() or 0

    # Branch / Programme breakdown (LEFT JOIN academic_programmes -> users -> complaints)
    # Exclude anonymous complaints so branch totals cannot reveal an anonymous sender.
    prog_rows = (
        db.session.query(
            AcademicProgramme.programme_code,
            AcademicProgramme.programme_name,
            AcademicProgramme.academic_level,
            Department.department_code,
            func.count(Complaint.complaint_id).label("total"),
            func.sum(
                case((Complaint.status.in_(("Resolved", "Closed")), 1), else_=0)
            ).label("completed"),
        )
        .join(Department, AcademicProgramme.department_id == Department.department_id)
        .outerjoin(User, User.academic_programme_id == AcademicProgramme.id)
        .outerjoin(
            Complaint,
            (Complaint.user_id == User.user_id) & (Complaint.is_anonymous.is_(False)),
        )
        .group_by(
            AcademicProgramme.id,
            AcademicProgramme.programme_code,
            AcademicProgramme.programme_name,
            AcademicProgramme.academic_level,
            Department.department_code,
        )
        .order_by(func.count(Complaint.complaint_id).desc(), AcademicProgramme.academic_level.asc(), AcademicProgramme.programme_name.asc())
        .all()
    )
    by_programme = [
        {
            "programme_code": r.programme_code,
            "programme_name": r.programme_name,
            "academic_level": r.academic_level,
            "department_code": r.department_code,
            "total": int(r.total or 0),
            "completed": int(r.completed or 0),
        }
        for r in prog_rows
    ]

    return {
        **base,
        "by_priority": by_priority,
        "by_category": by_category,
        "by_department": by_department,
        "by_programme": by_programme,
        "busy_departments": [
            {"department_name": r.department_name, "complaint_count": int(r.complaint_count)}
            for r in busy_depts
        ],
        "submitters_count": int(submitters_count),
        "total_users": int(total_users),
    }


def apply_complaint_filters(
    query,
    *,
    search: str = "",
    status: str = "",
    category_id: str = "",
    priority: str = "",
    department_id: str = "",
    academic_level: str = "",
    programme_id: str = "",
    year_of_study: str = "",
    sort: str = "newest",
    include_user_search: bool = False,
):
    """Shared filter & sort logic for user and admin complaint listings."""
    needs_user_join = bool(
        (search and include_user_search)
        or (academic_level and academic_level in ACADEMIC_LEVELS)
        or (programme_id and str(programme_id).isdigit())
        or year_of_study
    )
    if needs_user_join:
        query = query.join(User, Complaint.user_id == User.user_id)

    if search:
        term = f"%{search.strip()}%"
        conditions = [
            Complaint.reference_number.ilike(term),
            Complaint.title.ilike(term),
            Complaint.location.ilike(term),
            Complaint.description.ilike(term),
        ]
        if include_user_search:
            # Never match anonymous complaints by submitter name/email/roll number
            conditions.extend([
                Complaint.is_anonymous.is_(False) & User.full_name.ilike(term),
                Complaint.is_anonymous.is_(False) & User.email.ilike(term),
                Complaint.is_anonymous.is_(False) & User.roll_number.ilike(term),
            ])
        query = query.filter(or_(*conditions))

    if status and status in STATUSES:
        query = query.filter(Complaint.status == status)
    if category_id and str(category_id).isdigit():
        query = query.filter(Complaint.category_id == int(category_id))
    if priority and priority in PRIORITIES:
        query = query.filter(Complaint.priority == priority)
    if department_id and str(department_id).isdigit():
        query = query.filter(Complaint.department_id == int(department_id))
    if programme_id and str(programme_id).isdigit():
        query = query.filter(
            Complaint.is_anonymous.is_(False),
            User.academic_programme_id == int(programme_id),
        )
    if year_of_study:
        query = query.filter(
            Complaint.is_anonymous.is_(False),
            User.year_of_study == year_of_study.strip(),
        )
    if academic_level and academic_level in ACADEMIC_LEVELS:
        query = query.join(AcademicProgramme, User.academic_programme_id == AcademicProgramme.id).filter(
            Complaint.is_anonymous.is_(False),
            AcademicProgramme.academic_level == academic_level,
        )

    if sort == "oldest":
        query = query.order_by(Complaint.created_at.asc())
    elif sort == "updated":
        query = query.order_by(Complaint.updated_at.desc())
    elif sort == "priority":
        priority_rank = case(
            (Complaint.priority == "Urgent", 1),
            (Complaint.priority == "High", 2),
            (Complaint.priority == "Medium", 3),
            else_=4,
        )
        query = query.order_by(priority_rank.asc(), Complaint.created_at.desc())
    else:
        query = query.order_by(Complaint.created_at.desc())

    return query


_LAST_MAINTENANCE_RUN_TS: float = 0.0


def auto_close_stale_resolved_complaints(days: int = 7) -> int:
    """Auto-close uncontested Resolved complaints older than `days` days."""
    from datetime import timedelta
    import time as _time

    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    stale = Complaint.query.filter(
        Complaint.status == "Resolved",
        Complaint.resolved_at.isnot(None),
        Complaint.resolved_at < cutoff,
    ).all()
    if not stale:
        return 0

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    closed_count = 0
    for comp in stale:
        comp.status = "Closed"
        comp.closed_at = now
        actor_id = comp.assigned_admin_id or comp.user_id
        db.session.add(
            StatusLog(
                complaint_id=comp.complaint_id,
                changed_by=actor_id,
                previous_status="Resolved",
                new_status="Closed",
                note=f"Automatically closed after {days} days without objection.",
                changed_at=now,
            )
        )
        db.session.commit()
        purge_complaint_chat(comp.complaint_id)
        try:
            from app.services.notification_service import _safe_create_notification
            _safe_create_notification(
                user_id=comp.user_id,
                complaint_id=comp.complaint_id,
                title=f"{comp.reference_number} auto-closed",
                message=f"Your resolved complaint '{comp.title}' was automatically closed after {days} days.",
            )
        except Exception:
            pass
        closed_count += 1
    return closed_count


def run_periodic_maintenance(interval_seconds: int = 21600) -> dict:
    """Run auto-close & overdue SLA check at most once per `interval_seconds` (default 6h)."""
    import time as _time
    from app.services.notification_service import notify_sla_overdue

    global _LAST_MAINTENANCE_RUN_TS
    now_ts = _time.time()
    if now_ts - _LAST_MAINTENANCE_RUN_TS < interval_seconds:
        return {"skipped": True, "auto_closed": 0, "sla_alerts": 0}

    _LAST_MAINTENANCE_RUN_TS = now_ts
    auto_closed = auto_close_stale_resolved_complaints(days=7)
    open_items = Complaint.query.filter(
        Complaint.status.in_(("Pending", "Assigned", "In Progress", "Reopened"))
    ).all()
    overdue = [c for c in open_items if c.is_overdue]
    sla_alerts = notify_sla_overdue(overdue) if overdue else 0
    return {"skipped": False, "auto_closed": auto_closed, "sla_alerts": sla_alerts}
