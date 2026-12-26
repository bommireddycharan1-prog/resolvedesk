"""Support & Feedback blueprint — allows Students and Faculty to contact the
platform maintainer via Resend API with an optional image attachment.
"""

import os
import re
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from app.services.email_service import (
    EmailConfigurationError,
    EmailDeliveryError,
    is_email_configured,
    send_support_email,
)
from app.services.rate_limiter import check_rate_limit

support_bp = Blueprint("support", __name__, url_prefix="/support")

SUPPORT_ISSUE_TYPES = (
    "Bug / Technical Issue",
    "Feature Request / Update Suggestion",
    "Account / Login Help",
    "Complaint Routing Issue",
    "Anonymous Privacy Concern",
    "UI / Design Feedback",
    "Other",
)

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB


def _looks_like_valid_image(data: bytes) -> bool:
    """Basic magic-byte verification to ensure uploaded file is genuinely an image."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if data.startswith(b"\xff\xd8\xff"):
        return True
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return True
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return False


def _sanitize_filename(raw_name: str) -> str:
    base = os.path.basename(raw_name or "attachment.png")
    cleaned = re.sub(r"[^A-Za-z0-9._\-]", "_", base).strip("._")
    return cleaned[:80] if cleaned else "screenshot.png"


@support_bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    support_email = current_app.config.get("SUPPORT_EMAIL", "").strip()
    email_ready = is_email_configured() and bool(support_email)
    errors: dict[str, str] = {}
    form_data = {
        "issue_type": "",
        "subject": "",
        "description": "",
    }

    if request.method == "POST":
        allowed, retry_after = check_rate_limit(
            f"support:{current_user.user_id}", limit=5, window_seconds=900
        )
        if not allowed:
            flash(f"Too many support requests sent recently. Please wait {retry_after} seconds.", "danger")
            return render_template(
                "support/index.html",
                issue_types=SUPPORT_ISSUE_TYPES,
                form_data=form_data,
                errors=errors,
                email_ready=email_ready,
                support_email_configured=bool(support_email),
            ), 429

        issue_type = request.form.get("issue_type", "").strip()
        subject = request.form.get("subject", "").strip()
        description = request.form.get("description", "").strip()
        upload = request.files.get("attachment")

        form_data = {
            "issue_type": issue_type,
            "subject": subject,
            "description": description,
        }

        if issue_type not in SUPPORT_ISSUE_TYPES:
            errors["issue_type"] = "Please choose the type of issue or feedback."

        if subject and len(subject) > 120:
            errors["subject"] = "Subject must be 120 characters or fewer."

        if not description:
            errors["description"] = "Please describe your issue or suggestion."
        elif len(description) < 10:
            errors["description"] = "Description must be at least 10 characters."
        elif len(description) > 4000:
            errors["description"] = "Description must not exceed 4,000 characters."

        attachment_filename = None
        attachment_bytes = None
        if upload and upload.filename:
            ext = os.path.splitext(upload.filename)[1].lower()
            if ext not in ALLOWED_IMAGE_EXTENSIONS:
                errors["attachment"] = (
                    f"Unsupported file type '{ext or 'unknown'}'. "
                    "Please upload a PNG, JPG, JPEG, WEBP, or GIF image."
                )
            else:
                raw_bytes = upload.read(MAX_ATTACHMENT_BYTES + 1)
                if len(raw_bytes) > MAX_ATTACHMENT_BYTES:
                    errors["attachment"] = (
                        "Image is too large (maximum allowed size is 5 MB). "
                        "Please compress or crop the screenshot and try again."
                    )
                elif not raw_bytes or not _looks_like_valid_image(raw_bytes):
                    errors["attachment"] = (
                        "The uploaded file does not appear to be a valid image. "
                        "Please attach a real PNG, JPG, WEBP, or GIF screenshot."
                    )
                else:
                    attachment_filename = _sanitize_filename(upload.filename)
                    attachment_bytes = raw_bytes

        if not errors:
            meta_parts = []
            if current_user.roll_number:
                meta_parts.append(f"Roll No: {current_user.roll_number}")
            if current_user.department:
                meta_parts.append(f"Dept: {current_user.department.department_name}")
            if getattr(current_user, "programme", None):
                meta_parts.append(f"Programme: {current_user.programme.programme_code}")
            if current_user.year_of_study:
                meta_parts.append(f"Year: {current_user.year_of_study}")
            sender_meta = " | ".join(meta_parts)

            subject_line = subject or issue_type
            try:
                send_support_email(
                    to_email=support_email,
                    sender_name=current_user.full_name,
                    sender_email=current_user.email,
                    sender_role=current_user.role_label,
                    sender_meta=sender_meta,
                    issue_type=issue_type,
                    subject_line=subject_line,
                    description=description,
                    attachment_filename=attachment_filename,
                    attachment_bytes=attachment_bytes,
                )
                flash(
                    "Your support request has been sent! We will review it and reply to your email.",
                    "success",
                )
                return redirect(url_for("support.index"))
            except (EmailConfigurationError, EmailDeliveryError) as exc:
                flash(f"Could not send support request: {exc}", "danger")
        else:
            first_err = next(iter(errors.values()))
            flash(f"Please fix the issue before sending: {first_err}", "danger")

    return render_template(
        "support/index.html",
        issue_types=SUPPORT_ISSUE_TYPES,
        form_data=form_data,
        errors=errors,
        email_ready=email_ready,
        support_email_configured=bool(support_email),
    )
