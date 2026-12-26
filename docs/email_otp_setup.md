# Email OTP Setup Guide (Resend API) — ResolveDesk

ResolveDesk sends **real 6-digit one-time verification codes (OTP)** via the **Resend REST API** (reusing your existing verified MYTH sending domain) for:
1. New `@sasi.ac.in` account registration verification.
2. Forgot-password identity verification.

OTP is **never** sent during normal email/password login, and ResolveDesk **never** uses Gmail SMTP, App Passwords, or fake terminal OTP printing.

---

## 1. Environment Variables (`.env`)

Add these variables to your local `.env` file (never commit `.env` to Git):

```ini
# College email restriction & OTP policy
ALLOWED_EMAIL_DOMAIN=sasi.ac.in
OTP_EXPIRY_MINUTES=5
OTP_MAX_ATTEMPTS=5
OTP_RESEND_COOLDOWN_SECONDS=60

# Resend API (reusing your existing verified MYTH sending domain)
RESEND_API_KEY=re_your_api_key
MAIL_FROM=ResolveDesk <verify@your-existing-domain.com>
```

---

## 2. How Delivery Works

- Endpoint: `POST https://api.resend.com/emails`
- Authentication: `Authorization: Bearer <RESEND_API_KEY>`
- Sender: `MAIL_FROM` (must match your verified Resend domain)
- Payload: Branded Oxford Navy HTML email + plain-text fallback with:
  - Clear 6-digit monospace OTP code
  - 5-minute expiration notice
  - Security warning if the recipient did not request the code
- Failure handling: If `RESEND_API_KEY` or `MAIL_FROM` is missing, registration and password recovery return `503` with a clear configuration message. Any Resend HTTP/network failure prevents account creation or verification success and logs only non-sensitive metadata (HTTP status, error type, Resend message ID — never OTPs or API keys).

---

## 3. Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|--------------|-----|
| Yellow warning on `/register` or `/forgot-password` | Missing `RESEND_API_KEY` or `MAIL_FROM` in `.env` | Set both variables in `.env` and restart `python app.py`. |
| "Email delivery service authentication failed" | Invalid/revoked API key or unverified `MAIL_FROM` domain | Confirm `RESEND_API_KEY` is valid and `MAIL_FROM` uses your verified Resend domain. |
| "temporarily rate-limited" | Resend API HTTP 429 | Wait a minute and retry. |
| "Please wait 60 seconds" | ResolveDesk resend cooldown active | Wait until the live countdown reaches `0s`. |
| "Too many verification requests" | Windowed rate limit (5/15 min per email, 15/15 min per IP) | Wait 15 minutes before retrying. |
