"""Notification model — persistent in-app notification feed per user."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Notification(db.Model):
    __tablename__ = "notifications"
    __table_args__ = (
        db.Index("idx_notifications_user_read", "user_id", "is_read", "created_at"),
    )

    notification_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    complaint_id = db.Column(
        db.Integer,
        db.ForeignKey("complaints.complaint_id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=True,
        index=True,
    )
    title = db.Column(db.String(140), nullable=False)
    message = db.Column(db.String(400), nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    user = db.relationship("User", foreign_keys=[user_id])
    complaint = db.relationship("Complaint", foreign_keys=[complaint_id])

    def __repr__(self) -> str:
        return f"<Notification {self.notification_id} user={self.user_id} read={self.is_read}>"
