"""User model — represents the required core entity `user`."""

from datetime import datetime, timezone
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (
        db.Index("idx_users_role_active", "role", "is_active"),
    )

    user_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), nullable=False, unique=True, index=True)
    phone = db.Column(db.String(20), nullable=True)
    roll_number = db.Column(db.String(30), nullable=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(
        db.Enum("USER", "FACULTY", "ADMIN", name="user_role_enum"),
        nullable=False,
        default="USER",
    )
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.department_id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
        index=True,
    )
    academic_programme_id = db.Column(
        db.Integer,
        db.ForeignKey("academic_programmes.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=True,
        index=True,
    )
    year_of_study = db.Column(db.String(24), nullable=True)
    section = db.Column(db.String(10), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    is_faculty_approved = db.Column(db.Boolean, nullable=False, default=True)
    email_verified = db.Column(db.Boolean, nullable=False, default=False)
    email_verified_at = db.Column(db.DateTime, nullable=True)
    session_version = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    # Relationships
    department = db.relationship("Department", back_populates="staff")
    programme = db.relationship("AcademicProgramme", back_populates="students")
    complaints = db.relationship(
        "Complaint",
        foreign_keys="Complaint.user_id",
        back_populates="user",
        lazy="dynamic",
    )
    assigned_complaints = db.relationship(
        "Complaint",
        foreign_keys="Complaint.assigned_admin_id",
        back_populates="assigned_admin",
        lazy="dynamic",
    )
    status_changes = db.relationship(
        "StatusLog",
        back_populates="actor",
        lazy="dynamic",
    )

    def get_id(self) -> str:
        """Return unique user identifier string for Flask-Login."""
        return str(self.user_id)

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"

    @property
    def is_faculty(self) -> bool:
        return self.role == "FACULTY"

    @property
    def is_student(self) -> bool:
        return self.role == "USER"

    @property
    def role_label(self) -> str:
        if self.role == "ADMIN":
            return "Administrator"
        if self.role == "FACULTY":
            return "Faculty"
        return "Student"

    @property
    def initials(self) -> str:
        parts = [p for p in self.full_name.strip().split() if p]
        if not parts:
            return "U"
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password, method="pbkdf2:sha256:600000")

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def to_safe_dict(self) -> dict:
        """Public representation guaranteed never to include password_hash."""
        return {
            "user_id": self.user_id,
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "role": self.role,
            "is_active": self.is_active,
            "department_name": self.department.department_name if self.department else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return f"<User {self.user_id}: {self.email} ({self.role})>"
