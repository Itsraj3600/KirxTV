-- KirxTV Core SQLite Schema (v1.0)
-- Designed for <= 1 GB hard cap (PRAGMA max_page_count = 230000)

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT,
    google_sub TEXT UNIQUE,
    display_name TEXT NOT NULL DEFAULT '',
    country_code TEXT NOT NULL DEFAULT 'DEFAULT',
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    trial_used INTEGER NOT NULL DEFAULT 0,
    trial_device_hash TEXT,
    fcm_token TEXT,
    is_banned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    device_id TEXT NOT NULL,
    device_name TEXT NOT NULL DEFAULT '',
    device_class TEXT NOT NULL DEFAULT 'mobile' CHECK (device_class IN ('mobile', 'tv', 'pc')),
    refresh_token_hash TEXT NOT NULL UNIQUE,
    last_ip TEXT,
    last_active_at TEXT NOT NULL DEFAULT (datetime('now')),
    revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_user_device ON sessions(user_id, device_id);

CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE CHECK (code IN ('free', 'mobile', 'pro_family')),
    name TEXT NOT NULL,
    max_screens INTEGER NOT NULL DEFAULT 1,
    max_resolution INTEGER NOT NULL DEFAULT 0,
    allow_tv INTEGER NOT NULL DEFAULT 0,
    allow_pc INTEGER NOT NULL DEFAULT 0,
    allow_external_display INTEGER NOT NULL DEFAULT 0,
    allow_downloads INTEGER NOT NULL DEFAULT 0,
    duration_days INTEGER NOT NULL DEFAULT 30
);

CREATE TABLE IF NOT EXISTS plan_prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    country_code TEXT NOT NULL DEFAULT 'DEFAULT',
    currency TEXT NOT NULL DEFAULT 'USD',
    amount_minor INTEGER NOT NULL,
    UNIQUE(plan_id, country_code)
);

CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'trial', 'expired', 'revoked')),
    starts_at TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'admin' CHECK (source IN ('interac', 'upi', 'voucher', 'trial', 'admin'))
);
CREATE INDEX IF NOT EXISTS idx_subscriptions_user_status ON subscriptions(user_id, status, expires_at);

CREATE TABLE IF NOT EXISTS titles (
    tmdb_id INTEGER PRIMARY KEY,
    media_type TEXT NOT NULL CHECK (media_type IN ('movie', 'tv')),
    title TEXT NOT NULL,
    original_title TEXT NOT NULL DEFAULT '',
    overview TEXT NOT NULL DEFAULT '',
    release_date TEXT NOT NULL DEFAULT '',
    poster_path TEXT NOT NULL DEFAULT '',
    backdrop_path TEXT NOT NULL DEFAULT '',
    vote_average REAL NOT NULL DEFAULT 0.0,
    genres_json TEXT NOT NULL DEFAULT '[]',
    languages_json TEXT NOT NULL DEFAULT '[]',
    cast_json TEXT NOT NULL DEFAULT '[]',
    trailer_youtube_key TEXT NOT NULL DEFAULT '',
    similar_tmdb_ids_json TEXT NOT NULL DEFAULT '[]',
    is_upcoming INTEGER NOT NULL DEFAULT 0,
    available_at TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS media_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tmdb_id INTEGER NOT NULL REFERENCES titles(tmdb_id) ON DELETE CASCADE,
    season_num INTEGER,
    episode_num INTEGER,
    source_type TEXT NOT NULL CHECK (source_type IN ('telegram', 'local', 's3')),
    source_ref TEXT NOT NULL,
    file_unique_id TEXT NOT NULL UNIQUE,
    file_name TEXT NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    mime_type TEXT NOT NULL DEFAULT 'video/x-matroska',
    quality TEXT NOT NULL DEFAULT '1080p',
    audio_langs_json TEXT NOT NULL DEFAULT '[]',
    codec TEXT NOT NULL DEFAULT '',
    duration_sec INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_media_files_tmdb ON media_files(tmdb_id, season_num, episode_num);
CREATE INDEX IF NOT EXISTS idx_media_files_quality ON media_files(quality);

-- FTS5 Virtual Table for <5 ms instant search across titles + media_files
CREATE VIRTUAL TABLE IF NOT EXISTS media_fts USING fts5(
    tmdb_id UNINDEXED,
    title,
    original_title,
    cast_text,
    file_names,
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TABLE IF NOT EXISTS watch_progress (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tmdb_id INTEGER NOT NULL REFERENCES titles(tmdb_id) ON DELETE CASCADE,
    season_num INTEGER NOT NULL DEFAULT 0,
    episode_num INTEGER NOT NULL DEFAULT 0,
    position_ms INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    completed INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, tmdb_id, season_num, episode_num)
);

CREATE TABLE IF NOT EXISTS taste_profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    preferred_languages_json TEXT NOT NULL DEFAULT '[]',
    genre_weights_json TEXT NOT NULL DEFAULT '{}',
    seed_tmdb_ids_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Seed default plans (idempotent)
INSERT OR IGNORE INTO plans (code, name, max_screens, max_resolution, allow_tv, allow_pc, allow_external_display, allow_downloads, duration_days)
VALUES
    ('free', 'Free', 0, 0, 0, 0, 0, 0, 0),
    ('mobile', 'Mobile', 1, 1080, 0, 0, 0, 1, 30),
    ('pro_family', 'Pro Family', 4, 2160, 1, 1, 1, 1, 30);
