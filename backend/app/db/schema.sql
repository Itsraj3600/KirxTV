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

-- Milestone 2: Billing, Promos, Campaigns, Vouchers, Coming Soon, Requests
CREATE TABLE IF NOT EXISTS promo_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    discount_type TEXT NOT NULL CHECK (discount_type IN ('percent', 'flat')),
    discount_value INTEGER NOT NULL CHECK (discount_value > 0),
    country_code TEXT,
    plan_code TEXT,
    first_time_only INTEGER NOT NULL DEFAULT 0,
    max_uses INTEGER NOT NULL DEFAULT 0,
    used_count INTEGER NOT NULL DEFAULT 0,
    per_user_limit INTEGER NOT NULL DEFAULT 1,
    starts_at TEXT,
    ends_at TEXT,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    banner_image_url TEXT NOT NULL DEFAULT '',
    promo_code_id INTEGER REFERENCES promo_codes(id) ON DELETE SET NULL,
    country_code TEXT,
    starts_at TEXT,
    ends_at TEXT,
    priority INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_code TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    promo_code_id INTEGER REFERENCES promo_codes(id) ON DELETE SET NULL,
    method TEXT NOT NULL CHECK (method IN ('interac', 'upi', 'voucher')),
    currency TEXT NOT NULL,
    base_amount_minor INTEGER NOT NULL,
    discount_minor INTEGER NOT NULL DEFAULT 0,
    unique_amount_minor INTEGER NOT NULL,
    utr_or_ref TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'verified', 'rejected', 'expired')),
    expires_at TEXT NOT NULL,
    verified_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_orders_status_amount ON orders(status, currency, unique_amount_minor);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id, created_at);

CREATE TABLE IF NOT EXISTS vouchers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code_hash TEXT NOT NULL UNIQUE,
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    duration_days INTEGER NOT NULL DEFAULT 30,
    redeemed_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    redeemed_at TEXT,
    expires_at TEXT
);

CREATE TABLE IF NOT EXISTS upcoming_reminders (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tmdb_id INTEGER NOT NULL REFERENCES titles(tmdb_id) ON DELETE CASCADE,
    notified_at TEXT,
    PRIMARY KEY (user_id, tmdb_id)
);

CREATE TABLE IF NOT EXISTS movie_requests (
    tmdb_id INTEGER PRIMARY KEY,
    media_type TEXT NOT NULL CHECK (media_type IN ('movie', 'tv')),
    title TEXT NOT NULL,
    release_year INTEGER,
    poster_path TEXT NOT NULL DEFAULT '',
    vote_count INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'fulfilled', 'declined')),
    fulfilled_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS request_votes (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tmdb_id INTEGER NOT NULL REFERENCES movie_requests(tmdb_id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, tmdb_id)
);

CREATE TABLE IF NOT EXISTS offline_licenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    device_id TEXT NOT NULL,
    media_file_id INTEGER NOT NULL REFERENCES media_files(id) ON DELETE CASCADE,
    content_key_wrapped TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    max_offline_hours INTEGER NOT NULL DEFAULT 48,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS app_releases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL CHECK (platform IN ('android_mobile', 'android_tv', 'desktop')),
    version_code INTEGER NOT NULL,
    version_name TEXT NOT NULL,
    apk_url TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    min_supported_code INTEGER NOT NULL DEFAULT 1,
    changelog TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Resumable 50,000+ file Telegram channel indexer checkpoints
CREATE TABLE IF NOT EXISTS indexer_state (
    chat_id INTEGER PRIMARY KEY,
    last_message_id INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'idle' CHECK (status IN ('idle', 'running', 'completed', 'paused', 'error')),
    indexed_count INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    skipped_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Seed default country plan prices (CA=CAD cents, IN=INR paise, DEFAULT=USD cents)
INSERT OR IGNORE INTO plan_prices (plan_id, country_code, currency, amount_minor)
SELECT id, 'CA', 'CAD', 500 FROM plans WHERE code = 'mobile';
INSERT OR IGNORE INTO plan_prices (plan_id, country_code, currency, amount_minor)
SELECT id, 'CA', 'CAD', 900 FROM plans WHERE code = 'pro_family';
INSERT OR IGNORE INTO plan_prices (plan_id, country_code, currency, amount_minor)
SELECT id, 'IN', 'INR', 14900 FROM plans WHERE code = 'mobile';
INSERT OR IGNORE INTO plan_prices (plan_id, country_code, currency, amount_minor)
SELECT id, 'IN', 'INR', 29900 FROM plans WHERE code = 'pro_family';
INSERT OR IGNORE INTO plan_prices (plan_id, country_code, currency, amount_minor)
SELECT id, 'DEFAULT', 'USD', 400 FROM plans WHERE code = 'mobile';
INSERT OR IGNORE INTO plan_prices (plan_id, country_code, currency, amount_minor)
SELECT id, 'DEFAULT', 'USD', 700 FROM plans WHERE code = 'pro_family';
