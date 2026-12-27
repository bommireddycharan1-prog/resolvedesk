-- ============================================================================
-- Migration 014: Per-Student U & ME AI Assistant Settings
-- Stores each student's own encrypted API key, provider, and selected model.
-- Chat messages themselves are NEVER stored in the database.
-- ============================================================================

CREATE TABLE IF NOT EXISTS user_ai_settings (
    setting_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id INT UNSIGNED NOT NULL UNIQUE,
    provider VARCHAR(20) NOT NULL DEFAULT 'gemini',
    api_key_enc TEXT NULL,
    account_id VARCHAR(100) NULL,
    model VARCHAR(160) NULL,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_user_ai_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
