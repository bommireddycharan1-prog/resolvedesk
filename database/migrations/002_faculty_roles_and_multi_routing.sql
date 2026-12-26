-- ============================================================================
-- Migration 002: Student/Faculty Roles, Roll Number, Official SASI Departments,
--                and Multi-Faculty First-to-Accept Routing (`complaint_recipients`)
-- Database: complaint_management (MySQL 8.0+, InnoDB)
-- ============================================================================

USE complaint_management;

-- 1. Extend users.role to support FACULTY alongside USER (Student) and ADMIN
ALTER TABLE users
    MODIFY COLUMN role ENUM('USER', 'FACULTY', 'ADMIN') NOT NULL DEFAULT 'USER';

-- 2. Add roll_number column to users (for Students)
SET @db := DATABASE();
SET @col_roll := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'users' AND COLUMN_NAME = 'roll_number'
);
SET @sql := IF(@col_roll = 0,
    'ALTER TABLE users ADD COLUMN roll_number VARCHAR(30) NULL AFTER phone, ADD INDEX idx_users_roll_number (roll_number)',
    'SELECT "roll_number already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 3. Add role, roll_number, department_id to pending_registrations
SET @col_pr_role := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'pending_registrations' AND COLUMN_NAME = 'role'
);
SET @sql := IF(@col_pr_role = 0,
    'ALTER TABLE pending_registrations ADD COLUMN role ENUM(\'USER\', \'FACULTY\') NOT NULL DEFAULT \'USER\' AFTER password_hash',
    'SELECT "pending role already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_pr_roll := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'pending_registrations' AND COLUMN_NAME = 'roll_number'
);
SET @sql := IF(@col_pr_roll = 0,
    'ALTER TABLE pending_registrations ADD COLUMN roll_number VARCHAR(30) NULL AFTER phone',
    'SELECT "pending roll_number already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_pr_dept := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'pending_registrations' AND COLUMN_NAME = 'department_id'
);
SET @sql := IF(@col_pr_dept = 0,
    'ALTER TABLE pending_registrations ADD COLUMN department_id INT UNSIGNED NULL AFTER role, ADD CONSTRAINT fk_pending_dept FOREIGN KEY (department_id) REFERENCES departments (department_id) ON DELETE SET NULL ON UPDATE CASCADE',
    'SELECT "pending department_id already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 4. Create complaint_recipients table (tracks multi-faculty targeted routing & first-to-accept)
CREATE TABLE IF NOT EXISTS complaint_recipients (
    recipient_id    INT UNSIGNED NOT NULL AUTO_INCREMENT,
    complaint_id    INT UNSIGNED NOT NULL,
    faculty_id      INT UNSIGNED NOT NULL,
    response_status ENUM('Pending', 'Accepted', 'Dismissed') NOT NULL DEFAULT 'Pending',
    responded_at    DATETIME NULL,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_complaint_recipients PRIMARY KEY (recipient_id),
    CONSTRAINT uq_complaint_recipient UNIQUE (complaint_id, faculty_id),
    CONSTRAINT fk_cr_complaint
        FOREIGN KEY (complaint_id) REFERENCES complaints (complaint_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_cr_faculty
        FOREIGN KEY (faculty_id) REFERENCES users (user_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    INDEX idx_cr_faculty_status (faculty_id, response_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Tracks which registered faculty received each complaint and who accepted first';
