"""Assignment model — immutable history of complaint assignments."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Assignment(db.Model):
    __tablename__ = "assignments"
    __table_args__ = (
        db.Index("idx_assignments_complaint_date", "complaint_id", "assigned_at"),
    )

    assignment_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    complaint_id = db.Column(
        db.Integer,
        db.ForeignKey("complaints.complaint_id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    assigned_to = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.department_id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
        index=True,
    )
    assigned_by = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
    )
    assignment_note = db.Column(db.String(500), nullable=True)
    assigned_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    # Relationships
    complaint = db.relationship("Complaint", back_populates="assignments")
    assignee = db.relationship("User", foreign_keys=[assigned_to])
    assigner = db.relationship("User", foreign_keys=[assigned_by])
    department = db.relationship("Department", back_populates="assignments")

    def __repr__(self) -> str:
        return f"<Assignment {self.assignment_id} for complaint {self.complaint_id}>"
