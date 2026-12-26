# Testing Report — ResolveDesk (Auth Upgrade + UI Redesign)

**Date**: 2026-12-26  
**Environment**: Windows, Python 3.13.17, Flask 3.1.0, SQLAlchemy 2.1.10, PyMySQL 1.1.1, pytest 8.3.4, MySQL Server 8.0 (`MySQL80` live on `127.0.0.1:3306`).

---

## 1. Automated Test Suite (`pytest`)

Command: `python -m pytest -v`  
Result: **20 passed, 0 failed** (1 upstream `flask-login` `datetime.utcnow()` deprecation warning on Python 3.13).

| Group | Tests | Status |
|-------|-------|--------|
| College Email & OTP Auth (`tests/test_otp_auth.py`) | Reject Gmail/Yahoo/Outlook/external/spoofed domains, valid mixed-case `@sasi.ac.in` signup + OTP + login, duplicate blocked, missing SMTP returns 503 without faking OTP, 5-attempt lockout + 60s resend cooldown + resend invalidation, expired OTP & direct URL bypass blocked, unverified user login blocked (403), forgot-password OTP + anti-enumeration + single-use reset token + `session_version` revocation, admin department CRUD & manual email verification | **9/9 PASS** |
| Authentication & RBAC (`tests/test_auth.py`) | Landing page, valid/invalid login & logout without OTP (`remember=on`), legacy admin login preserved, unauthorized redirects, standard user 403 on admin routes (incl. `/admin/departments`), deactivated user blocked | **6/6 PASS** |
| User Complaints (`tests/test_complaints.py`) | Submit/filter/track/withdraw complaint, IDOR 403 enforcement, profile & password update | **3/3 PASS** |
| Admin Workflows (`tests/test_admin.py`) | Full 6-state lifecycle transitions + invalid jump rejection + resolution notes enforcement, reports/CSV exports/user management without leaking hashes | **2/2 PASS** |

---

## 2. Live MySQL 8.0 Migration & Integration Verification

1. **Backup taken before migration**: `mysqldump --single-transaction` saved cleanly (23,259 bytes).
2. **Migration applied**: `database/migrations/001_add_email_otp_auth.sql` completed cleanly (`MIGRATION_OK`).
3. **Existing data verified 100% preserved**:
   - `users`: **7 rows** (all legacy records retained; `email_verified = 0`, never silently faked)
   - `complaints`: **12 rows**
   - `departments`: **6 rows**
   - `categories`: **8 rows**
   - `assignments`: **10 rows**
   - `status_log`: **39 rows**
   - New tables created: `pending_registrations` (0 rows), `email_otp_tokens` (0 rows)
4. **Live Flask-on-MySQL integration script** (`CSRF` enabled):
   - All public/auth pages (`/`, `/login`, `/register`, `/forgot-password`, `/verify-existing`) returned `200 OK`.
   - Legacy admin (`admin@resolvedesk.local`) signed in cleanly against MySQL and all 8 admin routes (including `/admin/departments` and CSV export) returned `200 OK`.
   - Unverified legacy user (`aarav.sharma@example.edu`) was properly blocked (`403`) until verified.
   - Non-`@sasi.ac.in` registration (`someone@gmail.com`) was rejected cleanly server-side.

---

## 3. Browser Visual & Responsive QA

Tested live in browser against seeded preview server (`http://127.0.0.1:5055`) with **zero console errors**:

- **Landing (`/`), Register (`/register`), Login (`/login`), Forgot Password (`/forgot-password`)**: Verified at `1366×768`. Confirmed live `@sasi.ac.in` domain feedback (`charan@gmail.com` warning → `bcharan254710@sasi.ac.in` green valid), password visibility eye-toggles on all password fields, and **no OTP field on `/login`**.
- **User Portal**: `/user/dashboard`, `/complaints/1`, `/user/profile` — Reference IDs stacked cleanly beneath titles with zero horizontal scrolling.
- **Admin Portal**: `/admin/dashboard` (6 KPIs + 3 Chart.js graphs), `/admin/complaints`, `/admin/departments`, `/admin/users` (Verified badges + unclipped actions), `/admin/reports/`.
- **Responsive Viewports on `/user/dashboard`**:
  - `1366×768`: **PASS** (zero horizontal overflow)
  - `1024×768`: **PASS** (zero page-level overflow)
  - `768×1024`: **PASS** (hamburger menu collapses cleanly, zero overflow)
  - `390×844`: **PASS** (2×2 KPI strip, mobile slide-over drawer works cleanly, zero page-level overflow)
- **Fix applied after QA**: Stacked `reference_number` under titles on `/admin/complaints` to remove inner card scrolling at `1366×768`.

---

## 4. Real Email Delivery Limitation (Pending User SMTP Credentials)

`MAIL_USERNAME`, `MAIL_PASSWORD` (Gmail App Password), and `MAIL_DEFAULT_SENDER` are not yet set in `.env`. Therefore:
- Live Gmail SMTP transmission could **not** be executed end-to-end in this run.
- Both `/register` and `/forgot-password` honestly show a warning banner and refuse to fake OTP delivery until SMTP credentials are configured per [docs/email_otp_setup.md](email_otp_setup.md).
- All OTP generation, HMAC hashing, expiry, lockout, cooldown, resend invalidation, and reset-token flows were thoroughly tested via automated tests mocking only the network `smtplib` dispatch function.
