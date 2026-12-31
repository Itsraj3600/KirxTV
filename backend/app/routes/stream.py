"""Zero-trust signed streaming (HTTP 206 Partial Content) + watch progress sync."""

from __future__ import annotations

import re
from typing import Optional, Tuple

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import Settings
from app.db.database import Database
from app.deps import (
    AuthContext,
    get_db,
    get_media_registry,
    get_settings_dep,
    get_stream_registry,
    get_user_active_plan,
    require_auth,
)
from app.media.base import MediaRegistry
from app.security.stream_tokens import (
    ActiveStreamRegistry,
    StreamTokenError,
    sign_stream_token,
    verify_stream_token,
)

router = APIRouter(prefix="/api", tags=["streaming"])

QUALITY_TO_RES = {
    "480p": 480,
    "720p": 720,
    "1080p": 1080,
    "2160p": 2160,
}

RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


class AuthorizeStreamRequest(BaseModel):
    media_file_id: int = Field(gt=0)


class ProgressRequest(BaseModel):
    tmdb_id: int = Field(gt=0)
    season_num: int = Field(default=0, ge=0)
    episode_num: int = Field(default=0, ge=0)
    position_ms: int = Field(ge=0)
    duration_ms: int = Field(ge=0)
    completed: bool = False


def _parse_range_header(range_header: Optional[str], file_size: int) -> Tuple[int, int, bool]:
    """Return (start, end, is_partial) for inclusive byte range [start, end]."""
    if not range_header:
        return 0, file_size - 1, False

    m = RANGE_RE.match(range_header.strip())
    if not m:
        raise HTTPException(status_code=416, detail="Invalid Range header")

    start_s, end_s = m.group(1), m.group(2)
    if start_s == "" and end_s == "":
        raise HTTPException(status_code=416, detail="Empty Range header")

    if start_s == "":
        # Suffix range: bytes=-500
        suffix = int(end_s)
        start = max(0, file_size - suffix)
        end = file_size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s else file_size - 1

    if start < 0 or start >= file_size or end < start:
        raise HTTPException(
            status_code=416,
            detail="Requested Range Not Satisfiable",
            headers={"Content-Range": f"bytes */{file_size}"},
        )
    end = min(end, file_size - 1)
    return start, end, True


@router.post("/stream/authorize")
async def authorize_stream(
    body: AuthorizeStreamRequest,
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    stream_registry: ActiveStreamRegistry = Depends(get_stream_registry),
):
    """Verify active subscription, device_class, max_resolution, and concurrent screens."""
    plan = await get_user_active_plan(db, auth.user_id)
    if plan.max_resolution <= 0 or plan.max_screens <= 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SUBSCRIPTION_REQUIRED",
        )

    if auth.device_class == "tv" and not plan.allow_tv:
        raise HTTPException(status_code=403, detail="PLAN_DEVICE_NOT_ALLOWED")
    if auth.device_class == "pc" and not plan.allow_pc:
        raise HTTPException(status_code=403, detail="PLAN_DEVICE_NOT_ALLOWED")

    cur = await db.conn.execute(
        "SELECT id, quality, mime_type, file_size FROM media_files WHERE id = ?;",
        (body.media_file_id,),
    )
    mf = await cur.fetchone()
    if mf is None:
        raise HTTPException(status_code=404, detail="Media file not found")

    file_res = QUALITY_TO_RES.get(mf["quality"], 1080)
    if file_res > plan.max_resolution:
        raise HTTPException(
            status_code=403,
            detail=f"PLAN_RESOLUTION_EXCEEDED: max {plan.max_resolution}p",
        )

    if not stream_registry.check_and_touch(auth.user_id, auth.device_id, plan.max_screens):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="STREAM_LIMIT_REACHED",
        )

    signed = sign_stream_token(
        secret=settings.stream_hmac_secret,
        user_id=auth.user_id,
        device_id=auth.device_id,
        media_file_id=int(mf["id"]),
        max_res=plan.max_resolution,
        ttl_seconds=settings.stream_token_ttl_seconds,
    )
    return {
        "stream_url": f"/api/stream/{signed}",
        "signed_token": signed,
        "expires_in": settings.stream_token_ttl_seconds,
        "mime_type": mf["mime_type"],
        "file_size": mf["file_size"],
        "allow_external_display": plan.allow_external_display,
    }


@router.get("/stream/{signed_token}")
async def stream_media(
    signed_token: str,
    range_header: Optional[str] = Header(default=None, alias="Range"),
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    media_registry: MediaRegistry = Depends(get_media_registry),
    stream_registry: ActiveStreamRegistry = Depends(get_stream_registry),
):
    """Serve media bytes with HTTP 206 Partial Content using a device-bound HMAC token."""
    try:
        token_data = verify_stream_token(settings.stream_hmac_secret, signed_token)
    except StreamTokenError as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    # Re-verify subscription & concurrent screen cap on every range request
    plan = await get_user_active_plan(db, token_data.user_id)
    if plan.max_resolution <= 0 or plan.max_screens <= 0:
        raise HTTPException(status_code=403, detail="SUBSCRIPTION_REQUIRED")

    if not stream_registry.check_and_touch(
        token_data.user_id, token_data.device_id, plan.max_screens
    ):
        raise HTTPException(status_code=409, detail="STREAM_LIMIT_REACHED")

    cur = await db.conn.execute(
        "SELECT source_type, source_ref, file_size, mime_type, file_name FROM media_files WHERE id = ?;",
        (token_data.media_file_id,),
    )
    mf = await cur.fetchone()
    if mf is None:
        raise HTTPException(status_code=404, detail="Media file not found")

    source = media_registry.get(mf["source_type"])
    if source is None:
        raise HTTPException(
            status_code=503,
            detail=f"MediaSource '{mf['source_type']}' is not configured",
        )

    file_size = int(mf["file_size"])
    if file_size <= 0:
        info = await source.get_info(mf["source_ref"])
        file_size = info.file_size

    start, end, is_partial = _parse_range_header(range_header, file_size)
    content_length = end - start + 1

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
        "Cache-Control": "private, no-store",
    }
    status_code = status.HTTP_200_OK
    if is_partial:
        status_code = status.HTTP_206_PARTIAL_CONTENT
        headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"

    return StreamingResponse(
        source.stream_range(mf["source_ref"], start, end),
        status_code=status_code,
        media_type=mf["mime_type"] or "video/x-matroska",
        headers=headers,
    )


@router.post("/progress")
async def save_progress(
    body: ProgressRequest,
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
):
    await db.conn.execute(
        """
        INSERT INTO watch_progress (user_id, tmdb_id, season_num, episode_num, position_ms, duration_ms, completed, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))
        ON CONFLICT(user_id, tmdb_id, season_num, episode_num) DO UPDATE SET
            position_ms = excluded.position_ms,
            duration_ms = excluded.duration_ms,
            completed = excluded.completed,
            updated_at = datetime('now');
        """,
        (
            auth.user_id,
            body.tmdb_id,
            body.season_num,
            body.episode_num,
            body.position_ms,
            body.duration_ms,
            1 if body.completed else 0,
        ),
    )
    await db.conn.commit()
    return {"status": "saved"}
