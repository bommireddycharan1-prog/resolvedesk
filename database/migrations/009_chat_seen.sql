-- ============================================================================
-- Migration 009: Instagram-style Read Receipts (`seen_at`) on `complaint_comments`
-- ============================================================================

SET @scol := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'complaint_comments' AND COLUMN_NAME = 'seen_at'
);
SET @sql := IF(
    @scol = 0,
    'ALTER TABLE complaint_comments ADD COLUMN seen_at DATETIME NULL',
    'SELECT "seen_at exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
