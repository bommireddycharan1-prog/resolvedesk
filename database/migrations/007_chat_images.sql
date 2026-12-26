-- ============================================================================
-- Migration 007: Chat Image Attachments on `complaint_comments`
-- ============================================================================

SET @icol := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'complaint_comments' AND COLUMN_NAME = 'image_key'
);
SET @sql := IF(
    @icol = 0,
    'ALTER TABLE complaint_comments ADD COLUMN image_key VARCHAR(255) NULL AFTER body',
    'SELECT "image_key exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
