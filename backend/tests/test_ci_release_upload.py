"""Tests for POST /api/ci/releases/upload authentication, platform isolation, and /android redirect."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.main import create_app


@pytest_asyncio.fixture
async def ci_client(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        app_env="development",
        db_path=str(tmp_path / "kirxtv_ci.db"),
        releases_dir=str(tmp_path / "releases"),
        ci_release_secret="super-secret-ci-token-64-chars-long-value",
        jwt_secret="test-jwt-secret-32-chars-minimum-len",
        stream_hmac_secret="test-hmac-secret-32-chars-minimum-len",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.mark.asyncio
async def test_ci_release_upload_auth_isolation_and_redirect(ci_client: httpx.AsyncClient):
    apk_bytes = b"PK\x03\x04kirxtv-mobile-v1.1.0"
    expected_sha = hashlib.sha256(apk_bytes).hexdigest()

    # 1. Missing or wrong CI_RELEASE_SECRET -> 401
    r_unauth = await ci_client.post(
        "/api/ci/releases/upload",
        headers={"Authorization": "Bearer wrong-token"},
        data={"platform": "android_mobile", "version_code": "2", "version_name": "1.1.0"},
        files={"file": ("KirxTV-Mobile-v1.1.0.apk", apk_bytes, "application/vnd.android.package-archive")},
    )
    assert r_unauth.status_code == 401

    # 2. Valid CI_RELEASE_SECRET -> 200 and ONLY android_mobile is updated
    r_ok = await ci_client.post(
        "/api/ci/releases/upload",
        headers={"Authorization": "Bearer super-secret-ci-token-64-chars-long-value"},
        data={
            "platform": "android_mobile",
            "version_code": "2",
            "version_name": "1.1.0",
            "min_supported_code": "2",
            "changelog": "Mobile only update",
        },
        files={"file": ("KirxTV-Mobile-v1.1.0.apk", apk_bytes, "application/vnd.android.package-archive")},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["sha256"] == expected_sha

    r_all = await ci_client.get("/api/updates/all")
    rels = r_all.json()["releases"]
    assert rels["android_mobile"]["version_name"] == "1.1.0"
    assert rels["android_mobile"]["version_code"] == 2
    assert rels["android_tv"] is None
    assert rels["desktop"] is None

    # 3. /android redirects to the newly uploaded APK
    r_redir = await ci_client.get("/android", follow_redirects=False)
    assert r_redir.status_code == 302
    assert r_redir.headers["location"] == "/downloads/android_mobile/KirxTV-Mobile-v1.1.0.apk"
