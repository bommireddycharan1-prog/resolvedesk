# Security Documentation — ResolveDesk

## Security Controls Implemented

| Area | Control | Implementation |
|------|---------|----------------|
| Password Storage | Salted PBKDF2-SHA256 (600,000 iterations) | `werkzeug.security.generate_password_hash` in `User.set_password()` |
| OTP Storage | HMAC-SHA256 with random per-token salt | `app/services/otp_service.py` — plaintext OTPs never persisted or logged |
| OTP Verification | Constant-time equality | `hmac.compare_digest` |
| Brute-Force Protection | 5-attempt lockout, 60s cooldown, sliding window limits (email + IP) | `email_otp_tokens` DB-backed rate limiter |
| Account Enumeration | Generic messaging on forgot-password & duplicate registration | `app/routes/auth.py` |
| Session Security | `HttpOnly`, `SameSite=Lax`, configurable `Secure`, 8h lifetime, `session.clear()` before `logout_user()` | `config.py`, `app/routes/auth.py` |
| Session Revocation | `users.session_version` incremented on password reset & checked `before_request` | `app/__init__.py` |
| CSRF Protection | Global Flask-WTF `CSRFProtect` on all state-changing forms | `app/extensions.py` |
| Authorization / RBAC | `@user_required` and `@admin_required` decorators | `app/services/validation.py` |
| IDOR Prevention | Strict `complaint.user_id == current_user.user_id` check | `app/routes/complaints.py` |
| SQL Injection Prevention | Parameterized SQLAlchemy ORM & bound queries | `app/services/complaint_service.py` |
| XSS Prevention | Jinja2 auto-escaping + `html.escape` in OTP email renderer | `app/templates/`, `app/services/email_service.py` |
| Open Redirect Prevention | `is_safe_redirect()` allows only single-slash relative paths | `app/services/validation.py` |
| Secrets Hygiene | All DB, Flask, and SMTP secrets sourced from `.env` (`.gitignore`d) | `config.py`, `.env.example` |
| Security Headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy` | `app/__init__.py` |
| Error Handling | Custom 403/404/500 pages; zero stack trace or credential leakage | `app/__init__.py`, `app/templates/errors/` |
| Admin Provisioning | No public admin registration; CLI-only creation (`flask create-admin`) | `app/__init__.py` |

## Pre-Deployment Checklist

1. Set a cryptographically random 64-character `SECRET_KEY` in `.env`.
2. Set `FLASK_ENV=production` and `SESSION_COOKIE_SECURE=true` behind HTTPS.
3. Configure `RESEND_API_KEY` and `MAIL_FROM` (verified Resend domain) in `.env` and rotate if ever shared.
4. Change or delete all demonstration accounts created from `sample_data.sql` / `flask seed-demo`.
5. Run `flask cleanup-auth` on a periodic schedule (e.g., daily) to purge expired pending signups and old OTP records.
