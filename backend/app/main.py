"""KirxTV FastAPI application entrypoint and lifespan management."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Deque, Dict, Optional, Tuple

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger("kirxtv.main")

from app.billing.geoip import GeoIPResolver
from app.billing.imap_verifier import IMAPWatcher
from app.billing.service import BillingService
from app.config import Settings, get_settings
from app.db.database import Database
from app.media.base import LocalMediaSource, MediaRegistry
from app.media.indexer import MediaIndexer
from app.media.telegram_source import TelegramByteStreamer
from app.metadata.tmdb import TMDbClient
from app.notifications.admin_bot import AdminTelegramBot
from app.notifications.fcm import FCMNotifier
from app.routes import admin, auth, billing, discovery, downloads, requests, stream, updates
from app.security.offline_licenses import OfflineLicenseSigner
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
        offline_signer = OfflineLicenseSigner(cfg.ed25519_private_key_b64)
        geoip = GeoIPResolver(mmdb_path=cfg.geoip_mmdb_path)
        billing_svc = BillingService(db=db, settings=cfg)
        fcm = FCMNotifier(credentials_path=cfg.firebase_credentials_path)
        admin_bot = AdminTelegramBot(
            bot_token=cfg.admin_bot_token,
            chat_id=cfg.admin_chat_id,
            billing=billing_svc,
        )
        admin_bot.start_polling()
        imap_watcher = IMAPWatcher(db=db, billing=billing_svc, settings=cfg)
        imap_watcher.start()

        maint_stop = asyncio.Event()

        async def _maintenance_loop() -> None:
            while not maint_stop.is_set():
                try:
                    await asyncio.wait_for(
                        maint_stop.wait(), timeout=cfg.maintenance_interval_seconds
                    )
                    break
                except asyncio.TimeoutError:
                    try:
                        await db.maintenance()
                        stats = await db.get_size_stats()
                        await admin_bot.notify_db_size_warning(stats["usage_percent"])
                    except Exception as exc:
                        logger.warning("Maintenance task error: %s", exc)

        maint_task = asyncio.create_task(_maintenance_loop())

        app.state.settings = cfg
        app.state.db = db
        app.state.media_registry = media_registry
        app.state.tmdb = tmdb
        app.state.indexer = indexer
        app.state.stream_registry = stream_registry
        app.state.offline_signer = offline_signer
        app.state.geoip = geoip
        app.state.billing = billing_svc
        app.state.fcm = fcm
        app.state.admin_bot = admin_bot
        app.state.imap_watcher = imap_watcher

        try:
            yield
        finally:
            maint_stop.set()
            maint_task.cancel()
            try:
                await maint_task
            except asyncio.CancelledError:
                pass
            await imap_watcher.stop()
            await admin_bot.stop_polling()
            geoip.close()
            await media_registry.stop_all()
            await db.close()

    is_prod = cfg.app_env.lower() == "production"
    if is_prod:
        cfg.allow_country_override = False

    app = FastAPI(
        title="KirxTV Backend",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    # Sliding-window per-IP rate limiter
    rate_buckets: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)

    @app.middleware("http")
    async def rate_limit_middleware(request: Request, call_next):
        if cfg.rate_limit_enabled:
            path = request.url.path
            limit = 0
            bucket_name = ""
            if path.startswith("/api/auth/"):
                limit, bucket_name = 10, "auth"
            elif path in ("/api/orders", "/api/vouchers/redeem", "/api/promos/validate"):
                limit, bucket_name = 6, "billing"
            elif path == "/api/search":
                limit, bucket_name = 60, "search"

            if limit > 0:
                xff = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
                client_ip = xff or (request.client.host if request.client else "unknown")
                key = (client_ip, bucket_name)
                now = time.monotonic()
                q = rate_buckets[key]
                while q and (now - q[0]) > 60.0:
                    q.popleft()
                if len(q) >= limit:
                    return JSONResponse(
                        status_code=429,
                        content={"detail": "RATE_LIMIT_EXCEEDED"},
                        headers={"Retry-After": "60"},
                    )
                q.append(now)
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["system"])
    async def health():
        return {"status": "ok", "service": "kirxtv-backend"}

    app.include_router(auth.router)
    app.include_router(discovery.router)
    app.include_router(stream.router)
    app.include_router(downloads.router)
    app.include_router(billing.router)
    app.include_router(requests.router)
    app.include_router(updates.router)
    app.include_router(admin.router)

    # Mount web-portal/ static files when present (index.html + admin.html)
    portal_dir = Path(__file__).resolve().parents[2] / "web-portal"
    if portal_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(portal_dir), html=True), name="web-portal")

    return app


app = create_app()
