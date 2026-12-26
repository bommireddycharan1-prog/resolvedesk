-- ============================================================================
-- Migration 011: Live Typing Indicators on `complaints`
-- ============================================================================

SET @stcol := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'complaints' AND COLUMN_NAME = 'student_typing_at'
);
SET @sql := IF(
    @stcol = 0,
    'ALTER TABLE complaints ADD COLUMN student_typing_at DATETIME NULL',
    'SELECT "student_typing_at exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ftcol := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'complaints' AND COLUMN_NAME = 'faculty_typing_at'
);
SET @sql := IF(
    @ftcol = 0,
    'ALTER TABLE complaints ADD COLUMN faculty_typing_at DATETIME NULL',
    'SELECT "faculty_typing_at exists" AS info'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
