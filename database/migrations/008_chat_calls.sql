-- ============================================================================
-- Migration 008: WebRTC Voice & Video Call Signaling for Student <-> Faculty Chat
-- ============================================================================

CREATE TABLE IF NOT EXISTS complaint_call_sessions (
    call_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    complaint_id INT UNSIGNED NOT NULL,
    caller_id INT UNSIGNED NOT NULL,
    call_type VARCHAR(10) NOT NULL DEFAULT 'audio',
    status VARCHAR(20) NOT NULL DEFAULT 'ringing',
    offer_sdp TEXT NULL,
    answer_sdp TEXT NULL,
    started_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    answered_at DATETIME NULL,
    ended_at DATETIME NULL,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_call_complaint_status (complaint_id, status),
    CONSTRAINT fk_call_complaint FOREIGN KEY (complaint_id) REFERENCES complaints(complaint_id) ON DELETE CASCADE,
    CONSTRAINT fk_call_caller FOREIGN KEY (caller_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS complaint_call_ice (
    ice_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    call_id INT UNSIGNED NOT NULL,
    sender_id INT UNSIGNED NOT NULL,
    candidate_json TEXT NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_ice_call_id (call_id),
    CONSTRAINT fk_ice_call FOREIGN KEY (call_id) REFERENCES complaint_call_sessions(call_id) ON DELETE CASCADE,
    CONSTRAINT fk_ice_sender FOREIGN KEY (sender_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
