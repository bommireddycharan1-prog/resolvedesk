-- ============================================================================
-- Migration 003: Official SASI Department Codes & 24 Academic Programmes
--                (B.Tech 10 incl. CIC, MBA 1, M.Tech 4, Ph.D. 5, Diploma 4)
-- Database: complaint_management (MySQL 8.0+, InnoDB)
-- Safety: Non-destructive. Extends existing `departments` and `users` tables;
--         preserves all existing users, complaints, and relationships.
-- ============================================================================

USE complaint_management;

SET @db := DATABASE();

-- 1. Add department_code to existing departments table
SET @col_dcode := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'departments' AND COLUMN_NAME = 'department_code'
);
SET @sql := IF(@col_dcode = 0,
    'ALTER TABLE departments ADD COLUMN department_code VARCHAR(16) NULL AFTER department_name, ADD CONSTRAINT uq_departments_code UNIQUE (department_code)',
    'SELECT "department_code already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 2. Create academic_programmes table (24 official UG/PG/Research/Diploma entries)
CREATE TABLE IF NOT EXISTS academic_programmes (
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

-- 3. Extend users table with academic_programme_id, year_of_study, section
SET @col_up := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'users' AND COLUMN_NAME = 'academic_programme_id'
);
SET @sql := IF(@col_up = 0,
    'ALTER TABLE users ADD COLUMN academic_programme_id INT UNSIGNED NULL AFTER department_id, ADD CONSTRAINT fk_users_programme FOREIGN KEY (academic_programme_id) REFERENCES academic_programmes (id) ON DELETE RESTRICT ON UPDATE CASCADE, ADD INDEX idx_users_programme (academic_programme_id)',
    'SELECT "users.academic_programme_id already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_uy := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'users' AND COLUMN_NAME = 'year_of_study'
);
SET @sql := IF(@col_uy = 0,
    'ALTER TABLE users ADD COLUMN year_of_study VARCHAR(24) NULL AFTER academic_programme_id',
    'SELECT "users.year_of_study already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_us := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'users' AND COLUMN_NAME = 'section'
);
SET @sql := IF(@col_us = 0,
    'ALTER TABLE users ADD COLUMN section VARCHAR(10) NULL AFTER year_of_study',
    'SELECT "users.section already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 4. Extend pending_registrations with academic_programme_id, year_of_study, section
SET @col_pp := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'pending_registrations' AND COLUMN_NAME = 'academic_programme_id'
);
SET @sql := IF(@col_pp = 0,
    'ALTER TABLE pending_registrations ADD COLUMN academic_programme_id INT UNSIGNED NULL AFTER department_id, ADD CONSTRAINT fk_pending_programme FOREIGN KEY (academic_programme_id) REFERENCES academic_programmes (id) ON DELETE SET NULL ON UPDATE CASCADE',
    'SELECT "pending.academic_programme_id already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_py := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'pending_registrations' AND COLUMN_NAME = 'year_of_study'
);
SET @sql := IF(@col_py = 0,
    'ALTER TABLE pending_registrations ADD COLUMN year_of_study VARCHAR(24) NULL AFTER academic_programme_id',
    'SELECT "pending.year_of_study already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_ps := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @db AND TABLE_NAME = 'pending_registrations' AND COLUMN_NAME = 'section'
);
SET @sql := IF(@col_ps = 0,
    'ALTER TABLE pending_registrations ADD COLUMN section VARCHAR(10) NULL AFTER year_of_study',
    'SELECT "pending.section already exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
