"""Category model — normalized lookup table for complaint classification."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Category(db.Model):
    __tablename__ = "categories"

    category_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    category_name = db.Column(db.String(80), nullable=False, unique=True)
    description = db.Column(db.String(255), nullable=True)
    default_department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.department_id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    # Relationships
    default_department = db.relationship("Department", back_populates="categories")
    complaints = db.relationship("Complaint", back_populates="category", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Category {self.category_id}: {self.category_name}>"
