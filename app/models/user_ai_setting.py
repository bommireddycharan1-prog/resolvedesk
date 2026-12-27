"""Per-student AI assistant settings model (U & ME).

Each student owns at most one row storing their encrypted API key, chosen AI
provider (openai, gemini, nvidia, cloudflare, groq), optional Cloudflare
account ID, and selected model. Chat history is NEVER persisted anywhere.
"""

from datetime import datetime, timezone
from app.extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UserAiSetting(db.Model):
    __tablename__ = "user_ai_settings"

    setting_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    provider = db.Column(db.String(20), nullable=False, default="gemini")
    api_key_enc = db.Column(db.Text, nullable=True)
    account_id = db.Column(db.String(100), nullable=True)
    model = db.Column(db.String(160), nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    user = db.relationship("User", backref=db.backref("ai_setting", uselist=False, cascade="all, delete-orphan"))
