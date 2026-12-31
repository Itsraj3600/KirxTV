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

    # SQLite (<= 1 GB hard cap: 230,000 * 4 KB ~= 920 MB)
    db_path: str = Field(default="./data/kirxtv.db")
    db_max_page_count: int = Field(default=230000, ge=1000, le=250000)

    # Security
    jwt_secret: str = Field(default="dev-only-jwt-secret-please-change-in-prod-32ch")
    stream_hmac_secret: str = Field(default="dev-only-stream-hmac-secret-change-in-prod")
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
