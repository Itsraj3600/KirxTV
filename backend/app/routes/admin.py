"""Admin endpoints for Milestone 1: DB size stats, manual media indexing, and subscription grants."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from app.billing.service import BillingService
from app.db.database import Database
from app.deps import (
    AuthContext,
    get_db,
    get_indexer,
    get_stream_registry,
    require_admin,
)
from app.media.indexer import MediaIndexer, RawMediaItem
from app.security.stream_tokens import ActiveStreamRegistry

router = APIRouter(prefix="/api/admin", tags=["admin"])


class IndexItemRequest(BaseModel):
    source_type: Literal["telegram", "local", "s3"] = "telegram"
    source_ref: str = Field(min_length=1)
    file_unique_id: str = Field(min_length=1)
    file_name: str = Field(min_length=1)
    file_size: int = Field(ge=0)
    mime_type: str = "video/x-matroska"
    duration_sec: int = Field(default=0, ge=0)
    tmdb_id_override: Optional[int] = None


class GrantSubscriptionRequest(BaseModel):
    user_id: int = Field(gt=0)
    plan_code: Literal["mobile", "pro_family"] = "mobile"
    duration_days: int = Field(default=30, ge=1, le=365)


@router.get("/stats")
async def admin_stats(
    _admin: AuthContext = Depends(require_admin),
    db: Database = Depends(get_db),
    stream_registry: ActiveStreamRegistry = Depends(get_stream_registry),
):
    db_stats = await db.get_size_stats()
    cur_titles = await db.conn.execute("SELECT COUNT(*) FROM titles;")
    titles_count = (await cur_titles.fetchone())[0]
    cur_files = await db.conn.execute("SELECT COUNT(*) FROM media_files;")
    files_count = (await cur_files.fetchone())[0]
    cur_users = await db.conn.execute("SELECT COUNT(*) FROM users;")
    users_count = (await cur_users.fetchone())[0]

    return {
        "database": db_stats,
        "counts": {
            "users": users_count,
            "titles": titles_count,
            "media_files": files_count,
        },
        "active_streams": stream_registry.total_active_streams(),
    }


@router.post("/index/item")
async def admin_index_item(
    body: IndexItemRequest,
    _admin: AuthContext = Depends(require_admin),
    indexer: MediaIndexer = Depends(get_indexer),
):
    item = RawMediaItem(
        source_type=body.source_type,
        source_ref=body.source_ref,
        file_unique_id=body.file_unique_id,
        file_name=body.file_name,
        file_size=body.file_size,
        mime_type=body.mime_type,
        duration_sec=body.duration_sec,
        tmdb_id_override=body.tmdb_id_override,
    )
    return await indexer.index_item(item)


@router.post("/subscriptions/grant")
async def admin_grant_subscription(
    body: GrantSubscriptionRequest,
    _admin: AuthContext = Depends(require_admin),
    db: Database = Depends(get_db),
):
    cur_plan = await db.conn.execute(
        "SELECT id FROM plans WHERE code = ?;", (body.plan_code,)
    )
    plan_row = await cur_plan.fetchone()
    if plan_row is None:
        raise HTTPException(status_code=404, detail="Plan not found")

    await db.conn.execute(
        """
        INSERT INTO subscriptions (user_id, plan_id, status, starts_at, expires_at, source)
        VALUES (?, ?, 'active', datetime('now'), datetime('now', ?), 'admin');
        """,
        (body.user_id, int(plan_row["id"]), f"+{body.duration_days} days"),
    )
    await db.conn.commit()
    return {"status": "granted", "user_id": body.user_id, "plan_code": body.plan_code}


class CreatePromoRequest(BaseModel):
    code: str = Field(min_length=2, max_length=64)
    discount_type: Literal["percent", "flat"] = "percent"
    discount_value: int = Field(gt=0)
    country_code: Optional[str] = None
    plan_code: Optional[str] = None
    first_time_only: bool = False
    max_uses: int = Field(default=0, ge=0)
    per_user_limit: int = Field(default=1, ge=1)
    ends_at: Optional[str] = None


class CreateVoucherRequest(BaseModel):
    plan_code: Literal["mobile", "pro_family"] = "mobile"
    duration_days: int = Field(default=30, ge=1, le=365)


class CreateCampaignRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    subtitle: str = ""
    banner_image_url: str = ""
    promo_code_id: Optional[int] = None
    country_code: Optional[str] = None
    priority: int = 0


@router.get("/orders")
async def admin_list_orders(
    status_filter: str = "pending",
    _admin: AuthContext = Depends(require_admin),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute(
        """
        SELECT o.order_code, o.method, o.currency, o.unique_amount_minor,
               o.utr_or_ref, o.status, o.created_at, o.expires_at, u.email
        FROM orders o
        JOIN users u ON u.id = o.user_id
        WHERE o.status = ?
        ORDER BY o.created_at DESC
        LIMIT 50;
        """,
        (status_filter,),
    )
    return {"orders": [dict(r) for r in await cur.fetchall()]}


@router.post("/orders/{order_code}/approve")
async def admin_approve_order(
    order_code: str,
    request: Request,
    _admin: AuthContext = Depends(require_admin),
):
    billing: BillingService = request.app.state.billing
    return await billing.approve_order(order_code, source="admin")


@router.post("/vouchers")
async def admin_create_voucher(
    body: CreateVoucherRequest,
    request: Request,
    _admin: AuthContext = Depends(require_admin),
):
    billing: BillingService = request.app.state.billing
    code, vid = await billing.create_voucher(body.plan_code, body.duration_days)
    return {"id": vid, "code": code, "plan_code": body.plan_code, "duration_days": body.duration_days}


@router.post("/promos")
async def admin_create_promo(
    body: CreatePromoRequest,
    _admin: AuthContext = Depends(require_admin),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute(
        """
        INSERT INTO promo_codes (
            code, discount_type, discount_value, country_code, plan_code,
            first_time_only, max_uses, per_user_limit, ends_at, is_active
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1);
        """,
        (
            body.code.strip().upper(),
            body.discount_type,
            body.discount_value,
            body.country_code,
            body.plan_code,
            1 if body.first_time_only else 0,
            body.max_uses,
            body.per_user_limit,
            body.ends_at,
        ),
    )
    await db.conn.commit()
    return {"id": cur.lastrowid, "code": body.code.strip().upper()}


@router.post("/campaigns")
async def admin_create_campaign(
    body: CreateCampaignRequest,
    _admin: AuthContext = Depends(require_admin),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute(
        """
        INSERT INTO campaigns (title, subtitle, banner_image_url, promo_code_id, country_code, priority, is_active)
        VALUES (?, ?, ?, ?, ?, ?, 1);
        """,
        (
            body.title,
            body.subtitle,
            body.banner_image_url,
            body.promo_code_id,
            body.country_code,
            body.priority,
        ),
    )
    await db.conn.commit()
    return {"id": cur.lastrowid, "title": body.title}


class CreateReleaseRequest(BaseModel):
    platform: Literal["android_mobile", "android_tv", "desktop"]
    version_code: int = Field(gt=0)
    version_name: str = Field(min_length=1, max_length=32)
    apk_url: str = Field(min_length=1, max_length=512)
    sha256: str = Field(min_length=64, max_length=64)
    min_supported_code: int = Field(default=1, ge=1)
    changelog: str = ""


@router.post("/releases")
async def admin_create_release(
    body: CreateReleaseRequest,
    _admin: AuthContext = Depends(require_admin),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute(
        """
        INSERT INTO app_releases (platform, version_code, version_name, apk_url, sha256, min_supported_code, changelog)
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """,
        (
            body.platform,
            body.version_code,
            body.version_name,
            body.apk_url,
            body.sha256.lower(),
            body.min_supported_code,
            body.changelog,
        ),
    )
    await db.conn.commit()
    return {"id": cur.lastrowid, "platform": body.platform, "version_code": body.version_code}


@router.post("/releases/upload")
async def admin_upload_release(
    request: Request,
    platform: Literal["android_mobile", "android_tv", "desktop"] = Form(...),
    version_code: int = Form(..., gt=0),
    version_name: str = Form(..., min_length=1, max_length=32),
    min_supported_code: Optional[int] = Form(default=None),
    changelog: str = Form(default=""),
    file: UploadFile = File(...),
    _admin: AuthContext = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Upload .apk/.exe binary, compute SHA-256 & size, and publish forced/optional release."""
    import hashlib
    from pathlib import Path

    raw_name = Path(file.filename or f"kirxtv-{platform}-{version_name}.bin").name
    safe_name = "".join(c for c in raw_name if c.isalnum() or c in "._-")
    if not safe_name:
        safe_name = f"kirxtv-{platform}-v{version_name}.bin"

    base_dir = Path(request.app.state.settings.releases_dir).resolve() / platform
    base_dir.mkdir(parents=True, exist_ok=True)
    dest = base_dir / safe_name

    sha = hashlib.sha256()
    total_size = 0
    with dest.open("wb") as out:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            sha.update(chunk)
            total_size += len(chunk)

    digest = sha.hexdigest()
    eff_min_code = min_supported_code if min_supported_code is not None else version_code
    apk_url = f"/downloads/{platform}/{safe_name}"

    cur = await db.conn.execute(
        """
        INSERT INTO app_releases (
            platform, version_code, version_name, apk_url, sha256,
            file_size_bytes, min_supported_code, changelog
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (platform, version_code, version_name, apk_url, digest, total_size, eff_min_code, changelog),
    )
    await db.conn.commit()
    return {
        "id": cur.lastrowid,
        "platform": platform,
        "version_code": version_code,
        "version_name": version_name,
        "apk_url": apk_url,
        "sha256": digest,
        "file_size_bytes": total_size,
        "min_supported_code": eff_min_code,
    }


class TriggerIndexRequest(BaseModel):
    start_id: Optional[int] = Field(default=None, ge=1)
    end_id: int = Field(default=100000, ge=1)


@router.post("/index/trigger")
async def admin_trigger_channel_index(
    body: TriggerIndexRequest,
    request: Request,
    _admin: AuthContext = Depends(require_admin),
    indexer: MediaIndexer = Depends(get_indexer),
):
    tg = request.app.state.media_registry.get("telegram")
    if tg is None or not getattr(tg, "clients", None):
        raise HTTPException(status_code=503, detail="Telegram ByteStreamer is not active")
    client = next(iter(tg.clients.values()))
    channels = request.app.state.settings.index_channel_list
    started = indexer.start_background_index(
        client, channels, start_id=body.start_id, end_id=body.end_id
    )
    return {
        "status": "started" if started else "already_running",
        "channels": channels,
        "end_id": body.end_id,
    }


@router.get("/index/status")
async def admin_index_status(
    _admin: AuthContext = Depends(require_admin),
    indexer: MediaIndexer = Depends(get_indexer),
):
    return await indexer.get_status()


@router.post("/index/stop")
async def admin_index_stop(
    _admin: AuthContext = Depends(require_admin),
    indexer: MediaIndexer = Depends(get_indexer),
):
    indexer.request_stop()
    return {"status": "stop_requested"}


@router.post("/resync-metadata")
async def admin_resync_metadata(
    request: Request,
    _admin: AuthContext = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Re-parse and re-resolve titles with missing posters or synthetic IDs via TMDb, merging duplicates."""
    import json
    from app.metadata.parser import parse_filename

    tmdb = request.app.state.tmdb
    cur = await db.conn.execute(
        """
        SELECT t.tmdb_id, t.title, MIN(mf.file_name) AS sample_file
        FROM titles t
        LEFT JOIN media_files mf ON mf.tmdb_id = t.tmdb_id
        WHERE t.poster_path = '' OR t.poster_path IS NULL OR t.tmdb_id >= 900000000
        GROUP BY t.tmdb_id;
        """
    )
    rows = await cur.fetchall()
    updated = 0
    merged = 0

    for row in rows:
        old_id = int(row["tmdb_id"])
        source_name = row["sample_file"] or row["title"]
        parsed = parse_filename(source_name)
        meta = await tmdb.resolve_title(
            title=parsed.title, year=parsed.year, media_type=parsed.media_type
        )
        new_id = int(meta["tmdb_id"])

        await db.conn.execute(
            """
            INSERT INTO titles (
                tmdb_id, media_type, title, original_title, overview, release_date,
                poster_path, backdrop_path, vote_average, genres_json, languages_json,
                cast_json, trailer_youtube_key, similar_tmdb_ids_json, is_upcoming,
                available_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, datetime('now'), datetime('now'))
            ON CONFLICT(tmdb_id) DO UPDATE SET
                title = excluded.title,
                original_title = excluded.original_title,
                overview = excluded.overview,
                release_date = excluded.release_date,
                poster_path = excluded.poster_path,
                backdrop_path = excluded.backdrop_path,
                vote_average = excluded.vote_average,
                genres_json = excluded.genres_json,
                cast_json = excluded.cast_json,
                trailer_youtube_key = excluded.trailer_youtube_key,
                updated_at = datetime('now');
            """,
            (
                new_id,
                meta["media_type"],
                meta["title"],
                meta.get("original_title", meta["title"]),
                meta.get("overview", ""),
                meta.get("release_date", ""),
                meta.get("poster_path", ""),
                meta.get("backdrop_path", ""),
                float(meta.get("vote_average", 0.0)),
                json.dumps(meta.get("genres", [])),
                json.dumps(parsed.languages or meta.get("languages", [])),
                json.dumps(meta.get("cast", [])),
                meta.get("trailer_youtube_key", ""),
                json.dumps(meta.get("similar_tmdb_ids", [])),
            ),
        )

        if new_id != old_id:
            await db.conn.execute(
                "UPDATE media_files SET tmdb_id = ? WHERE tmdb_id = ?;", (new_id, old_id)
            )
            await db.conn.execute("DELETE FROM media_fts WHERE tmdb_id = ?;", (old_id,))
            await db.conn.execute("DELETE FROM titles WHERE tmdb_id = ?;", (old_id,))
            merged += 1
        else:
            updated += 1

        await db.conn.commit()
        await db.rebuild_fts_for_title(new_id)

    return {"scanned": len(rows), "updated": updated, "merged": merged}
