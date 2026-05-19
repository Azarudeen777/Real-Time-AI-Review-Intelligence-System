-- ─────────────────────────────────────────────────────────────────────────────
-- Real-Time AI Review Analysis System — Database Schema
-- Run: mysql -u root -p < schema.sql
-- ─────────────────────────────────────────────────────────────────────────────

CREATE DATABASE IF NOT EXISTS review_analysis
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE review_analysis;

-- ── Raw scraped reviews ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS reviews (
    id               INT AUTO_INCREMENT PRIMARY KEY,
    text             TEXT         NOT NULL,
    rating           FLOAT,
    reviewer_name    VARCHAR(255),
    source           VARCHAR(50)  DEFAULT 'google_maps',
    place_query      VARCHAR(500),
    review_timestamp DATETIME,
    created_at       DATETIME     DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_source       (source),
    INDEX idx_place_query  (place_query(255)),
    INDEX idx_created_at   (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ── AI-processed results ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS analysis_results (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    review_id         INT          NOT NULL,
    sentiment         VARCHAR(20),                       -- positive / negative / neutral
    sentiment_score   FLOAT,                             -- confidence 0-1
    aspects           JSON,                              -- {"food": "positive", ...}
    irony_flag        BOOLEAN      DEFAULT FALSE,
    language          VARCHAR(10),                       -- ISO 639-1 e.g. "en", "fr"
    translated_text   TEXT,
    bot_flag          BOOLEAN      DEFAULT FALSE,
    severity_level    ENUM('low','medium','high','critical') DEFAULT 'low',
    issue_description TEXT,
    created_at        DATETIME     DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (review_id) REFERENCES reviews(id) ON DELETE CASCADE,
    INDEX idx_severity   (severity_level),
    INDEX idx_created_at (created_at),
    INDEX idx_review_id  (review_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
