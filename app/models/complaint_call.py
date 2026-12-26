from __future__ import annotations

from datetime import datetime, timezone

from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ComplaintCallSession(db.Model):
    __tablename__ = "complaint_call_sessions"

    call_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    complaint_id = db.Column(
        db.Integer,
        db.ForeignKey("complaints.complaint_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    caller_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False,
    )
    call_type = db.Column(db.String(10), nullable=False, default="audio")
    status = db.Column(db.String(20), nullable=False, default="ringing", index=True)
    offer_sdp = db.Column(db.Text, nullable=True)
    answer_sdp = db.Column(db.Text, nullable=True)
    started_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    answered_at = db.Column(db.DateTime, nullable=True)
    ended_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    caller = db.relationship("User", foreign_keys=[caller_id], lazy="joined")
    ice_candidates = db.relationship(
        "ComplaintCallIce",
        back_populates="call_session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ComplaintCallIce(db.Model):
    __tablename__ = "complaint_call_ice"

    ice_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    call_id = db.Column(
        db.Integer,
        db.ForeignKey("complaint_call_sessions.call_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False,
    )
    candidate_json = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    call_session = db.relationship("ComplaintCallSession", back_populates="ice_candidates")
