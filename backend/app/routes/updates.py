"""In-app self-updater endpoint: GET /api/updates?platform=android_mobile|android_tv|desktop."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.db.database import Database
from app.deps import get_db

router = APIRouter(prefix="/api", tags=["updates"])


@router.get("/updates")
async def check_updates(
    platform: Literal["android_mobile", "android_tv", "desktop"] = Query(...),
    current_version_code: int = Query(default=0, ge=0),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute(
        """
        SELECT version_code, version_name, apk_url, sha256, min_supported_code, changelog, created_at
        FROM app_releases
        WHERE platform = ?
        ORDER BY version_code DESC
        LIMIT 1;
        """,
        (platform,),
    )
    row = await cur.fetchone()
    if row is None:
        return {"update_available": False, "force_update": False, "latest": None}

    latest = dict(row)
    return {
        "update_available": int(latest["version_code"]) > current_version_code,
        "force_update": current_version_code > 0 and current_version_code < int(latest["min_supported_code"]),
        "latest": latest,
    }
