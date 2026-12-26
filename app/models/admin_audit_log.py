"""AdminAuditLog model — immutable audit trail of sensitive administrator actions."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AdminAuditLog(db.Model):
    __tablename__ = "admin_audit_logs"

    audit_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    actor_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_name = db.Column(db.String(120), nullable=False)
    action = db.Column(db.String(80), nullable=False, index=True)
    target_type = db.Column(db.String(40), nullable=False)
    target_label = db.Column(db.String(200), nullable=False)
    details = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow, index=True)

    actor = db.relationship("User", foreign_keys=[actor_id])
