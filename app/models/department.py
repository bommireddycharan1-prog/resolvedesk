"""Department model — operational units handling complaints."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Department(db.Model):
    __tablename__ = "departments"

    department_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    department_name = db.Column(db.String(100), nullable=False, unique=True)
    department_code = db.Column(db.String(16), nullable=True, unique=True)
    description = db.Column(db.String(255), nullable=True)
    contact_email = db.Column(db.String(150), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    # Relationships
    categories = db.relationship("Category", back_populates="default_department", lazy="dynamic")
    programmes = db.relationship("AcademicProgramme", back_populates="department", lazy="dynamic")
    staff = db.relationship("User", back_populates="department", lazy="dynamic")
    complaints = db.relationship("Complaint", back_populates="department", lazy="dynamic")
    assignments = db.relationship("Assignment", back_populates="department", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Department {self.department_id}: {self.department_name}>"
