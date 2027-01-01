"""Admin endpoints for Milestone 1: DB size stats, manual media indexing, and subscription grants."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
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


class TriggerIndexRequest(BaseModel):
    start_id: int = Field(default=1, ge=1)
    end_id: int = Field(default=400, ge=1)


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
    results = []
    for cid in channels:
        res = await indexer.index_telegram_channel(
            client, cid, start_id=body.start_id, end_id=body.end_id
        )
        results.append(res)
    return {"channels": results}
