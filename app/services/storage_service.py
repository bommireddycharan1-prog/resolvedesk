"""Object storage service for complaint attachments (Backblaze B2 S3-compatible)
with automatic local-disk fallback when B2 credentials are not configured.

Security & Privacy:
- Validates image file extension, 5 MB max size, and magic header bytes.
- Stores objects under randomized UUID keys (`complaints/<year>/<uuid>.<ext>`)
  so filenames never expose student identity on anonymous complaints.
- Serves downloads exclusively through RBAC/IDOR-checked Flask routes.
"""

import logging
import os
import uuid
from datetime import datetime, timezone
import boto3
from botocore.config import Config as BotoConfig
from flask import current_app

logger = logging.getLogger("complaint_management.storage")

ALLOWED_ATTACHMENT_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB


class AttachmentValidationError(ValueError):
    """Raised when an uploaded attachment fails format, size, or magic-byte checks."""


def is_b2_configured() -> bool:
    cfg = current_app.config
    return bool(
        cfg.get("B2_ENDPOINT")
        and cfg.get("B2_KEY_ID")
        and cfg.get("B2_APPLICATION_KEY")
        and cfg.get("B2_BUCKET_NAME")
    )


def _b2_client():
    cfg = current_app.config
    endpoint = cfg["B2_ENDPOINT"].strip()
    if not endpoint.startswith(("http://", "https://")):
        endpoint = "https://" + endpoint
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=(cfg.get("B2_REGION") or "").strip() or None,
        aws_access_key_id=cfg["B2_KEY_ID"].strip(),
        aws_secret_access_key=cfg["B2_APPLICATION_KEY"].strip(),
        config=BotoConfig(signature_version="s3v4"),
    )


def _looks_like_valid_image(data: bytes) -> bool:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if data.startswith(b"\xff\xd8\xff"):
        return True
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return True
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return False


def validate_image_upload(file_storage) -> tuple[str, bytes, str, str] | None:
    """Validate an uploaded Flask FileStorage image.

    Returns `(ext, raw_bytes, content_type, safe_display_name)` or None if no file.
    Raises `AttachmentValidationError` if invalid.
    """
    if not file_storage or not file_storage.filename:
        return None

    orig_name = os.path.basename(file_storage.filename).strip()
    ext = os.path.splitext(orig_name)[1].lower()
    if ext not in ALLOWED_ATTACHMENT_EXTS:
        raise AttachmentValidationError(
            f"Unsupported image format '{ext or 'unknown'}'. Allowed: PNG, JPG, JPEG, WEBP, GIF."
        )

    raw_bytes = file_storage.read(MAX_ATTACHMENT_BYTES + 1)
    if len(raw_bytes) > MAX_ATTACHMENT_BYTES:
        raise AttachmentValidationError("Attachment exceeds the 5 MB maximum size limit.")
    if not raw_bytes or not _looks_like_valid_image(raw_bytes):
        raise AttachmentValidationError("Uploaded file is not a valid PNG, JPG, WEBP, or GIF image.")

    content_type = CONTENT_TYPES.get(ext, "application/octet-stream")
    display_name = orig_name[:120] or f"evidence{ext}"
    return ext, raw_bytes, content_type, display_name


def save_complaint_attachment(file_storage) -> tuple[str, str] | tuple[None, None]:
    """Validate and upload a complaint image to Backblaze B2 (or local fallback).

    Returns `(storage_key, display_filename)` or `(None, None)` if no file was provided.
    """
    validated = validate_image_upload(file_storage)
    if validated is None:
        return None, None

    ext, raw_bytes, content_type, display_name = validated
    year = datetime.now(timezone.utc).year
    object_key = f"complaints/{year}/{uuid.uuid4().hex}{ext}"

    if is_b2_configured():
        bucket = current_app.config["B2_BUCKET_NAME"].strip()
        client = _b2_client()
        client.put_object(
            Bucket=bucket,
            Key=object_key,
            Body=raw_bytes,
            ContentType=content_type,
        )
        logger.info("Uploaded complaint attachment to Backblaze B2 key=%s", object_key)
    else:
        upload_root = current_app.config.get("LOCAL_UPLOAD_DIR") or os.path.join(
            current_app.instance_path, "uploads"
        )
        dest_path = os.path.join(upload_root, object_key)
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        with open(dest_path, "wb") as f:
            f.write(raw_bytes)
        logger.info("Saved complaint attachment locally key=%s", object_key)

    return object_key, display_name


def save_chat_image(file_storage, complaint_id: int) -> str | None:
    """Validate and upload a chat image to Backblaze B2 (or local fallback) under UUID key."""
    validated = validate_image_upload(file_storage)
    if validated is None:
        return None

    ext, raw_bytes, content_type, _display_name = validated
    object_key = f"chat/{int(complaint_id)}/{uuid.uuid4().hex}{ext}"

    if is_b2_configured():
        bucket = current_app.config["B2_BUCKET_NAME"].strip()
        _b2_client().put_object(
            Bucket=bucket,
            Key=object_key,
            Body=raw_bytes,
            ContentType=content_type,
        )
        logger.info("Uploaded chat image to Backblaze B2 key=%s", object_key)
    else:
        upload_root = current_app.config.get("LOCAL_UPLOAD_DIR") or os.path.join(
            current_app.instance_path, "uploads"
        )
        dest_path = os.path.join(upload_root, object_key)
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        with open(dest_path, "wb") as f:
            f.write(raw_bytes)
        logger.info("Saved chat image locally key=%s", object_key)

    return object_key


def fetch_complaint_attachment(object_key: str) -> tuple[bytes, str] | None:
    """Fetch `(raw_bytes, content_type)` from Backblaze B2 or local fallback."""
    if not object_key:
        return None
    ext = os.path.splitext(object_key)[1].lower()
    content_type = CONTENT_TYPES.get(ext, "application/octet-stream")

    if is_b2_configured():
        bucket = current_app.config["B2_BUCKET_NAME"].strip()
        try:
            resp = _b2_client().get_object(Bucket=bucket, Key=object_key)
            return resp["Body"].read(), resp.get("ContentType") or content_type
        except Exception as exc:
            logger.warning("B2 fetch failed for key=%s (%s)", object_key, type(exc).__name__)
            return None

    upload_root = current_app.config.get("LOCAL_UPLOAD_DIR") or os.path.join(
        current_app.instance_path, "uploads"
    )
    local_path = os.path.normpath(os.path.join(upload_root, object_key))
    if not local_path.startswith(os.path.normpath(upload_root)) or not os.path.exists(local_path):
        return None
    with open(local_path, "rb") as f:
        return f.read(), content_type


def delete_complaint_attachment(object_key: str | None) -> None:
    """Best-effort delete when a complaint is withdrawn or deleted."""
    if not object_key:
        return
    if is_b2_configured():
        try:
            _b2_client().delete_object(
                Bucket=current_app.config["B2_BUCKET_NAME"].strip(),
                Key=object_key,
            )
        except Exception as exc:
            logger.warning("B2 delete skipped for key=%s (%s)", object_key, type(exc).__name__)
        return

    upload_root = current_app.config.get("LOCAL_UPLOAD_DIR") or os.path.join(
        current_app.instance_path, "uploads"
    )
    local_path = os.path.normpath(os.path.join(upload_root, object_key))
    if local_path.startswith(os.path.normpath(upload_root)) and os.path.exists(local_path):
        try:
            os.remove(local_path)
        except OSError:
            pass
