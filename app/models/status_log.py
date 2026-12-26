"""StatusLog model — required immutable audit trail (`status_log`)."""

from datetime import datetime, timezone
from app.extensions import db
from app.models.complaint import STATUSES


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class StatusLog(db.Model):
    __tablename__ = "status_log"
    __table_args__ = (
        db.Index("idx_status_log_complaint_date", "complaint_id", "changed_at"),
    )

    log_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    complaint_id = db.Column(
        db.Integer,
        db.ForeignKey("complaints.complaint_id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    changed_by = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    previous_status = db.Column(db.String(20), nullable=True)
    new_status = db.Column(
        db.Enum(*STATUSES, name="status_log_new_status_enum"),
        nullable=False,
    )
    note = db.Column(db.String(500), nullable=True)
    changed_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    # Relationships
    complaint = db.relationship("Complaint", back_populates="status_logs")
    actor = db.relationship("User", back_populates="status_changes")

    def __repr__(self) -> str:
        return f"<StatusLog {self.log_id}: {self.previous_status} -> {self.new_status}>"
