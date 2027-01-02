"""Unit tests for self-hosted binary distribution, /api/updates/all, /android, /tv, /pc, and forced updates."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.main import create_app


@pytest_asyncio.fixture
async def dist_client(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        app_env="development",
        db_path=str(tmp_path / "kirxtv_dist.db"),
        releases_dir=str(tmp_path / "releases"),
        jwt_secret="test-jwt-secret-32-chars-minimum-len",
        stream_hmac_secret="test-hmac-secret-32-chars-minimum-len",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.mark.asyncio
async def test_release_upload_updates_all_and_short_redirects(dist_client: httpx.AsyncClient):
    r_adm = await dist_client.post(
        "/api/auth/register",
        json={"email": "admin@kirxtv.test", "password": "Password123!", "device_id": "adm-1"},
    )
    adm_h = {"Authorization": f"Bearer {r_adm.json()['access_token']}"}

    apk_bytes = b"PK\x03\x04fake-kirxtv-apk-payload"
    expected_sha = hashlib.sha256(apk_bytes).hexdigest()

    # 1. Upload Android TV APK via multipart form
    r_up = await dist_client.post(
        "/api/admin/releases/upload",
        headers=adm_h,
        data={
            "platform": "android_tv",
            "version_code": "3",
            "version_name": "1.2.0",
            "changelog": "Forced TV update test",
        },
        files={"file": ("KirxTV-TV-v1.2.0.apk", apk_bytes, "application/vnd.android.package-archive")},
    )
    assert r_up.status_code == 200
    up_data = r_up.json()
    assert up_data["sha256"] == expected_sha
    assert up_data["file_size_bytes"] == len(apk_bytes)
    assert up_data["min_supported_code"] == 3  # Forced by default
    assert up_data["apk_url"] == "/downloads/android_tv/KirxTV-TV-v1.2.0.apk"

    # 2. GET /api/updates/all returns all 3 platform slots
    r_all = await dist_client.get("/api/updates/all")
    assert r_all.status_code == 200
    rels = r_all.json()["releases"]
    assert rels["android_tv"]["version_name"] == "1.2.0"
    assert rels["android_mobile"] is None
    assert rels["desktop"] is None

    # 3. Forced update check for older client (version_code=2 < min_supported_code=3)
    r_chk = await dist_client.get(
        "/api/updates", params={"platform": "android_tv", "current_version_code": 2}
    )
    assert r_chk.json()["update_available"] is True
    assert r_chk.json()["force_update"] is True

    # 4. Short redirect /tv -> /downloads/android_tv/KirxTV-TV-v1.2.0.apk -> serves exact bytes
    r_redir = await dist_client.get("/tv", follow_redirects=False)
    assert r_redir.status_code == 302
    assert r_redir.headers["location"] == "/downloads/android_tv/KirxTV-TV-v1.2.0.apk"

    r_bin = await dist_client.get(r_redir.headers["location"])
    assert r_bin.status_code == 200
    assert r_bin.content == apk_bytes
