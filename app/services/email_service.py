"""Resend API email delivery service for ResolveDesk OTP verification emails.

Uses Resend's REST API over HTTPS configured exclusively through environment
variables (`RESEND_API_KEY` and `MAIL_FROM`). Never logs OTP codes, API keys,
or full API response bodies containing sensitive data.
"""

import base64
import html
import json
import logging
import re
import urllib.error
import urllib.request
import uuid
from flask import current_app


def _default_reply_to(cfg) -> str:
    mail_from = (cfg.get("MAIL_FROM") or "").strip()
    m = re.search(r"<([^>]+@[^>]+)>", mail_from)
    if m:
        return m.group(1).strip()
    if "@" in mail_from:
        return mail_from
    support = (cfg.get("SUPPORT_EMAIL") or "").strip()
    return support if (support and "@" in support) else ""

logger = logging.getLogger("complaint_management.email")


class EmailConfigurationError(RuntimeError):
    """Raised when required Resend configuration variables are missing."""


class EmailDeliveryError(RuntimeError):
    """Raised when the Resend API rejects or fails to send an email."""


def is_email_configured() -> bool:
    """Return True when RESEND_API_KEY and MAIL_FROM are configured."""
    cfg = current_app.config
    return bool(cfg.get("RESEND_API_KEY") and cfg.get("MAIL_FROM"))


def _render_otp_email(
    *,
    otp_code: str,
    purpose: str,
    expiry_minutes: int,
    recipient_name: str | None = None,
) -> tuple[str, str, str]:
    """Build (subject, plain_text, html_body) for a branded 6-digit OTP email."""
    safe_name = (
        html.escape(recipient_name.strip())
        if recipient_name and recipient_name.strip()
        else "Member"
    )
    greeting_name = (
        recipient_name.strip()
        if recipient_name and recipient_name.strip()
        else "Member"
    )

    if purpose == "RESET":
        subject = "Your ResolveDesk password reset code"
        heading = "Reset your ResolveDesk password"
        intro = (
            "We received a request to reset the password for your SASI Institute "
            "ResolveDesk account. Enter the 6-digit verification code below to continue."
        )
        warning = (
            "If you did not request a password reset, you can safely ignore this email. "
            "Your existing password remains unchanged."
        )
        badge_label = "Password Recovery"
    else:
        subject = "Your ResolveDesk verification code"
        heading = "Verify your SASI college email"
        intro = (
            "Thank you for registering with ResolveDesk, the SASI Institute Complaint "
            "Management Portal. Enter the 6-digit verification code below to activate your account."
        )
        warning = (
            "If you did not attempt to register an account, please ignore this email. "
            "No account will be created without entering this code."
        )
        badge_label = "Email Verification"

    plain_text = (
        f"Hello {greeting_name},\n\n"
        f"{intro}\n\n"
        f"Your 6-digit verification code is: {otp_code}\n\n"
        f"This code expires in {expiry_minutes} minutes and can only be used once.\n\n"
        f"Security notice: {warning}\n"
        "Never share this code with anyone.\n\n"
        "— ResolveDesk | SASI Institute Complaint Management Portal\n"
    )

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(subject)}</title>
</head>
<body style="margin:0; padding:0; background-color:#f2f4f7; font-family:'Segoe UI', Arial, sans-serif; color:#0f172a;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px; background:#ffffff; border:1px solid #dde2e8; border-radius:6px; overflow:hidden;">
          <tr>
            <td style="background-color:#0f2744; padding:20px 28px; color:#ffffff;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td>
                    <div style="font-size:17px; font-weight:600; letter-spacing:-0.01em;">ResolveDesk</div>
                    <div style="font-size:12px; color:#c5d4e6; margin-top:2px;">SASI Institute &middot; Complaint Management Portal</div>
                  </td>
                  <td align="right" style="vertical-align:middle;">
                    <span style="display:inline-block; padding:4px 10px; border:1px solid #335c88; border-radius:4px; font-size:11px; color:#dbeafe; background-color:#163354;">{html.escape(badge_label)}</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:28px;">
              <h1 style="margin:0 0 12px; font-size:19px; font-weight:600; color:#0f2744;">{html.escape(heading)}</h1>
              <p style="margin:0 0 12px; font-size:14px; line-height:1.6; color:#334155;">Hello {safe_name},</p>
              <p style="margin:0 0 22px; font-size:14px; line-height:1.6; color:#334155;">{html.escape(intro)}</p>

              <div style="background-color:#eef3f9; border:1px solid #c5d4e6; border-radius:6px; padding:20px; text-align:center; margin-bottom:20px;">
                <div style="font-size:11px; font-weight:600; text-transform:uppercase; letter-spacing:0.08em; color:#475569; margin-bottom:8px;">One-Time Verification Code</div>
                <div style="font-family:'Courier New', Courier, monospace; font-size:34px; font-weight:700; letter-spacing:9px; color:#0f2744;">{html.escape(otp_code)}</div>
              </div>

              <p style="margin:0 0 16px; font-size:13px; line-height:1.55; color:#475569;">
                This code expires in <strong>{expiry_minutes} minutes</strong> and can only be used once. Do not share this code with anyone, including staff members.
              </p>

              <div style="border-top:1px solid #dde2e8; padding-top:16px; margin-top:20px;">
                <p style="margin:0; font-size:12px; line-height:1.55; color:#64748b;">
                  <strong>Security notice:</strong> {html.escape(warning)}
                </p>
              </div>
            </td>
          </tr>
          <tr>
            <td style="background-color:#f7f9fb; border-top:1px solid #dde2e8; padding:14px 28px; font-size:11px; color:#64748b; text-align:center;">
              ResolveDesk &middot; SASI Institute Complaint Management System &middot; Automated verification email.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""
    return subject, plain_text, html_body


def send_otp_email(
    *,
    to_email: str,
    otp_code: str,
    purpose: str,
    recipient_name: str | None = None,
) -> dict:
    """Send a verification OTP email via the Resend REST API.

    Returns a minimal non-sensitive metadata dict (e.g., {"id": ...}) on success.
    Raises EmailConfigurationError if env vars are missing, or
    EmailDeliveryError if the API request fails.
    """
    if not is_email_configured():
        logger.warning("Resend delivery attempted without RESEND_API_KEY / MAIL_FROM.")
        raise EmailConfigurationError(
            "Email verification is not configured on this server yet. "
            "Please configure RESEND_API_KEY and MAIL_FROM in .env "
            "(see docs/email_otp_setup.md)."
        )

    cfg = current_app.config
    expiry_minutes = int(cfg.get("OTP_EXPIRY_MINUTES", 5))
    subject, plain_text, html_body = _render_otp_email(
        otp_code=otp_code,
        purpose=purpose,
        expiry_minutes=expiry_minutes,
        recipient_name=recipient_name,
    )

    api_url = cfg.get("RESEND_API_URL", "https://api.resend.com/emails")
    api_key = cfg["RESEND_API_KEY"]
    mail_from = cfg["MAIL_FROM"]
    timeout = int(cfg.get("MAIL_TIMEOUT_SECONDS", 15))

    reply_to = _default_reply_to(cfg)
    email_body = {
        "from": mail_from,
        "to": [to_email],
        "subject": subject,
        "html": html_body,
        "text": plain_text,
        "headers": {
            "X-Entity-Ref-ID": uuid.uuid4().hex,
            "Auto-Submitted": "auto-generated",
        },
    }
    if reply_to and "@" in reply_to:
        email_body["reply_to"] = reply_to

    payload = json.dumps(email_body).encode("utf-8")

    req = urllib.request.Request(
        api_url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "ResolveDesk/1.0",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_body = resp.read().decode("utf-8", errors="replace")
            if resp.status not in (200, 201, 202):
                logger.error("Resend API unexpected HTTP status=%s (purpose=%s).", resp.status, purpose)
                raise EmailDeliveryError(
                    "Unable to deliver the verification email right now. Please try again shortly."
                )
            data = json.loads(raw_body) if raw_body else {}
            msg_id = data.get("id")
            logger.info("Resend OTP email accepted (purpose=%s, id=%s).", purpose, msg_id)
            return {"id": msg_id}

    except urllib.error.HTTPError as exc:
        err_status = exc.code
        err_name = "http_error"
        try:
            body_text = exc.read().decode("utf-8", errors="replace")
            err_json = json.loads(body_text) if body_text else {}
            err_name = err_json.get("name") or err_json.get("message") or f"http_{err_status}"
        except Exception:
            pass
        logger.error(
            "Resend API rejected email (purpose=%s, status=%s, error=%s).",
            purpose,
            err_status,
            str(err_name)[:120],
        )
        if err_status in (401, 403):
            raise EmailDeliveryError(
                f"Email delivery service rejected the request (HTTP {err_status}: {str(err_name)[:160]})."
            )
        if err_status == 429:
            raise EmailDeliveryError(
                "The email service is temporarily rate-limited (HTTP 429). Please wait a minute and try again."
            )
        raise EmailDeliveryError(
            f"Unable to deliver email right now (HTTP {err_status}: {str(err_name)[:160]})."
        )

    except EmailDeliveryError:
        raise
    except Exception as exc:
        logger.error("Resend network/request error (purpose=%s, type=%s).", purpose, type(exc).__name__)
        raise EmailDeliveryError(
            f"Could not reach the email delivery service ({type(exc).__name__}). Please check connectivity and try again."
        )


def send_support_email(
    *,
    to_email: str,
    sender_name: str,
    sender_email: str,
    sender_role: str,
    sender_meta: str,
    issue_type: str,
    subject_line: str,
    description: str,
    attachment_filename: str | None = None,
    attachment_bytes: bytes | None = None,
) -> dict:
    """Send a user/faculty Support & Feedback request via Resend API.

    Supports optional image attachment encoded in base64 per Resend's API spec.
    Sets `reply_to` to the sender's email so the maintainer can reply directly.
    Never logs API keys or raw binary attachment data.
    """
    if not is_email_configured():
        raise EmailConfigurationError(
            "Support email delivery is not configured: RESEND_API_KEY and/or MAIL_FROM is missing in .env."
        )
    if not to_email or "@" not in to_email:
        raise EmailConfigurationError(
            "Support recipient email is missing or invalid. Please set SUPPORT_EMAIL in .env."
        )

    cfg = current_app.config
    api_url = cfg.get("RESEND_API_URL", "https://api.resend.com/emails")
    api_key = cfg["RESEND_API_KEY"]
    mail_from = cfg["MAIL_FROM"]
    timeout = int(cfg.get("MAIL_TIMEOUT_SECONDS", 20))

    full_subject = f"ResolveDesk Support [{issue_type}] — {subject_line}"
    safe_desc = html.escape(description).replace("\n", "<br>")
    attach_line = (
        f"Attachment: {attachment_filename} ({round(len(attachment_bytes) / 1024, 1)} KB)"
        if attachment_filename and attachment_bytes
        else "Attachment: None"
    )

    plain_text = (
        f"New ResolveDesk Support Request\n"
        f"--------------------------------\n"
        f"Category: {issue_type}\n"
        f"Subject: {subject_line}\n"
        f"From: {sender_name} ({sender_role})\n"
        f"Email: {sender_email}\n"
        f"Details: {sender_meta or 'N/A'}\n"
        f"{attach_line}\n\n"
        f"Description:\n{description}\n"
    )

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>{html.escape(full_subject)}</title></head>
<body style="margin:0; padding:0; background:#f2f4f7; font-family:'Segoe UI', Arial, sans-serif; color:#0f172a;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:28px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:580px; background:#ffffff; border:1px solid #dde2e8; border-radius:6px; overflow:hidden;">
          <tr>
            <td style="background:#0f2744; padding:18px 24px; color:#ffffff;">
              <div style="font-size:16px; font-weight:600;">ResolveDesk &middot; Support Request</div>
              <div style="font-size:12px; color:#c5d4e6; margin-top:2px;">{html.escape(issue_type)}</div>
            </td>
          </tr>
          <tr>
            <td style="padding:24px;">
              <h2 style="margin:0 0 14px; font-size:18px; color:#0f2744;">{html.escape(subject_line)}</h2>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f7f9fb; border:1px solid #dde2e8; border-radius:4px; margin-bottom:18px; font-size:13px;">
                <tr><td style="padding:8px 12px; color:#5b697c; width:130px; border-bottom:1px solid #dde2e8;"><strong>Sender</strong></td><td style="padding:8px 12px; border-bottom:1px solid #dde2e8;">{html.escape(sender_name)} ({html.escape(sender_role)})</td></tr>
                <tr><td style="padding:8px 12px; color:#5b697c; border-bottom:1px solid #dde2e8;"><strong>Email</strong></td><td style="padding:8px 12px; border-bottom:1px solid #dde2e8;">{html.escape(sender_email)}</td></tr>
                <tr><td style="padding:8px 12px; color:#5b697c; border-bottom:1px solid #dde2e8;"><strong>Profile Info</strong></td><td style="padding:8px 12px; border-bottom:1px solid #dde2e8;">{html.escape(sender_meta or 'N/A')}</td></tr>
                <tr><td style="padding:8px 12px; color:#5b697c;"><strong>Attachment</strong></td><td style="padding:8px 12px;">{html.escape(attach_line.replace('Attachment: ', ''))}</td></tr>
              </table>
              <div style="font-size:12px; font-weight:600; text-transform:uppercase; letter-spacing:0.05em; color:#5b697c; margin-bottom:6px;">Description</div>
              <div style="font-size:14px; line-height:1.6; color:#1e293b; background:#ffffff; border:1px solid #dde2e8; border-radius:4px; padding:14px;">{safe_desc}</div>
            </td>
          </tr>
          <tr>
            <td style="background:#f7f9fb; border-top:1px solid #dde2e8; padding:12px 24px; font-size:11px; color:#64748b;">
              Reply directly to this email to respond to {html.escape(sender_name)} ({html.escape(sender_email)}).
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    body_dict = {
        "from": mail_from,
        "to": [to_email],
        "reply_to": sender_email,
        "subject": full_subject,
        "html": html_body,
        "text": plain_text,
        "headers": {"X-Entity-Ref-ID": uuid.uuid4().hex},
    }
    if attachment_filename and attachment_bytes:
        body_dict["attachments"] = [
            {
                "filename": attachment_filename,
                "content": base64.b64encode(attachment_bytes).decode("ascii"),
            }
        ]

    payload = json.dumps(body_dict).encode("utf-8")
    req = urllib.request.Request(
        api_url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "ResolveDesk/1.0",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_body = resp.read().decode("utf-8", errors="replace")
            if resp.status not in (200, 201, 202):
                raise EmailDeliveryError(
                    f"Resend returned unexpected status HTTP {resp.status}. Support request was not sent."
                )
            data = json.loads(raw_body) if raw_body else {}
            msg_id = data.get("id")
            logger.info("Resend support email accepted (id=%s, has_attachment=%s).", msg_id, bool(attachment_bytes))
            return {"id": msg_id}
    except urllib.error.HTTPError as exc:
        err_status = exc.code
        err_msg = f"HTTP {err_status}"
        try:
            body_text = exc.read().decode("utf-8", errors="replace")
            err_json = json.loads(body_text) if body_text else {}
            detail = err_json.get("message") or err_json.get("name") or ""
            if detail:
                err_msg = f"HTTP {err_status}: {str(detail)[:220]}"
        except Exception:
            pass
        logger.error("Resend rejected support email (%s).", err_msg)
        raise EmailDeliveryError(f"Failed to send support email — {err_msg}")
    except EmailDeliveryError:
        raise
    except Exception as exc:
        logger.error("Resend support network error (%s: %s).", type(exc).__name__, str(exc)[:120])
        raise EmailDeliveryError(
            f"Could not reach Resend email service ({type(exc).__name__}: {str(exc)[:140]})."
        )


def send_notification_email(
    *,
    to_email: str,
    subject: str,
    heading: str,
    body_text: str,
    badge_label: str = "Portal Update",
) -> bool:
    """Best-effort Resend notification email for complaint/account lifecycle events.

    Returns True if accepted by Resend, False if unconfigured or delivery failed.
    Never raises so core database actions always succeed cleanly.
    """
    if not is_email_configured() or not to_email or "@" not in to_email:
        return False

    cfg = current_app.config
    api_url = cfg.get("RESEND_API_URL", "https://api.resend.com/emails")
    api_key = cfg["RESEND_API_KEY"]
    mail_from = cfg["MAIL_FROM"]
    timeout = min(int(cfg.get("MAIL_TIMEOUT_SECONDS", 10)), 10)

    safe_body = html.escape(body_text).replace("\n", "<br>")
    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>{html.escape(subject)}</title></head>
<body style="margin:0; padding:0; background:#f2f4f7; font-family:'Segoe UI', Arial, sans-serif; color:#0f172a;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:28px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:540px; background:#ffffff; border:1px solid #dde2e8; border-radius:6px; overflow:hidden;">
          <tr>
            <td style="background:#0f2744; padding:16px 24px; color:#ffffff;">
              <div style="font-size:15px; font-weight:600;">ResolveDesk &middot; {html.escape(badge_label)}</div>
            </td>
          </tr>
          <tr>
            <td style="padding:24px;">
              <h2 style="margin:0 0 12px; font-size:17px; color:#0f2744;">{html.escape(heading)}</h2>
              <p style="margin:0; font-size:14px; line-height:1.6; color:#334155;">{safe_body}</p>
            </td>
          </tr>
          <tr>
            <td style="background:#f7f9fb; border-top:1px solid #dde2e8; padding:12px 24px; font-size:11px; color:#64748b;">
              ResolveDesk &middot; SASI Institute Complaint Management Portal
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    payload = json.dumps(
        {
            "from": mail_from,
            "to": [to_email],
            "subject": subject,
            "html": html_body,
            "text": f"{heading}\n\n{body_text}\n\n— ResolveDesk",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        api_url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "ResolveDesk/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status in (200, 201, 202)
    except Exception as exc:
        logger.warning("Notification email skipped (%s).", type(exc).__name__)
        return False
