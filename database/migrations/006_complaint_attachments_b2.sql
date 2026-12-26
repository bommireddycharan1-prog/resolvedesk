-- ============================================================================
-- Migration 006: Complaint Evidence Attachments (Backblaze B2 / Local Fallback)
-- ============================================================================

SET @acol := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'complaints' AND COLUMN_NAME = 'attachment_key'
);
SET @sql := IF(
    @acol = 0,
    'ALTER TABLE complaints ADD COLUMN attachment_key VARCHAR(255) NULL AFTER location, ADD COLUMN attachment_name VARCHAR(160) NULL AFTER attachment_key',
    'SELECT "attachment_key exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
