"""In-app self-updater, multi-platform release listing, and direct binary downloads."""

from __future__ import annotations

import hashlib
import hmac
from pathlib import Path
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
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


async def save_release_upload(
    *,
    db: Database,
    releases_dir: str,
    platform: str,
    version_code: int,
    version_name: str,
    min_supported_code: Optional[int],
    changelog: str,
    file: UploadFile,
) -> Dict[str, Any]:
    raw_name = Path(file.filename or f"kirxtv-{platform}-{version_name}.bin").name
    safe_name = "".join(c for c in raw_name if c.isalnum() or c in "._-")
    if not safe_name:
        safe_name = f"kirxtv-{platform}-v{version_name}.bin"

    base_dir = Path(releases_dir).resolve() / platform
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


@router.post("/api/ci/releases/upload")
async def ci_upload_release(
    request: Request,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    platform: Literal["android_mobile", "android_tv", "desktop"] = Form(...),
    version_code: int = Form(..., gt=0),
    version_name: str = Form(..., min_length=1, max_length=32),
    min_supported_code: Optional[int] = Form(default=None),
    changelog: str = Form(default=""),
    file: UploadFile = File(...),
    db: Database = Depends(get_db),
):
    """GitHub Actions CI release uploader protected by CI_RELEASE_SECRET."""
    secret = request.app.state.settings.ci_release_secret.strip()
    if not secret:
        raise HTTPException(status_code=503, detail="CI_RELEASE_SECRET is not configured")

    provided = ""
    if authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()

    if not provided or not hmac.compare_digest(provided, secret):
        raise HTTPException(status_code=401, detail="Invalid CI release secret")

    return await save_release_upload(
        db=db,
        releases_dir=request.app.state.settings.releases_dir,
        platform=platform,
        version_code=version_code,
        version_name=version_name,
        min_supported_code=min_supported_code,
        changelog=changelog,
        file=file,
    )
