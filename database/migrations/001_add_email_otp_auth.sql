-- ============================================================================
-- Migration 001: College Email Verification + OTP Auth + Password Recovery
-- Database: complaint_management (MySQL 8.0+, InnoDB)
-- Safety: Non-destructive migration. Preserves ALL existing users, complaints,
--         categories, departments, assignments, and status_log records.
-- ============================================================================

USE complaint_management;

-- 1. Safely alter users table (check columns before altering for idempotency)
SET @db := DATABASE();

SET @col_verified := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'users' AND COLUMN_NAME = 'email_verified'
);
SET @sql := IF(@col_verified = 0,
    'ALTER TABLE users ADD COLUMN email_verified TINYINT(1) NOT NULL DEFAULT 0 AFTER is_active',
    'SELECT "email_verified already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_verified_at := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'users' AND COLUMN_NAME = 'email_verified_at'
);
SET @sql := IF(@col_verified_at = 0,
    'ALTER TABLE users ADD COLUMN email_verified_at DATETIME NULL AFTER email_verified',
    'SELECT "email_verified_at already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_sess_ver := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'users' AND COLUMN_NAME = 'session_version'
);
SET @sql := IF(@col_sess_ver = 0,
    'ALTER TABLE users ADD COLUMN session_version INT UNSIGNED NOT NULL DEFAULT 1 AFTER email_verified_at',
    'SELECT "session_version already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- Allow optional phone on new streamlined student/staff registration (preserves existing values)
ALTER TABLE users MODIFY COLUMN phone VARCHAR(20) NULL;

-- 2. Create pending_registrations table (unverified signups stay OUT of users table)
CREATE TABLE IF NOT EXISTS pending_registrations (
    pending_id      INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    full_name       VARCHAR(120)    NOT NULL,
    email           VARCHAR(150)    NOT NULL,
    phone           VARCHAR(20)     NULL,
    password_hash   VARCHAR(255)    NOT NULL,
    created_at      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at      DATETIME        NOT NULL,

    CONSTRAINT pk_pending_registrations PRIMARY KEY (pending_id),
    CONSTRAINT uq_pending_registrations_email UNIQUE (email),
    INDEX idx_pending_expires (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Temporary unverified @sasi.ac.in registrations awaiting email OTP verification';

-- 3. Create email_otp_tokens table (hashed, single-use, expiring OTP records)
CREATE TABLE IF NOT EXISTS email_otp_tokens (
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
  COMMENT='Hashed single-use OTP tokens for registration verification and password recovery';

-- NOTE: Existing users keep email_verified = 0 (never silently assumed verified).
-- Legacy ADMIN accounts retain sign-in access; legacy USER accounts can be verified
-- via OTP (if @sasi.ac.in) or explicitly by an administrator / `flask verify-user`.
