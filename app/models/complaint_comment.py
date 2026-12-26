"""ComplaintComment model — two-way threaded replies on a complaint."""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ComplaintComment(db.Model):
    __tablename__ = "complaint_comments"
    __table_args__ = (
        db.Index("idx_comments_complaint_created", "complaint_id", "created_at"),
    )

    comment_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    complaint_id = db.Column(
        db.Integer,
        db.ForeignKey("complaints.complaint_id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    author_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
        index=True,
    )
    body = db.Column(db.Text, nullable=False, default="")
    image_key = db.Column(db.String(255), nullable=True)
    reply_to_id = db.Column(
        db.Integer,
        db.ForeignKey("complaint_comments.comment_id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    reactions_json = db.Column(db.Text, nullable=True)
    is_pinned = db.Column(db.Boolean, nullable=False, default=False)
    seen_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    complaint = db.relationship("Complaint", back_populates="comments")
    author = db.relationship("User", foreign_keys=[author_id])
    reply_to = db.relationship(
        "ComplaintComment",
        remote_side=[comment_id],
        foreign_keys=[reply_to_id],
    )

    def __repr__(self) -> str:
        return f"<ComplaintComment {self.comment_id} on complaint {self.complaint_id}>"
