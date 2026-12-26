"""PendingRegistration model — holds unverified signups out of `users`."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PendingRegistration(db.Model):
    __tablename__ = "pending_registrations"

    pending_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), nullable=False, unique=True, index=True)
    phone = db.Column(db.String(20), nullable=True)
    roll_number = db.Column(db.String(30), nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(
        db.Enum("USER", "FACULTY", name="pending_role_enum"),
        nullable=False,
        default="USER",
    )
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.department_id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    academic_programme_id = db.Column(
        db.Integer,
        db.ForeignKey("academic_programmes.id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    year_of_study = db.Column(db.String(24), nullable=True)
    section = db.Column(db.String(10), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)

    @property
    def is_expired(self) -> bool:
        return _utcnow() > self.expires_at

    def __repr__(self) -> str:
        return f"<PendingRegistration {self.email}>"
