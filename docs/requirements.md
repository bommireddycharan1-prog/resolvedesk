# User & System Requirements — Complaint Management System

## 1. User Roles

### 1.1 Standard User (`USER`)
Individuals who report issues and track their resolution progress. Standard users can register publicly, manage their own profile and password, submit complaints, withdraw pending complaints before assignment, and inspect only their own complaint records.

### 1.2 Administrator (`ADMIN`)
Authorized staff responsible for triaging, assigning, updating, resolving, closing, and reopening complaints, reviewing registered users, and generating operational reports. Administrator accounts cannot be created via public registration; they are provisioned securely through the `flask create-admin` CLI command.

## 2. Functional Requirements

| ID | Module | Requirement |
|----|--------|-------------|
| FR-01 | Auth | Users can register with full name, unique email, phone number, and hashed password. |
| FR-02 | Auth | Users and admins can sign in and sign out with secure session management. |
| FR-03 | User | Dashboard displays real DB counts (total, pending, in-progress, resolved) and recent complaints. |
| FR-04 | User | Submit complaints with title, category, priority, optional location, and description. |
| FR-05 | User | System generates a unique reference number (`CMP-YYYY-XXXX`) and initial `Pending` log entry. |
| FR-06 | User | Search, filter (status, category), sort, and paginate personal complaints. |
| FR-07 | User | Track complaint details, assigned department/officer, resolution notes, and live status timeline. |
| FR-08 | User | Update name/phone and change password after verifying the current password. |
| FR-09 | User | Withdraw own complaint only while status remains `Pending`. |
| FR-10 | Admin | View dashboard KPIs, category distribution, status distribution, and monthly trend charts from live SQL. |
| FR-11 | Admin | Search all complaints by ID, title, user name, or email; filter by status, category, priority; sort and paginate. |
| FR-12 | Admin | Assign/reassign complaints to a department and/or active administrator with assignment history logging. |
| FR-13 | Admin | Update complaint statuses following allowed transitions (`Pending` → `Assigned` → `In Progress` → `Resolved` → `Closed` → `Reopened`). |
| FR-14 | Admin | Record resolution notes (required before marking `Resolved`) and manage reopened tickets. |
| FR-15 | Admin | View registered users, inspect complaint histories, and activate/deactivate accounts without exposing password hashes. |
| FR-16 | Admin | Generate SQL reports (by category, priority, department, avg resolution time, active submitters) and export CSV files. |

## 3. Non-Functional Requirements

- **Security**: Salted password hashing (`pbkdf2:sha256:600000`), CSRF protection, parameterized SQL queries, role-based access decorators, IDOR prevention, `HttpOnly` + `SameSite=Lax` cookies, environment-based secrets, security response headers.
- **Usability & Design**: Minimal, responsive interface across desktop, tablet, and mobile viewports with accessible contrast, clear hierarchy, and crisp empty states.
- **Data Integrity**: MySQL InnoDB engine with foreign key constraints, `UNIQUE` constraints, `NOT NULL` defaults, and immutable audit history tables (`status_log`, `assignments`).
- **Performance**: Indexed foreign keys, composite `(status, priority)` index, `created_at` index, and paginated result listings.
- **Maintainability**: Modular Flask blueprint architecture separating routes, models, services, templates, CSS, JavaScript, SQL scripts, and tests.
- **Reliability**: Graceful handling of invalid logins, duplicate emails, invalid status transitions, 403/404 errors, and database connectivity issues without leaking raw tracebacks or credentials.
