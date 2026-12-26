"""Cryptographically secure OTP & reset-token lifecycle service.

Security guarantees:
- 6-digit OTP generated via Python `secrets.randbelow` (CSPRNG).
- Stored strictly as HMAC-SHA256(SECRET_KEY, salt:otp) — NEVER plaintext.
- Verified with `hmac.compare_digest` (constant-time).
- 5-minute expiry, 5 max incorrect attempts, 60-second resend cooldown, single-use.
- Issuing a new OTP invalidates all prior active OTPs for (email, purpose).
- Windowed rate limiting per email AND per IP address.
- Never logs or returns raw OTP values.
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from flask import current_app
from app.extensions import db
from app.models import EmailOtpToken, PendingRegistration
from app.services.email_service import (
    EmailConfigurationError,
    EmailDeliveryError,
    is_email_configured,
    send_otp_email,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class OtpRateLimitError(RuntimeError):
    """Raised when cooldown or request window rate limits are exceeded."""

    def __init__(self, message: str, retry_after_seconds: int = 60):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class OtpVerificationError(RuntimeError):
    """Raised when an OTP fails verification (invalid, expired, locked, used)."""


def mask_email(email: str) -> str:
    """Mask an email address for UI display (e.g., bc***10@sasi.ac.in)."""
    if not email or "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "***"
    elif len(local) <= 4:
        masked_local = local[:1] + "***" + local[-1:]
    else:
        masked_local = local[:2] + ("*" * min(len(local) - 4, 5)) + local[-2:]
    return f"{masked_local}@{domain}"


def generate_otp() -> str:
    """Generate a cryptographically secure 6-digit OTP string."""
    return f"{secrets.randbelow(1_000_000):06d}"


def _hash_otp(otp_code: str, salt: str) -> str:
    secret_key = str(current_app.config.get("SECRET_KEY", "")).encode("utf-8")
    payload = f"{salt}:{otp_code}".encode("utf-8")
    return hmac.new(secret_key, payload, hashlib.sha256).hexdigest()


def _hash_reset_token(raw_token: str) -> str:
    secret_key = str(current_app.config.get("SECRET_KEY", "")).encode("utf-8")
    return hmac.new(secret_key, raw_token.encode("utf-8"), hashlib.sha256).hexdigest()


def cleanup_expired_auth_records() -> dict[str, int]:
    """Delete expired pending registrations and stale OTP token rows."""
    now = _utcnow()
    stale_cutoff = now - timedelta(hours=24)

    pending_deleted = (
        PendingRegistration.query.filter(PendingRegistration.expires_at < now).delete(
            synchronize_session=False
        )
    )
    otp_deleted = (
        EmailOtpToken.query.filter(
            (EmailOtpToken.expires_at < stale_cutoff)
            | ((EmailOtpToken.is_used.is_(True)) & (EmailOtpToken.created_at < stale_cutoff))
        ).delete(synchronize_session=False)
    )
    db.session.commit()
    return {"pending_deleted": pending_deleted, "otp_deleted": otp_deleted}


def get_resend_cooldown_remaining(email: str, purpose: str) -> int:
    """Return remaining cooldown seconds before another OTP may be requested."""
    cooldown = int(current_app.config.get("OTP_RESEND_COOLDOWN_SECONDS", 60))
    latest = (
        EmailOtpToken.query.filter_by(email=email, purpose=purpose)
        .order_by(EmailOtpToken.last_sent_at.desc(), EmailOtpToken.otp_id.desc())
        .first()
    )
    if latest is None:
        return 0
    elapsed = (_utcnow() - latest.last_sent_at).total_seconds()
    remaining = int(cooldown - elapsed)
    return max(remaining, 0)


def check_rate_limits(email: str, purpose: str, request_ip: str | None) -> None:
    """Enforce resend cooldown and sliding-window request caps."""
    remaining = get_resend_cooldown_remaining(email, purpose)
    if remaining > 0:
        raise OtpRateLimitError(
            f"Please wait {remaining} seconds before requesting a new verification code.",
            retry_after_seconds=remaining,
        )

    window_minutes = int(current_app.config.get("OTP_RATE_LIMIT_WINDOW_MINUTES", 15))
    max_per_email = int(current_app.config.get("OTP_MAX_REQUESTS_PER_EMAIL", 5))
    max_per_ip = int(current_app.config.get("OTP_MAX_REQUESTS_PER_IP", 15))
    window_start = _utcnow() - timedelta(minutes=window_minutes)

    email_count = EmailOtpToken.query.filter(
        EmailOtpToken.email == email,
        EmailOtpToken.purpose == purpose,
        EmailOtpToken.created_at >= window_start,
    ).count()
    if email_count >= max_per_email:
        raise OtpRateLimitError(
            "Too many verification requests for this email. Please wait 15 minutes and try again.",
            retry_after_seconds=window_minutes * 60,
        )

    if request_ip:
        ip_count = EmailOtpToken.query.filter(
            EmailOtpToken.request_ip == request_ip,
            EmailOtpToken.created_at >= window_start,
        ).count()
        if ip_count >= max_per_ip:
            raise OtpRateLimitError(
                "Too many verification requests from your network. Please wait before trying again.",
                retry_after_seconds=window_minutes * 60,
            )


def issue_and_send_otp(
    *,
    email: str,
    purpose: str,
    request_ip: str | None = None,
    recipient_name: str | None = None,
) -> EmailOtpToken:
    """Generate a new hashed OTP, invalidate older ones, and send via Resend API.

    Raises EmailConfigurationError if Resend env vars are missing, OtpRateLimitError
    if throttled, or EmailDeliveryError if Resend delivery fails.
    """
    normalized = email.strip().lower()

    if not is_email_configured():
        raise EmailConfigurationError(
            "Email delivery is not configured yet. Please set RESEND_API_KEY and "
            "MAIL_FROM in your .env file (see docs/email_otp_setup.md)."
        )

    check_rate_limits(normalized, purpose, request_ip)

    now = _utcnow()
    expiry_minutes = int(current_app.config.get("OTP_EXPIRY_MINUTES", 5))
    max_attempts = int(current_app.config.get("OTP_MAX_ATTEMPTS", 5))

    otp_code = generate_otp()
    salt = secrets.token_hex(16)
    otp_hash = _hash_otp(otp_code, salt)

    # Attempt real email dispatch FIRST; do not invalidate old state on failure
    send_otp_email(
        to_email=normalized,
        otp_code=otp_code,
        purpose=purpose,
        recipient_name=recipient_name,
    )

    # Invalidate all prior active OTPs for this email & purpose
    EmailOtpToken.query.filter_by(
        email=normalized,
        purpose=purpose,
        is_used=False,
        is_invalidated=False,
    ).update({"is_invalidated": True}, synchronize_session=False)

    token = EmailOtpToken(
        email=normalized,
        purpose=purpose,
        otp_hash=otp_hash,
        salt=salt,
        attempts=0,
        max_attempts=max_attempts,
        is_used=False,
        is_invalidated=False,
        request_ip=(request_ip[:45] if request_ip else None),
        last_sent_at=now,
        expires_at=now + timedelta(minutes=expiry_minutes),
        created_at=now,
    )
    db.session.add(token)
    db.session.commit()
    return token


def verify_otp(
    *,
    email: str,
    purpose: str,
    submitted_otp: str,
) -> tuple[EmailOtpToken, str | None]:
    """Verify a submitted 6-digit OTP using constant-time HMAC comparison.

    Returns (token_row, raw_reset_token_or_none).
    Raises OtpVerificationError on any failure.
    """
    normalized = email.strip().lower()
    cleaned_code = (submitted_otp or "").strip()

    if len(cleaned_code) != 6 or not cleaned_code.isdigit():
        raise OtpVerificationError("Please enter the complete 6-digit verification code.")

    token = (
        EmailOtpToken.query.filter_by(
            email=normalized,
            purpose=purpose,
            is_used=False,
            is_invalidated=False,
        )
        .order_by(EmailOtpToken.created_at.desc(), EmailOtpToken.otp_id.desc())
        .first()
    )

    if token is None:
        raise OtpVerificationError(
            "No active verification code was found. Please request a new code."
        )

    now = _utcnow()
    if now > token.expires_at:
        token.is_invalidated = True
        db.session.commit()
        raise OtpVerificationError(
            "This verification code has expired. Please request a new code."
        )

    if token.attempts >= token.max_attempts:
        token.is_invalidated = True
        db.session.commit()
        raise OtpVerificationError(
            "Maximum verification attempts exceeded. Please request a new code."
        )

    candidate_hash = _hash_otp(cleaned_code, token.salt)
    if not hmac.compare_digest(candidate_hash, token.otp_hash):
        token.attempts += 1
        remaining = max(token.max_attempts - token.attempts, 0)
        if remaining == 0:
            token.is_invalidated = True
            db.session.commit()
            raise OtpVerificationError(
                "Incorrect code. Maximum attempts reached — please request a new code."
            )
        db.session.commit()
        raise OtpVerificationError(
            f"Incorrect verification code. {remaining} attempt{'s' if remaining != 1 else ''} remaining."
        )

    # Mark OTP single-use immediately
    token.is_used = True
    raw_reset_token = None

    if purpose == "RESET":
        reset_minutes = int(current_app.config.get("RESET_TOKEN_EXPIRY_MINUTES", 10))
        raw_reset_token = secrets.token_urlsafe(32)
        token.reset_token_hash = _hash_reset_token(raw_reset_token)
        token.reset_token_expires_at = now + timedelta(minutes=reset_minutes)

    db.session.commit()
    return token, raw_reset_token


def validate_reset_token(email: str, raw_token: str) -> EmailOtpToken | None:
    """Validate a single-use post-OTP reset token with constant-time check."""
    if not email or not raw_token:
        return None
    normalized = email.strip().lower()
    expected_hash = _hash_reset_token(raw_token)
    now = _utcnow()

    candidates = (
        EmailOtpToken.query.filter(
            EmailOtpToken.email == normalized,
            EmailOtpToken.purpose == "RESET",
            EmailOtpToken.is_used.is_(True),
            EmailOtpToken.reset_token_hash.isnot(None),
            EmailOtpToken.reset_token_expires_at >= now,
        )
        .order_by(EmailOtpToken.otp_id.desc())
        .all()
    )
    for row in candidates:
        if hmac.compare_digest(row.reset_token_hash, expected_hash):
            return row
    return None


def consume_reset_token(token_row: EmailOtpToken) -> None:
    """Permanently invalidate a password reset token after use."""
    token_row.reset_token_hash = None
    token_row.reset_token_expires_at = None
    token_row.is_invalidated = True
    db.session.commit()
