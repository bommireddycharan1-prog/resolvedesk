"""EmailOtpToken model — hashed, single-use, expiring OTP verification tokens."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class EmailOtpToken(db.Model):
    __tablename__ = "email_otp_tokens"
    __table_args__ = (
        db.Index("idx_otp_email_purpose", "email", "purpose", "is_used", "is_invalidated"),
        db.Index("idx_otp_ip_created", "request_ip", "created_at"),
    )

    otp_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    email = db.Column(db.String(150), nullable=False, index=True)
    purpose = db.Column(
        db.Enum("REGISTER", "RESET", name="otp_purpose_enum"),
        nullable=False,
    )
    otp_hash = db.Column(db.String(128), nullable=False)
    salt = db.Column(db.String(64), nullable=False)
    reset_token_hash = db.Column(db.String(128), nullable=True)
    reset_token_expires_at = db.Column(db.DateTime, nullable=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    max_attempts = db.Column(db.Integer, nullable=False, default=5)
    is_used = db.Column(db.Boolean, nullable=False, default=False)
    is_invalidated = db.Column(db.Boolean, nullable=False, default=False)
    request_ip = db.Column(db.String(45), nullable=True)
    last_sent_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    @property
    def is_expired(self) -> bool:
        return _utcnow() > self.expires_at

    @property
    def is_active_otp(self) -> bool:
        return (
            not self.is_used
            and not self.is_invalidated
            and self.attempts < self.max_attempts
            and not self.is_expired
        )

    def __repr__(self) -> str:
        return f"<EmailOtpToken {self.otp_id} purpose={self.purpose} used={self.is_used}>"
