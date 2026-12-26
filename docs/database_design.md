# Database Design — Complaint Management System

**Database Name**: `complaint_management`  
**RDBMS**: MySQL 8.0+  
**Storage Engine**: InnoDB  
**Character Set / Collation**: `utf8mb4` / `utf8mb4_unicode_ci`  
**Normalization Target**: Third Normal Form (3NF)

## 1. ER Diagram

A vector ER diagram is included at [`database/er_diagram.svg`](../database/er_diagram.svg) (and PNG export when available). Below is an inline Mermaid ER representation of all six tables and their cardinality:

```mermaid
erDiagram
    departments ||--o{ users : "staffs (0..N)"
    departments ||--o{ categories : "default_dept (0..N)"
    departments ||--o{ complaints : "handles (0..N)"
    departments ||--o{ assignments : "assigned_dept (0..N)"
    categories ||--o{ complaints : "classifies (0..N)"
    users ||--o{ complaints : "submits (0..N)"
    users ||--o{ complaints : "assigned_admin (0..N)"
    complaints ||--o{ assignments : "tracks (0..N)"
    users ||--o{ assignments : "assigned_by_to (0..N)"
    complaints ||--|{ status_log : "logs (1..N)"
    users ||--o{ status_log : "changed_by (0..N)"

    departments {
        int department_id PK
        varchar department_name UK
        varchar description
        varchar contact_email
        tinyint is_active
        datetime created_at
    }
    users {
        int user_id PK
        varchar full_name
        varchar email UK
        varchar phone
        varchar password_hash
        enum role
        int department_id FK
        tinyint is_active
        datetime created_at
        datetime updated_at
    }
    categories {
        int category_id PK
        varchar category_name UK
        varchar description
        int default_department_id FK
        tinyint is_active
        datetime created_at
    }
    complaints {
        int complaint_id PK
        varchar reference_number UK
        int user_id FK
        int category_id FK
        int department_id FK
        int assigned_admin_id FK
        varchar title
        text description
        varchar location
        enum priority
        enum status
        text resolution_notes
        datetime created_at
        datetime updated_at
        datetime resolved_at
        datetime closed_at
    }
    assignments {
        int assignment_id PK
        int complaint_id FK
        int assigned_to FK
        int department_id FK
        int assigned_by FK
        varchar assignment_note
        datetime assigned_at
    }
    status_log {
        int log_id PK
        int complaint_id FK
        int changed_by FK
        varchar previous_status
        enum new_status
        varchar note
        datetime changed_at
    }
```

## 2. Core Required Entities Mapping

| College Spec Entity | Implemented Table | Notes |
|---------------------|-------------------|-------|
| `user` | `users` | Pluralized to avoid conflicts with the SQL reserved word `USER`. |
| `complaint` | `complaints` | Stores submitted complaints, routing, priority, status, and resolution info. |
| `status_log` | `status_log` | Append-only audit log preserving every lifecycle transition. |

Supporting normalized tables (`departments`, `categories`, `assignments`) eliminate data redundancy and preserve full reassignment history.

## 3. Table Specifications

### 3.1 `departments`
- `department_id` (`INT UNSIGNED`, PK, `AUTO_INCREMENT`)
- `department_name` (`VARCHAR(100)`, `NOT NULL`, `UNIQUE`)
- `description` (`VARCHAR(255)`, `NULL`)
- `contact_email` (`VARCHAR(150)`, `NULL`)
- `is_active` (`TINYINT(1)`, `NOT NULL`, `DEFAULT 1`)
- `created_at` (`DATETIME`, `NOT NULL`, `DEFAULT CURRENT_TIMESTAMP`)

### 3.2 `users`
- `user_id` (`INT UNSIGNED`, PK, `AUTO_INCREMENT`)
- `full_name` (`VARCHAR(120)`, `NOT NULL`)
- `email` (`VARCHAR(150)`, `NOT NULL`, `UNIQUE`)
- `phone` (`VARCHAR(20)`, `NOT NULL`)
- `password_hash` (`VARCHAR(255)`, `NOT NULL`) — Werkzeug salted PBKDF2-SHA256 hash
- `role` (`ENUM('USER','ADMIN')`, `NOT NULL`, `DEFAULT 'USER'`)
- `department_id` (`INT UNSIGNED`, FK → `departments.department_id`, `ON DELETE SET NULL`)
- `is_active` (`TINYINT(1)`, `NOT NULL`, `DEFAULT 1`)
- `created_at`, `updated_at` (`DATETIME`, `NOT NULL`)
- Index: `idx_users_role_active (role, is_active)`, `idx_users_department (department_id)`

### 3.3 `categories`
- `category_id` (`INT UNSIGNED`, PK, `AUTO_INCREMENT`)
- `category_name` (`VARCHAR(80)`, `NOT NULL`, `UNIQUE`)
- `description` (`VARCHAR(255)`, `NULL`)
- `default_department_id` (`INT UNSIGNED`, FK → `departments.department_id`, `ON DELETE SET NULL`)
- `is_active` (`TINYINT(1)`, `NOT NULL`, `DEFAULT 1`)
- `created_at` (`DATETIME`, `NOT NULL`)

### 3.4 `complaints`
- `complaint_id` (`INT UNSIGNED`, PK, `AUTO_INCREMENT`)
- `reference_number` (`VARCHAR(24)`, `NOT NULL`, `UNIQUE`) — e.g., `CMP-2026-0001`
- `user_id` (`INT UNSIGNED`, FK → `users.user_id`, `NOT NULL`, `ON DELETE RESTRICT`)
- `category_id` (`INT UNSIGNED`, FK → `categories.category_id`, `NOT NULL`, `ON DELETE RESTRICT`)
- `department_id` (`INT UNSIGNED`, FK → `departments.department_id`, `NULL`, `ON DELETE SET NULL`)
- `assigned_admin_id` (`INT UNSIGNED`, FK → `users.user_id`, `NULL`, `ON DELETE SET NULL`)
- `title` (`VARCHAR(160)`, `NOT NULL`)
- `description` (`TEXT`, `NOT NULL`)
- `location` (`VARCHAR(160)`, `NULL`)
- `priority` (`ENUM('Low','Medium','High','Urgent')`, `NOT NULL`, `DEFAULT 'Medium'`)
- `status` (`ENUM('Pending','Assigned','In Progress','Resolved','Closed','Reopened')`, `NOT NULL`, `DEFAULT 'Pending'`)
- `resolution_notes` (`TEXT`, `NULL`)
- `created_at`, `updated_at` (`DATETIME`, `NOT NULL`)
- `resolved_at`, `closed_at` (`DATETIME`, `NULL`)
- Indexes: `user_id`, `category_id`, `department_id`, `assigned_admin_id`, `(status, priority)`, `created_at`

### 3.5 `assignments`
- `assignment_id` (`INT UNSIGNED`, PK, `AUTO_INCREMENT`)
- `complaint_id` (`INT UNSIGNED`, FK → `complaints.complaint_id`, `NOT NULL`, `ON DELETE CASCADE`)
- `assigned_to` (`INT UNSIGNED`, FK → `users.user_id`, `NULL`, `ON DELETE SET NULL`)
- `department_id` (`INT UNSIGNED`, FK → `departments.department_id`, `NULL`, `ON DELETE SET NULL`)
- `assigned_by` (`INT UNSIGNED`, FK → `users.user_id`, `NOT NULL`, `ON DELETE RESTRICT`)
- `assignment_note` (`VARCHAR(500)`, `NULL`)
- `assigned_at` (`DATETIME`, `NOT NULL`)
- Index: `(complaint_id, assigned_at)`, `department_id`

### 3.6 `status_log`
- `log_id` (`INT UNSIGNED`, PK, `AUTO_INCREMENT`)
- `complaint_id` (`INT UNSIGNED`, FK → `complaints.complaint_id`, `NOT NULL`, `ON DELETE CASCADE`)
- `changed_by` (`INT UNSIGNED`, FK → `users.user_id`, `NOT NULL`, `ON DELETE RESTRICT`)
- `previous_status` (`VARCHAR(20)`, `NULL`) — `NULL` for the initial `Pending` submission
- `new_status` (`ENUM('Pending','Assigned','In Progress','Resolved','Closed','Reopened')`, `NOT NULL`)
- `note` (`VARCHAR(500)`, `NULL`)
- `changed_at` (`DATETIME`, `NOT NULL`)
- Index: `(complaint_id, changed_at)`, `changed_by`

### 3.7 `pending_registrations` *(Added in Migration 001)*
Holds unverified `@sasi.ac.in` registrations outside `users` until OTP verification succeeds.
- `pending_id` (`INT UNSIGNED`, PK, `AUTO_INCREMENT`)
- `full_name` (`VARCHAR(120)`, `NOT NULL`)
- `email` (`VARCHAR(150)`, `NOT NULL`, `UNIQUE`)
- `phone` (`VARCHAR(20)`, `NULL`)
- `password_hash` (`VARCHAR(255)`, `NOT NULL`) — PBKDF2-SHA256 hash
- `created_at`, `expires_at` (`DATETIME`, `NOT NULL`)

### 3.8 `email_otp_tokens` *(Added in Migration 001)*
Stores hashed single-use OTP codes and password-reset tokens (never plaintext).
- `otp_id` (`INT UNSIGNED`, PK, `AUTO_INCREMENT`)
- `email` (`VARCHAR(150)`, `NOT NULL`, indexed)
- `purpose` (`ENUM('REGISTER','RESET')`, `NOT NULL`)
- `otp_hash` (`VARCHAR(128)`, `NOT NULL`) — HMAC-SHA256 keyed with `SECRET_KEY`
- `salt` (`VARCHAR(64)`, `NOT NULL`)
- `reset_token_hash` (`VARCHAR(128)`, `NULL`)
- `reset_token_expires_at` (`DATETIME`, `NULL`)
- `attempts` / `max_attempts` (`INT UNSIGNED`, default `0` / `5`)
- `is_used`, `is_invalidated` (`TINYINT(1)`, default `0`)
- `request_ip` (`VARCHAR(45)`, `NULL`)
- `last_sent_at`, `expires_at`, `created_at` (`DATETIME`, `NOT NULL`)

### `users` Migration Additions (`database/migrations/001_add_email_otp_auth.sql`)
- `email_verified` (`TINYINT(1)`, `NOT NULL`, `DEFAULT 0`)
- `email_verified_at` (`DATETIME`, `NULL`)
- `session_version` (`INT UNSIGNED`, `NOT NULL`, `DEFAULT 1`) — incremented on password reset to revoke active sessions
- `phone` changed to `VARCHAR(20) NULL` for streamlined `@sasi.ac.in` signup

### 3.9 `complaint_recipients` *(Added in Migration 002)*
Tracks multi-faculty complaint routing and the atomic first-to-accept workflow (`database/migrations/002_faculty_roles_and_multi_routing.sql`).
- `recipient_id` (`INT UNSIGNED`, PK, `AUTO_INCREMENT`)
- `complaint_id` (`INT UNSIGNED`, FK → `complaints.complaint_id`, `NOT NULL`, `ON DELETE CASCADE`)
- `faculty_user_id` (`INT UNSIGNED`, FK → `users.user_id`, `NOT NULL`, `ON DELETE RESTRICT`)
- `response_status` (`ENUM('Pending','Accepted','Dismissed')`, `NOT NULL`, `DEFAULT 'Pending'`)
- `responded_at` (`DATETIME`, `NULL`)
- `created_at` (`DATETIME`, `NOT NULL`)
- Unique constraint: `uq_recipient_complaint_faculty (complaint_id, faculty_user_id)`

**`users` Migration 002 Additions:**
- `role` expanded to `ENUM('USER','FACULTY','ADMIN')` (`NOT NULL`, `DEFAULT 'USER'`)
- `roll_number` (`VARCHAR(30)`, `NULL`, indexed)

### 3.10 `academic_programmes` *(Added in Migration 003)*
Stores the official 24 SASI Institute of Technology & Engineering programmes across 5 academic levels, mapped to the 11 official academic departments (`database/migrations/003_academic_programmes_directory.sql`).
- `programme_id` (`INT UNSIGNED`, PK, `AUTO_INCREMENT`)
- `department_id` (`INT UNSIGNED`, FK → `departments.department_id`, `NOT NULL`, `ON DELETE RESTRICT`)
- `programme_name` (`VARCHAR(160)`, `NOT NULL`)
- `programme_code` (`VARCHAR(20)`, `NOT NULL`, `UNIQUE`)
- `academic_level` (`ENUM('B.Tech','MBA','M.Tech','Ph.D.','Diploma')`, `NOT NULL`)
- `duration_years` (`TINYINT UNSIGNED`, `NOT NULL`)
- `is_active` (`TINYINT(1)`, `NOT NULL`, `DEFAULT 1`)
- `created_at` (`DATETIME`, `NOT NULL`)
- Unique constraint: `uq_programme_level_name (academic_level, programme_name)`

**`departments` Migration 003 Additions:**
- `department_code` (`VARCHAR(16)`, `NULL`, `UNIQUE`) — e.g., `ASH`, `CE`, `CSE`, `CST`, `ECE`, `EEE`, `ECT`, `IT`, `AIML`, `ME`, `MBA`

**`users` & `pending_registrations` Migration 003 Additions:**
- `academic_programme_id` (`INT UNSIGNED`, FK → `academic_programmes.programme_id`, `NULL`, `ON DELETE RESTRICT` on `users`, `ON DELETE SET NULL` on `pending_registrations`)
- `year_of_study` (`VARCHAR(24)`, `NULL`)
- `section` (`VARCHAR(10)`, `NULL`)
- `pending_registrations` also stores `role` (`ENUM('USER','FACULTY')`), `roll_number`, and `department_id` so faculty and student attributes are promoted atomically upon OTP verification.

## 4. Referential Integrity Decisions

- `ON DELETE RESTRICT` on `complaints.user_id` and `complaints.category_id` prevents accidental deletion of users or categories that own historical complaints (users are deactivated via `is_active = 0` instead).
- `ON DELETE CASCADE` on `status_log.complaint_id` and `assignments.complaint_id` cleans up child audit entries only when a complaint is explicitly withdrawn/removed.
- `ON DELETE SET NULL` on optional references (`department_id`, `assigned_admin_id`, `assigned_to`) keeps complaint history intact if a department or staff link is cleared.
