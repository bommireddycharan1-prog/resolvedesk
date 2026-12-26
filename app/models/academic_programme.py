"""AcademicProgramme model — complete SASI Institute programme directory (24 entries)."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


ACADEMIC_LEVELS = ("B.Tech", "MBA", "M.Tech", "Ph.D.", "Diploma")

YEARS_BY_LEVEL = {
    "B.Tech": ("1st Year", "2nd Year", "3rd Year", "4th Year"),
    "Diploma": ("1st Year", "2nd Year", "3rd Year"),
    "MBA": ("1st Year", "2nd Year"),
    "M.Tech": ("1st Year", "2nd Year"),
    "Ph.D.": ("Research Scholar",),
}


class AcademicProgramme(db.Model):
    __tablename__ = "academic_programmes"
    __table_args__ = (
        db.Index("idx_prog_level_active", "academic_level", "is_active"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.department_id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    programme_name = db.Column(db.String(160), nullable=False)
    programme_code = db.Column(db.String(20), nullable=False, unique=True)
    academic_level = db.Column(
        db.Enum(*ACADEMIC_LEVELS, name="academic_level_enum"),
        nullable=False,
    )
    duration_years = db.Column(db.Integer, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    # Relationships
    department = db.relationship("Department", back_populates="programmes")
    students = db.relationship("User", back_populates="programme", lazy="dynamic")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "department_id": self.department_id,
            "department_name": self.department.department_name if self.department else "",
            "department_code": self.department.department_code if self.department else "",
            "programme_name": self.programme_name,
            "programme_code": self.programme_code,
            "academic_level": self.academic_level,
            "duration_years": self.duration_years,
            "is_active": self.is_active,
        }

    def __repr__(self) -> str:
        return f"<AcademicProgramme {self.programme_code} ({self.academic_level})>"
