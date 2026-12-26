# ResolveDesk — SASI Institute Complaint Management Portal (Project 13)

A production-quality full-stack **College Complaint Management System** built with **HTML5, CSS3, Vanilla JavaScript, Python Flask, SQLAlchemy, and MySQL 8.0+ (InnoDB, 3NF)**.

Upgraded with **college-exclusive `@sasi.ac.in` registration**, **real Resend API 6-digit email OTP verification**, **OTP-based password recovery with session revocation**, **Department Management**, and a **cohesive Oxford Navy + IBM Plex Sans institutional design system**.

---

## Authentication Policy

| Activity | OTP Required? | Notes |
|----------|---------------|-------|
| New account registration | **YES** | Only `@sasi.ac.in` accepted; account created only after OTP verification |
| Normal login | **NO** | Email + password only |
| Forgot password | **YES** | 6-digit OTP + single-use reset token; revokes prior sessions |
| Change password (logged in) | **NO** | Requires current password |
| Edit profile | **NO** | Email is read-only |
| Logout | **NO** | Clears session & remember cookie |
| Admin login | **NO** | Existing admin access preserved; no public admin signup |

---

## Key Features

- **User Portal**: `@sasi.ac.in` registration + OTP verification, normal password login, forgot-password OTP recovery, dashboard KPIs & status meters, complaint submission (`CMP-YYYY-XXXX`), search/filter/sort/pagination, lifecycle progress tracker & immutable `status_log` timeline, pending withdrawal, and profile/password management with visibility toggles.
- **Admin Portal**: Dedicated Oxford Navy workspace with KPI strip, live Chart.js analytics, complaint management, **Department Management** (`/admin/departments`), assignment & reassignment audit trails, controlled status transitions, resolution notes, user management with verification badges & explicit manual verification, SQL reports, and CSV exports.
- **Security**: Salted PBKDF2-SHA256 passwords, HMAC-SHA256 hashed OTPs (never plaintext), constant-time verification, 5-min expiry, 5-attempt lockout, 60s resend cooldown, windowed rate limits (email + IP), `session_version` revocation on password reset, CSRF protection, RBAC, IDOR checks, parameterized queries, and security headers.

---

## Setup & Configuration

### 1. Install Dependencies
```powershell
python -m pip install -r requirements.txt
```

### 2. Configure Environment (`.env`)
Copy `.env.example` to `.env` and fill in your MySQL credentials, `SECRET_KEY`, and Resend API settings (`RESEND_API_KEY`, `MAIL_FROM`):
```powershell
Copy-Item .env.example .env
```
See [docs/email_otp_setup.md](docs/email_otp_setup.md) for Resend setup instructions.

### 3. Database Setup & Safe Migration
- **Fresh install**:
  ```powershell
  mysql -u root -p < database/schema.sql
  ```
- **Existing database upgrade (non-destructive, preserves all existing rows)**:
  ```powershell
  mysql -u root -p complaint_management < database/migrations/001_add_email_otp_auth.sql
  ```

### 4. CLI Maintenance Commands
```powershell
$env:FLASK_APP="app.py"
flask init-db                    # Create missing tables & seed default categories/departments
flask create-admin               # Securely provision/update an administrator account
flask verify-user <email>        # Explicitly mark a legacy user's email verified
flask cleanup-auth               # Purge expired pending registrations & stale OTP rows
```

### 5. Run the Application
```powershell
python app.py
```
Open **http://127.0.0.1:5000** in your browser.

### 6. Run Automated Tests
```powershell
python -m pytest -v
```
*(All 20 automated tests cover `@sasi.ac.in` validation, OTP issuance/expiry/lockout/cooldown/single-use, SMTP-missing protection, normal login without OTP, forgot-password reset + session invalidation, RBAC, IDOR, CRUD, departments, reports, and CSV exports.)*

---

## Documentation Index

- [Authentication Documentation](docs/authentication_documentation.md)
- [Email OTP Setup (Resend API)](docs/email_otp_setup.md)
- [Security Documentation](docs/security_documentation.md)
- [Database Design & ER Diagram](docs/database_design.md)
- [Normalization (1NF → 2NF → 3NF)](docs/normalization.md)
- [SQL Query Documentation](docs/sql_documentation.md)
- [Testing Report](docs/testing_report.md)
- [User Manual](docs/user_manual.md)
- [Problem Statement](docs/problem_statement.md)
- [Requirements Specification](docs/requirements.md)
