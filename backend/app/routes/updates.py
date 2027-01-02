"""In-app self-updater, multi-platform release listing, and direct binary downloads."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse

from app.db.database import Database
from app.deps import get_db

router = APIRouter(tags=["updates"])

PLATFORMS = ("android_mobile", "android_tv", "desktop")


async def _latest_for_platform(db: Database, platform: str) -> Optional[Dict[str, Any]]:
    cur = await db.conn.execute(
        """
        SELECT version_code, version_name, apk_url, sha256, file_size_bytes,
               min_supported_code, changelog, created_at
        FROM app_releases
        WHERE platform = ?
        ORDER BY version_code DESC, id DESC
        LIMIT 1;
        """,
        (platform,),
    )
    row = await cur.fetchone()
    return dict(row) if row is not None else None


@router.get("/api/updates")
async def check_updates(
    platform: Literal["android_mobile", "android_tv", "desktop"] = Query(...),
    current_version_code: int = Query(default=0, ge=0),
    db: Database = Depends(get_db),
):
    latest = await _latest_for_platform(db, platform)
    if latest is None:
        return {"update_available": False, "force_update": False, "latest": None}

    return {
        "update_available": int(latest["version_code"]) > current_version_code,
        "force_update": current_version_code > 0 and current_version_code < int(latest["min_supported_code"]),
        "latest": latest,
    }


@router.get("/api/updates/all")
async def list_all_latest_updates(db: Database = Depends(get_db)):
    """Return latest release metadata for all 3 platforms (for tv.kirxt.xyz landing page)."""
    result: Dict[str, Optional[Dict[str, Any]]] = {}
    for plat in PLATFORMS:
        result[plat] = await _latest_for_platform(db, plat)
    return {"releases": result}


@router.get("/downloads/{platform}/{filename}")
async def download_release_binary(
    platform: Literal["android_mobile", "android_tv", "desktop"],
    filename: str,
    request: Request,
):
    """Serve uploaded release binary safely from releases_dir/{platform}/{filename}."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")

    base_dir = Path(request.app.state.settings.releases_dir).resolve()
    target = (base_dir / platform / filename).resolve()
    if not str(target).startswith(str(base_dir)) or not target.is_file():
        raise HTTPException(status_code=404, detail="Release binary not found")

    media_type = (
        "application/vnd.android.package-archive"
        if filename.lower().endswith(".apk")
        else "application/octet-stream"
    )
    return FileResponse(path=str(target), media_type=media_type, filename=filename)


@router.get("/android")
async def redirect_latest_android(db: Database = Depends(get_db)):
    latest = await _latest_for_platform(db, "android_mobile")
    if latest is None:
        raise HTTPException(status_code=404, detail="No Android Mobile release published yet")
    return RedirectResponse(url=latest["apk_url"], status_code=302)


@router.get("/tv")
async def redirect_latest_tv(db: Database = Depends(get_db)):
    latest = await _latest_for_platform(db, "android_tv")
    if latest is None:
        raise HTTPException(status_code=404, detail="No Android TV release published yet")
    return RedirectResponse(url=latest["apk_url"], status_code=302)


@router.get("/pc")
async def redirect_latest_pc(db: Database = Depends(get_db)):
    latest = await _latest_for_platform(db, "desktop")
    if latest is None:
        raise HTTPException(status_code=404, detail="No Windows PC release published yet")
    return RedirectResponse(url=latest["apk_url"], status_code=302)
