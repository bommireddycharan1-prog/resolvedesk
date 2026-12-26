# Authentication Documentation — ResolveDesk

## 1. Authentication Policy Summary

| Activity | OTP Required? | Notes |
|----------|---------------|-------|
| New account registration | **YES** | Must be `@sasi.ac.in` + 6-digit email OTP before account creation |
| Normal login | **NO** | Email + password only |
| Forgot password | **YES** | 6-digit email OTP + single-use reset token |
| Change password (signed in) | **NO** | Current password verification required |
| Edit profile | **NO** | Email address is read-only |
| Logout | **NO** | Clears session & remember cookie |
| Admin login | **NO** | Existing admin access preserved; no public admin signup |

---

## 2. College Email Domain Restriction

- Allowed domain: **`@sasi.ac.in`** (configured via `ALLOWED_EMAIL_DOMAIN`).
- Input normalization: whitespace trimmed, converted to lowercase.
- Strict exact match: splits on `@` and checks `len(parts) == 2 and parts[0] and parts[1] == "sasi.ac.in"`.
  - Rejects `gmail.com`, `yahoo.com`, `outlook.com`, `othercollege.ac.in`, and spoofed suffixes like `user@sasi.ac.in.evil.com`.
- Enforced server-side in `app/services/validation.py` (`validate_college_email`). Frontend domain hints provide instant feedback only.

---

## 3. Registration with Email OTP (`/register` → `/verify-email`)

1. User submits full name, `@sasi.ac.in` email, password, and confirm password.
2. Backend validates fields, domain, password strength (8+ chars, letter + digit), and email uniqueness.
3. Unverified data (with already-hashed PBKDF2-SHA256 password) is saved to **`pending_registrations`** — **never** into `users`.
4. A cryptographically secure 6-digit OTP (`secrets.randbelow(1_000_000)`) is hashed using `HMAC-SHA256(SECRET_KEY, salt:otp)` and stored in **`email_otp_tokens`**.
5. OTP email is dispatched via the **Resend API** (`POST https://api.resend.com/emails` using `RESEND_API_KEY` and `MAIL_FROM` on your verified domain). If Resend is unconfigured or fails, no fake OTP is issued.
6. User enters the 6-digit code in the segmented OTP input screen (direct GET without active session redirects away).
7. On valid verification:
   - Token marked `is_used = True` (single-use).
   - Account promoted into `users` with `email_verified = 1` and `email_verified_at = UTC now`.
   - Pending row deleted.
   - User redirected to `/login`.

---

## 4. OTP Security Controls

- **Generation**: Python `secrets.randbelow` (CSPRNG).
- **Storage**: `HMAC-SHA256(SECRET_KEY, f"{salt}:{otp}")` with random 16-byte per-token salt. Plaintext OTPs are never stored or logged.
- **Comparison**: Constant-time `hmac.compare_digest`.
- **Expiration**: 5 minutes (`OTP_EXPIRY_MINUTES=5`).
- **Attempt Limit**: 5 incorrect tries permanently invalidates the token.
- **Resend Cooldown**: 60 seconds (`OTP_RESEND_COOLDOWN_SECONDS=60`).
- **Superseding**: Issuing a new OTP invalidates all prior unused OTPs for `(email, purpose)`.
- **Windowed Rate Limits**: Max 5 OTP requests per email per 15 min, max 15 per IP per 15 min.
- **Cleanup**: Expired pending signups and stale OTP rows are cleaned automatically on new registrations and via `flask cleanup-auth`.

---

## 5. Password Recovery (`/forgot-password` → `/forgot-password/verify` → `/reset-password`)

1. User enters registered email. Response uses **generic anti-enumeration wording** regardless of account existence.
2. Active accounts receive a `RESET` 6-digit OTP via Resend API.
3. Correct OTP verification marks OTP `is_used = True` and mints a single-use cryptographic `reset_token` stored hashed (`reset_token_hash`) with a 10-minute expiry.
4. User creates and confirms a strong new password.
5. Backend hashes new password, **increments `users.session_version`** (instantly revoking all previously active sessions across devices!), consumes the reset token, and redirects to `/login`.

---

## 6. Legacy Account Migration Policy

Existing accounts created before Migration `001` are **never** deleted and **never** silently marked `email_verified = 1`:

- Existing **`ADMIN`** accounts preserve sign-in access so campus operations are uninterrupted.
- Existing unverified **`USER`** accounts cannot log in until verified:
  - `@sasi.ac.in` users can verify via **`/verify-existing`** (real email OTP).
  - Non-`@sasi.ac.in` legacy/demo accounts can be verified explicitly by an administrator in **Admin → Users → View → Verify Email** or via CLI:
    ```powershell
    $env:FLASK_APP="app.py"
    flask verify-user someone@example.edu
    ```
