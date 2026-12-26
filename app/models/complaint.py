"""Complaint model — represents the required core entity `complaint`."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


PRIORITIES = ("Low", "Medium", "High", "Urgent")
STATUSES = ("Pending", "Assigned", "In Progress", "Resolved", "Closed", "Reopened")

ALLOWED_TRANSITIONS = {
    "Pending": ("Assigned", "In Progress", "Closed"),
    "Assigned": ("In Progress", "Resolved", "Pending", "Closed"),
    "In Progress": ("Resolved", "Assigned", "Closed"),
    "Resolved": ("Closed", "Reopened"),
    "Closed": ("Reopened",),
    "Reopened": ("Assigned", "In Progress", "Resolved", "Closed"),
}


class Complaint(db.Model):
    __tablename__ = "complaints"
    __table_args__ = (
        db.Index("idx_complaints_status_priority", "status", "priority"),
        db.Index("idx_complaints_created_at", "created_at"),
    )

    complaint_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    reference_number = db.Column(db.String(24), nullable=False, unique=True, index=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("categories.category_id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.department_id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
        index=True,
    )
    assigned_admin_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
        index=True,
    )
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False)
    location = db.Column(db.String(160), nullable=True)
    attachment_key = db.Column(db.String(255), nullable=True)
    attachment_name = db.Column(db.String(160), nullable=True)
    is_anonymous = db.Column(db.Boolean, nullable=False, default=False, index=True)
    priority = db.Column(
        db.Enum(*PRIORITIES, name="complaint_priority_enum"),
        nullable=False,
        default="Medium",
    )
    status = db.Column(
        db.Enum(*STATUSES, name="complaint_status_enum"),
        nullable=False,
        default="Pending",
    )
    resolution_notes = db.Column(db.Text, nullable=True)
    student_rating = db.Column(db.Integer, nullable=True)
    student_feedback = db.Column(db.String(500), nullable=True)
    rated_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)
    resolved_at = db.Column(db.DateTime, nullable=True)
    closed_at = db.Column(db.DateTime, nullable=True)
    student_typing_at = db.Column(db.DateTime, nullable=True)
    faculty_typing_at = db.Column(db.DateTime, nullable=True)

    # Relationships
    user = db.relationship("User", foreign_keys=[user_id], back_populates="complaints")
    assigned_admin = db.relationship(
        "User", foreign_keys=[assigned_admin_id], back_populates="assigned_complaints"
    )
    category = db.relationship("Category", back_populates="complaints")
    department = db.relationship("Department", back_populates="complaints")
    assignments = db.relationship(
        "Assignment",
        back_populates="complaint",
        order_by="Assignment.assigned_at.desc(), Assignment.assignment_id.desc()",
        cascade="all, delete-orphan",
    )
    status_logs = db.relationship(
        "StatusLog",
        back_populates="complaint",
        order_by="StatusLog.changed_at.asc(), StatusLog.log_id.asc()",
        cascade="all, delete-orphan",
    )
    recipients = db.relationship(
        "ComplaintRecipient",
        back_populates="complaint",
        cascade="all, delete-orphan",
    )
    comments = db.relationship(
        "ComplaintComment",
        back_populates="complaint",
        order_by="ComplaintComment.created_at.asc(), ComplaintComment.comment_id.asc()",
        cascade="all, delete-orphan",
    )

    def allowed_next_statuses(self) -> tuple:
        return ALLOWED_TRANSITIONS.get(self.status, ())

    def can_transition_to(self, new_status: str) -> bool:
        return new_status in self.allowed_next_statuses()

    @property
    def is_open(self) -> bool:
        return self.status in ("Pending", "Assigned", "In Progress", "Reopened")

    @property
    def hours_open(self) -> float:
        if not self.created_at:
            return 0.0
        end = self.closed_at or self.resolved_at or _utcnow()
        return round(max((end - self.created_at).total_seconds() / 3600.0, 0.0), 1)

    @property
    def is_overdue(self) -> bool:
        if not self.is_open or not self.created_at:
            return False
        from flask import current_app, has_app_context
        pending_sla = int(current_app.config.get("SLA_PENDING_HOURS", 48)) if has_app_context() else 48
        progress_sla = int(current_app.config.get("SLA_PROGRESS_HOURS", 120)) if has_app_context() else 120
        elapsed = (_utcnow() - self.created_at).total_seconds() / 3600.0
        if self.status == "Pending":
            return elapsed >= pending_sla
        return elapsed >= progress_sla

    @property
    def sla_label(self) -> str | None:
        if not self.is_overdue:
            return None
        days = int(self.hours_open // 24)
        return f"Overdue ({days}d)" if days >= 1 else f"Overdue ({int(self.hours_open)}h)"

    @property
    def resolution_hours(self) -> float | None:
        if self.resolved_at and self.created_at:
            delta = (self.resolved_at - self.created_at).total_seconds() / 3600.0
            return round(max(delta, 0.0), 1)
        return None

    def __repr__(self) -> str:
        return f"<Complaint {self.reference_number} [{self.status}]>"
