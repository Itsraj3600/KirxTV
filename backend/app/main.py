"""KirxTV FastAPI application entrypoint and lifespan management."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI

from app.config import Settings, get_settings
from app.db.database import Database
from app.media.base import LocalMediaSource, MediaRegistry
from app.media.indexer import MediaIndexer
from app.media.telegram_source import TelegramByteStreamer
from app.metadata.tmdb import TMDbClient
from app.routes import admin, auth, discovery, stream
from app.security.stream_tokens import ActiveStreamRegistry


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(db_path=cfg.db_path, max_page_count=cfg.db_max_page_count)
        await db.connect()

        media_registry = MediaRegistry()
        if cfg.local_media_root:
            media_registry.register(
                LocalMediaSource(cfg.local_media_root, chunk_size=cfg.tg_chunk_size_bytes)
            )
        if cfg.bot_token_list and cfg.tg_api_id and cfg.tg_api_hash:
            media_registry.register(
                TelegramByteStreamer(
                    api_id=cfg.tg_api_id,
                    api_hash=cfg.tg_api_hash,
                    bot_tokens=cfg.bot_token_list,
                    chunk_size=cfg.tg_chunk_size_bytes,
                    prefetch_chunks=cfg.tg_prefetch_chunks,
                )
            )
        await media_registry.start_all()

        tmdb = TMDbClient(api_key=cfg.tmdb_api_key, base_url=cfg.tmdb_base_url)
        indexer = MediaIndexer(db=db, tmdb=tmdb)
        stream_registry = ActiveStreamRegistry(
            active_window_seconds=cfg.stream_active_window_seconds
        )

        app.state.settings = cfg
        app.state.db = db
        app.state.media_registry = media_registry
        app.state.tmdb = tmdb
        app.state.indexer = indexer
        app.state.stream_registry = stream_registry

        try:
            yield
        finally:
            await media_registry.stop_all()
            await db.close()

    app = FastAPI(
        title="KirxTV Backend",
        version="1.0.0-m1",
        lifespan=lifespan,
    )

    @app.get("/health", tags=["system"])
    async def health():
        return {"status": "ok", "service": "kirxtv-backend"}

    app.include_router(auth.router)
    app.include_router(discovery.router)
    app.include_router(stream.router)
    app.include_router(admin.router)

    return app


app = create_app()
