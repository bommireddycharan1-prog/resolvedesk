-- ============================================================================
-- Migration 004: Add anonymous complaint submission flag (`is_anonymous`)
-- Safe, idempotent migration preserving all existing rows & relationships.
-- ============================================================================

SET @col_exists := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'complaints'
      AND COLUMN_NAME = 'is_anonymous'
);

SET @sql := IF(
    @col_exists = 0,
    'ALTER TABLE complaints ADD COLUMN is_anonymous TINYINT(1) NOT NULL DEFAULT 0 AFTER location, ADD INDEX idx_complaints_anonymous (is_anonymous)',
    'SELECT "is_anonymous already exists" AS info'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;
