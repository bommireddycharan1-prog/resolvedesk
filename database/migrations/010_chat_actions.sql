-- ============================================================================
-- Migration 010: WhatsApp-style Reply, Emoji Reactions & Pin on `complaint_comments`
-- ============================================================================

SET @rcol := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'complaint_comments' AND COLUMN_NAME = 'reply_to_id'
);
SET @sql := IF(
    @rcol = 0,
    'ALTER TABLE complaint_comments ADD COLUMN reply_to_id INT UNSIGNED NULL',
    'SELECT "reply_to_id exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @jcol := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'complaint_comments' AND COLUMN_NAME = 'reactions_json'
);
SET @sql := IF(
    @jcol = 0,
    'ALTER TABLE complaint_comments ADD COLUMN reactions_json TEXT NULL',
    'SELECT "reactions_json exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @pcol := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'complaint_comments' AND COLUMN_NAME = 'is_pinned'
);
SET @sql := IF(
    @pcol = 0,
    'ALTER TABLE complaint_comments ADD COLUMN is_pinned TINYINT(1) NOT NULL DEFAULT 0',
    'SELECT "is_pinned exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
