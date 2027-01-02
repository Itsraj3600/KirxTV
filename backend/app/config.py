"""Validated application settings loaded from environment / .env."""

from functools import lru_cache
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8000)
    cors_origins: str = Field(default="https://tv.kirxt.xyz,tauri://localhost,http://tauri.localhost")
    trusted_proxy_cidrs: str = Field(default="127.0.0.1/32,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16")
    rate_limit_enabled: bool = Field(default=True)
    owner_emails: str = Field(default="")

    # SQLite (<= 1 GB hard cap: 230,000 * 4 KB ~= 920 MB)
    db_path: str = Field(default="./data/kirxtv.db")
    db_max_page_count: int = Field(default=230000, ge=1000, le=250000)
    releases_dir: str = Field(default="./data/releases")

    # Security
    jwt_secret: str = Field(default="dev-only-jwt-secret-please-change-in-prod-32ch")
    stream_hmac_secret: str = Field(default="dev-only-stream-hmac-secret-change-in-prod")
    ed25519_private_key_b64: str = Field(default="")
    ci_release_secret: str = Field(default="")
    jwt_access_ttl_minutes: int = Field(default=30, ge=5)
    jwt_refresh_ttl_days: int = Field(default=30, ge=1)
    stream_token_ttl_seconds: int = Field(default=600, ge=60)
    stream_active_window_seconds: int = Field(default=90, ge=15)

    # TMDb
    tmdb_api_key: str = Field(default="")
    tmdb_base_url: str = Field(default="https://api.themoviedb.org/3")

    # Telegram Multi-Client ByteStreamer
    tg_api_id: int = Field(default=0)
    tg_api_hash: str = Field(default="")
    tg_bot_tokens: str = Field(default="")
    tg_index_channels: str = Field(default="")
    tg_chunk_size_bytes: int = Field(default=524288, ge=65536, le=1048576)
    tg_prefetch_chunks: int = Field(default=2, ge=1, le=8)

    # Local media fallback (dev / tests / future hot-cache)
    local_media_root: str = Field(default="")

    # Billing, Country Pricing & Auto-Verification (Milestone 2)
    geoip_mmdb_path: str = Field(default="")
    allow_country_override: bool = Field(default=False)
    trial_duration_days: int = Field(default=7, ge=1, le=30)
    order_ttl_minutes: int = Field(default=30, ge=5, le=120)
    canada_interac_email: str = Field(default="")
    india_upi_vpa: str = Field(default="")
    india_upi_payee_name: str = Field(default="KirxTV")
    upi_alert_senders: str = Field(default="alerts@sbi.co.in,alerts@hdfcbank.net,alerts@icicibank.com")
    imap_host: str = Field(default="imap.gmail.com")
    imap_user: str = Field(default="")
    imap_app_password: str = Field(default="")
    imap_poll_interval_seconds: int = Field(default=45, ge=10, le=300)
    maintenance_interval_seconds: int = Field(default=86400, ge=60)

    # Notifications (FCM + Admin Telegram Bot)
    firebase_credentials_path: str = Field(default="")
    admin_bot_token: str = Field(default="")
    admin_chat_id: str = Field(default="")

    @property
    def bot_token_list(self) -> List[str]:
        return [t.strip() for t in self.tg_bot_tokens.split(",") if t.strip()]

    @property
    def index_channel_list(self) -> List[int]:
        channels: List[int] = []
        for raw in self.tg_index_channels.split(","):
            raw = raw.strip()
            if not raw:
                continue
            channels.append(int(raw))
        return channels

    @property
    def owner_email_set(self) -> set[str]:
        from app.security.passwords import normalize_email
        return {normalize_email(e) for e in self.owner_emails.split(",") if e.strip()}

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def upi_alert_sender_list(self) -> List[str]:
        return [s.strip().lower() for s in self.upi_alert_senders.split(",") if s.strip()]

    @field_validator("db_max_page_count")
    @classmethod
    def enforce_1gb_cap(cls, v: int) -> int:
        # 250,000 pages * 4 KB = 1,000 MB hard ceiling
        if v > 250000:
            raise ValueError("db_max_page_count cannot exceed 250000 (~1 GB)")
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
