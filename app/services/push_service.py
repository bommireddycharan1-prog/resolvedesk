"""Web Push (VAPID) notification delivery service for ResolveDesk PWA.

Reads `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, and optional `VAPID_SUBJECT`
exclusively from environment variables. Never hardcodes private keys.
"""

from __future__ import annotations

import json
import logging
import os
from urllib.parse import urlparse

from app.extensions import db
from app.models import PushSubscription, User

logger = logging.getLogger("complaint_management.push")


def get_vapid_public_key() -> str:
    return os.environ.get("VAPID_PUBLIC_KEY", "").strip()


def get_vapid_private_key() -> str:
    return os.environ.get("VAPID_PRIVATE_KEY", "").strip()


def get_vapid_subject() -> str:
    raw = os.environ.get("VAPID_SUBJECT", "").strip()
    if raw:
        return raw if raw.startswith(("mailto:", "https:")) else f"mailto:{raw}"
    support = os.environ.get("SUPPORT_EMAIL", "").strip()
    if support:
        return f"mailto:{support}"
    return "mailto:verify@mythai.sbs"


def is_push_configured() -> bool:
    return bool(get_vapid_public_key() and get_vapid_private_key())


def resolve_notification_url(user: User | None, complaint_id: int | None) -> str:
    if not complaint_id:
        return "/notifications/"
    if user and user.is_admin:
        return f"/admin/complaints/{complaint_id}"
    if user and user.is_faculty:
        return f"/faculty/complaints/{complaint_id}"
    return f"/complaints/{complaint_id}"


def _build_payload(
    title: str,
    message: str,
    url: str,
    tag: str | None = None,
    *,
    is_call: bool = False,
) -> str:
    data: dict = {
        "title": (title or "ResolveDesk")[:100],
        "body": (message or "")[:240],
        "url": url or "/notifications/",
        "tag": tag or "resolvedesk-alert",
        "icon": "/static/images/icon-192.png",
        "badge": "/static/images/icon-192.png",
        "is_call": bool(is_call),
    }
    if is_call:
        data["requireInteraction"] = True
        data["actions"] = [
            {"action": "answer", "title": "Answer"},
            {"action": "decline", "title": "Dismiss"},
        ]
    return json.dumps(data, ensure_ascii=False)


def send_push_to_user(
    *,
    user_id: int,
    title: str,
    message: str,
    complaint_id: int | None = None,
    url: str | None = None,
    is_call: bool = False,
) -> int:
    """Send a Web Push notification to all subscribed devices for `user_id`.

    Returns the number of devices accepted. Silently skips when VAPID keys are
    not configured or if `pywebpush` is unavailable.
    """
    if not is_push_configured():
        return 0

    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        logger.warning("pywebpush is not installed; skipping push delivery.")
        return 0

    subs = PushSubscription.query.filter_by(user_id=user_id).all()
    if not subs:
        return 0

    target_user = db.session.get(User, user_id)
    click_url = url or resolve_notification_url(target_user, complaint_id)
    tag = f"cmp-call-{complaint_id}" if (is_call and complaint_id) else (f"cmp-{complaint_id}" if complaint_id else "resolvedesk-general")
    payload = _build_payload(title=title, message=message, url=click_url, tag=tag, is_call=is_call)
    priv_key = get_vapid_private_key()
    subject = get_vapid_subject()
    extra_headers = {"Urgency": "high"} if is_call else {}

    sent = 0
    stale_ids: list[int] = []
    for sub in subs:
        sub_info = {
            "endpoint": sub.endpoint,
            "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
        }
        try:
            webpush(
                subscription_info=sub_info,
                data=payload,
                vapid_private_key=priv_key,
                vapid_claims={"sub": subject},
                headers=extra_headers or None,
                ttl=60 if is_call else 86400,
                timeout=8,
            )
            sent += 1
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):
                stale_ids.append(sub.subscription_id)
            else:
                host = urlparse(sub.endpoint).netloc or "push-service"
                logger.warning("WebPush failed for %s (status=%s).", host, status)
        except Exception as exc:
            logger.warning("WebPush unexpected error: %s", type(exc).__name__)

    if stale_ids:
        try:
            PushSubscription.query.filter(
                PushSubscription.subscription_id.in_(stale_ids)
            ).delete(synchronize_session=False)
            db.session.commit()
        except Exception:
            db.session.rollback()

    return sent
