-- ============================================================================
-- Migration 005: Production Upgrades
--   - Faculty approval flag (`users.is_faculty_approved`)
--   - Post-resolution student rating (`complaints.student_rating`, `student_feedback`, `rated_at`)
--   - Two-way comments table (`complaint_comments`)
--   - In-app notifications table (`notifications`)
-- Safe, idempotent migration preserving all existing rows.
-- ============================================================================

SET @ucol := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'is_faculty_approved'
);
SET @sql := IF(
    @ucol = 0,
    'ALTER TABLE users ADD COLUMN is_faculty_approved TINYINT(1) NOT NULL DEFAULT 1 AFTER is_active',
    'SELECT "is_faculty_approved exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ccol := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'complaints' AND COLUMN_NAME = 'student_rating'
);
SET @sql := IF(
    @ccol = 0,
    'ALTER TABLE complaints ADD COLUMN student_rating TINYINT UNSIGNED NULL AFTER resolution_notes, ADD COLUMN student_feedback VARCHAR(500) NULL AFTER student_rating, ADD COLUMN rated_at DATETIME NULL AFTER student_feedback',
    'SELECT "student_rating exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS complaint_comments (
    comment_id    INT UNSIGNED NOT NULL AUTO_INCREMENT,
    complaint_id  INT UNSIGNED NOT NULL,
    author_id     INT UNSIGNED NOT NULL,
    body          TEXT         NOT NULL,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (comment_id),
    CONSTRAINT fk_comments_complaint FOREIGN KEY (complaint_id) REFERENCES complaints (complaint_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_comments_author FOREIGN KEY (author_id) REFERENCES users (user_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    INDEX idx_comments_complaint_created (complaint_id, created_at),
    INDEX idx_comments_author (author_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS notifications (
    notification_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id         INT UNSIGNED NOT NULL,
    complaint_id    INT UNSIGNED NULL,
    title           VARCHAR(140) NOT NULL,
    message         VARCHAR(400) NOT NULL,
    is_read         TINYINT(1)   NOT NULL DEFAULT 0,
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (notification_id),
    CONSTRAINT fk_notifications_user FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_notifications_complaint FOREIGN KEY (complaint_id) REFERENCES complaints (complaint_id) ON DELETE CASCADE ON UPDATE CASCADE,
    INDEX idx_notifications_user_read (user_id, is_read, created_at),
    INDEX idx_notifications_complaint (complaint_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
