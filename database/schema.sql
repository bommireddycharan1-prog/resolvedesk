-- ============================================================================
-- COMPLAINT MANAGEMENT SYSTEM (Project 13 - FSD-1 & DBMS)
-- Database Schema Script (MySQL 8.0+, InnoDB, utf8mb4, Normalized to 3NF)
-- Database Name: complaint_management
-- ============================================================================

CREATE DATABASE IF NOT EXISTS complaint_management
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE complaint_management;

-- Disable FK checks only while dropping existing tables for clean re-init
SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS status_log;
DROP TABLE IF EXISTS assignments;
DROP TABLE IF EXISTS complaints;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS departments;
SET FOREIGN_KEY_CHECKS = 1;

-- ============================================================================
-- TABLE: departments
-- Stores operational departments responsible for handling complaints.
-- ============================================================================
CREATE TABLE departments (
    department_id   INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    department_name VARCHAR(100)    NOT NULL,
    department_code VARCHAR(16)     NULL,
    description     VARCHAR(255)    NULL,
    contact_email   VARCHAR(150)    NULL,
    is_active       TINYINT(1)      NOT NULL DEFAULT 1,
    created_at      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_departments PRIMARY KEY (department_id),
    CONSTRAINT uq_departments_name UNIQUE (department_name),
    CONSTRAINT uq_departments_code UNIQUE (department_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Operational departments responsible for complaint resolution';

-- ============================================================================
-- TABLE: users  (Represents the required core entity: "user")
-- Named plural "users" to avoid conflicts with the SQL reserved word USER.
-- Stores both standard end-users (USER) and administrators (ADMIN).
-- ============================================================================
CREATE TABLE users (
    user_id         INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    full_name       VARCHAR(120)    NOT NULL,
    email           VARCHAR(150)    NOT NULL,
    phone           VARCHAR(20)     NULL,
    roll_number     VARCHAR(30)     NULL,
    password_hash   VARCHAR(255)    NOT NULL,
    role            ENUM('USER', 'FACULTY', 'ADMIN') NOT NULL DEFAULT 'USER',
    department_id   INT UNSIGNED    NULL,
    academic_programme_id INT UNSIGNED NULL,
    year_of_study   VARCHAR(24)     NULL,
    section         VARCHAR(10)     NULL,
    is_active       TINYINT(1)      NOT NULL DEFAULT 1,
    email_verified  TINYINT(1)      NOT NULL DEFAULT 0,
    email_verified_at DATETIME      NULL,
    session_version INT UNSIGNED    NOT NULL DEFAULT 1,
    created_at      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

    CONSTRAINT pk_users PRIMARY KEY (user_id),
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT fk_users_department
        FOREIGN KEY (department_id) REFERENCES departments (department_id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    INDEX idx_users_role_active (role, is_active),
    INDEX idx_users_department (department_id),
    INDEX idx_users_roll_number (roll_number)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Core entity (user): Registered users and system administrators';

-- ============================================================================
-- TABLE: categories
-- Normalized lookup table for complaint categories and default routing.
-- ============================================================================
CREATE TABLE categories (
    category_id             INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    category_name           VARCHAR(80)     NOT NULL,
    description             VARCHAR(255)    NULL,
    default_department_id   INT UNSIGNED    NULL,
    is_active               TINYINT(1)      NOT NULL DEFAULT 1,
    created_at              DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_categories PRIMARY KEY (category_id),
    CONSTRAINT uq_categories_name UNIQUE (category_name),
    CONSTRAINT fk_categories_default_dept
        FOREIGN KEY (default_department_id) REFERENCES departments (department_id)
        ON DELETE SET NULL
        ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Complaint classification categories';

-- ============================================================================
-- TABLE: complaints  (Represents the required core entity: "complaint")
-- Stores submitted complaints, current workflow state, and resolution info.
-- ============================================================================
CREATE TABLE complaints (
    complaint_id        INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    reference_number    VARCHAR(24)     NOT NULL,
    user_id             INT UNSIGNED    NOT NULL,
    category_id         INT UNSIGNED    NOT NULL,
    department_id       INT UNSIGNED    NULL,
    assigned_admin_id   INT UNSIGNED    NULL,
    title               VARCHAR(160)    NOT NULL,
    description         TEXT            NOT NULL,
    location            VARCHAR(160)    NULL,
    is_anonymous        TINYINT(1)      NOT NULL DEFAULT 0,
    priority            ENUM('Low', 'Medium', 'High', 'Urgent') NOT NULL DEFAULT 'Medium',
    status              ENUM('Pending', 'Assigned', 'In Progress', 'Resolved', 'Closed', 'Reopened')
                                        NOT NULL DEFAULT 'Pending',
    resolution_notes    TEXT            NULL,
    created_at          DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    resolved_at         DATETIME        NULL,
    closed_at           DATETIME        NULL,

    CONSTRAINT pk_complaints PRIMARY KEY (complaint_id),
    CONSTRAINT uq_complaints_reference UNIQUE (reference_number),
    CONSTRAINT fk_complaints_user
        FOREIGN KEY (user_id) REFERENCES users (user_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT fk_complaints_category
        FOREIGN KEY (category_id) REFERENCES categories (category_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT fk_complaints_department
        FOREIGN KEY (department_id) REFERENCES departments (department_id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    CONSTRAINT fk_complaints_assigned_admin
        FOREIGN KEY (assigned_admin_id) REFERENCES users (user_id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,

    INDEX idx_complaints_user (user_id),
    INDEX idx_complaints_category (category_id),
    INDEX idx_complaints_department (department_id),
    INDEX idx_complaints_assigned_admin (assigned_admin_id),
    INDEX idx_complaints_status_priority (status, priority),
    INDEX idx_complaints_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Core entity (complaint): User-submitted complaints and current status';

-- ============================================================================
-- TABLE: assignments
-- Immutable history of complaint assignments and reassignments.
-- ============================================================================
CREATE TABLE assignments (
    assignment_id   INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    complaint_id    INT UNSIGNED    NOT NULL,
    assigned_to     INT UNSIGNED    NULL,
    department_id   INT UNSIGNED    NULL,
    assigned_by     INT UNSIGNED    NOT NULL,
    assignment_note VARCHAR(500)    NULL,
    assigned_at     DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_assignments PRIMARY KEY (assignment_id),
    CONSTRAINT fk_assignments_complaint
        FOREIGN KEY (complaint_id) REFERENCES complaints (complaint_id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT fk_assignments_to_user
        FOREIGN KEY (assigned_to) REFERENCES users (user_id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    CONSTRAINT fk_assignments_department
        FOREIGN KEY (department_id) REFERENCES departments (department_id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    CONSTRAINT fk_assignments_by_user
        FOREIGN KEY (assigned_by) REFERENCES users (user_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    INDEX idx_assignments_complaint_date (complaint_id, assigned_at),
    INDEX idx_assignments_department (department_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Audit history of complaint assignments to staff and departments';

-- ============================================================================
-- TABLE: status_log  (Required core entity: "status_log")
-- Immutable append-only audit log of every complaint status change.
-- ============================================================================
CREATE TABLE status_log (
    log_id          INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    complaint_id    INT UNSIGNED    NOT NULL,
    changed_by      INT UNSIGNED    NOT NULL,
    previous_status VARCHAR(20)     NULL,
    new_status      ENUM('Pending', 'Assigned', 'In Progress', 'Resolved', 'Closed', 'Reopened')
                                    NOT NULL,
    note            VARCHAR(500)    NULL,
    changed_at      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_status_log PRIMARY KEY (log_id),
    CONSTRAINT fk_status_log_complaint
        FOREIGN KEY (complaint_id) REFERENCES complaints (complaint_id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT fk_status_log_changed_by
        FOREIGN KEY (changed_by) REFERENCES users (user_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    INDEX idx_status_log_complaint_date (complaint_id, changed_at),
    INDEX idx_status_log_changed_by (changed_by)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Core entity (status_log): Complete chronological status change history';

-- ============================================================================
-- TABLE: academic_programmes
-- Complete SASI Institute directory (24 UG, PG, Ph.D., and Diploma programmes).
-- ============================================================================
CREATE TABLE academic_programmes (
    id              INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    department_id   INT UNSIGNED    NOT NULL,
    programme_name  VARCHAR(160)    NOT NULL,
    programme_code  VARCHAR(20)     NOT NULL,
    academic_level  ENUM('B.Tech', 'MBA', 'M.Tech', 'Ph.D.', 'Diploma') NOT NULL,
    duration_years  TINYINT UNSIGNED NULL,
    is_active       TINYINT(1)      NOT NULL DEFAULT 1,
    created_at      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_academic_programmes PRIMARY KEY (id),
    CONSTRAINT uq_academic_programmes_code UNIQUE (programme_code),
    CONSTRAINT fk_programmes_department
        FOREIGN KEY (department_id) REFERENCES departments (department_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    INDEX idx_prog_level_active (academic_level, is_active),
    INDEX idx_prog_department (department_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Complete SASI Institute programme directory (24 UG, PG, Ph.D., Diploma programmes)';

-- ============================================================================
-- TABLE: pending_registrations
-- Holds unverified @sasi.ac.in signups until email OTP verification succeeds.
-- ============================================================================
CREATE TABLE pending_registrations (
    pending_id      INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    full_name       VARCHAR(120)    NOT NULL,
    email           VARCHAR(150)    NOT NULL,
    phone           VARCHAR(20)     NULL,
    roll_number     VARCHAR(30)     NULL,
    password_hash   VARCHAR(255)    NOT NULL,
    role            ENUM('USER', 'FACULTY') NOT NULL DEFAULT 'USER',
    department_id   INT UNSIGNED    NULL,
    created_at      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at      DATETIME        NOT NULL,

    CONSTRAINT pk_pending_registrations PRIMARY KEY (pending_id),
    CONSTRAINT uq_pending_registrations_email UNIQUE (email),
    CONSTRAINT fk_pending_dept
        FOREIGN KEY (department_id) REFERENCES departments (department_id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    INDEX idx_pending_expires (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Temporary unverified registrations awaiting email OTP verification';

-- ============================================================================
-- TABLE: complaint_recipients
-- Tracks multi-faculty targeted routing & first-to-accept claim status.
-- ============================================================================
CREATE TABLE complaint_recipients (
    recipient_id    INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    complaint_id    INT UNSIGNED    NOT NULL,
    faculty_id      INT UNSIGNED    NOT NULL,
    response_status ENUM('Pending', 'Accepted', 'Dismissed') NOT NULL DEFAULT 'Pending',
    responded_at    DATETIME        NULL,
    created_at      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_complaint_recipients PRIMARY KEY (recipient_id),
    CONSTRAINT uq_complaint_recipient UNIQUE (complaint_id, faculty_id),
    CONSTRAINT fk_cr_complaint
        FOREIGN KEY (complaint_id) REFERENCES complaints (complaint_id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT fk_cr_faculty
        FOREIGN KEY (faculty_id) REFERENCES users (user_id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    INDEX idx_cr_faculty_status (faculty_id, response_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Multi-faculty routing and first-to-accept ownership tracking';

-- ============================================================================
-- TABLE: email_otp_tokens
-- Stores HMAC-SHA256 hashed, single-use, expiring OTP verification tokens.
-- ============================================================================
CREATE TABLE email_otp_tokens (
    otp_id                  INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    email                   VARCHAR(150)    NOT NULL,
    purpose                 ENUM('REGISTER', 'RESET') NOT NULL,
    otp_hash                VARCHAR(128)    NOT NULL,
    salt                    VARCHAR(64)     NOT NULL,
    reset_token_hash        VARCHAR(128)    NULL,
    reset_token_expires_at  DATETIME        NULL,
    attempts                INT UNSIGNED    NOT NULL DEFAULT 0,
    max_attempts            INT UNSIGNED    NOT NULL DEFAULT 5,
    is_used                 TINYINT(1)      NOT NULL DEFAULT 0,
    is_invalidated          TINYINT(1)      NOT NULL DEFAULT 0,
    request_ip              VARCHAR(45)     NULL,
    last_sent_at            DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at              DATETIME        NOT NULL,
    created_at              DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_email_otp_tokens PRIMARY KEY (otp_id),
    INDEX idx_otp_email_purpose (email, purpose, is_used, is_invalidated),
    INDEX idx_otp_expires (expires_at),
    INDEX idx_otp_ip_created (request_ip, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Hashed single-use OTP tokens for registration verification and password reset';
