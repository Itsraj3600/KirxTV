"""Admin endpoints for Milestone 1: DB size stats, manual media indexing, and subscription grants."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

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
