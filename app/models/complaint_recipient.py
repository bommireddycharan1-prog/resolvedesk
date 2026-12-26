"""ComplaintRecipient model — multi-faculty routing & first-to-accept claims."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ComplaintRecipient(db.Model):
    __tablename__ = "complaint_recipients"
    __table_args__ = (
        db.UniqueConstraint("complaint_id", "faculty_id", name="uq_complaint_recipient"),
        db.Index("idx_cr_faculty_status", "faculty_id", "response_status"),
    )

    recipient_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    complaint_id = db.Column(
        db.Integer,
        db.ForeignKey("complaints.complaint_id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    faculty_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    response_status = db.Column(
        db.Enum("Pending", "Accepted", "Dismissed", name="recipient_response_enum"),
        nullable=False,
        default="Pending",
    )
    responded_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    # Relationships
    complaint = db.relationship("Complaint", back_populates="recipients")
    faculty = db.relationship("User", foreign_keys=[faculty_id])

    def __repr__(self) -> str:
        return f"<ComplaintRecipient c={self.complaint_id} f={self.faculty_id} [{self.response_status}]>"
