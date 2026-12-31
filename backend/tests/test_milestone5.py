"""Milestone 5 backend tests: TV QR code login (allow_tv enforcement), self-updater releases, and CORS."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.main import create_app


@pytest_asyncio.fixture
async def m5_client(tmp_path: Path):
    settings = Settings(
        db_path=str(tmp_path / "kirxtv_m5.db"),
        jwt_secret="test-jwt-secret-32-chars-minimum-len",
        stream_hmac_secret="test-hmac-secret-32-chars-minimum-len",
        cors_origins="https://kirxtv.example.com",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.mark.asyncio
async def test_tv_qr_login_and_in_app_updater(m5_client: httpx.AsyncClient):
    # Register admin + mobile user + pro_family user
    r_adm = await m5_client.post(
        "/api/auth/register",
        json={"email": "admin@kirx.tv", "password": "Password123!", "device_id": "adm-1"},
    )
    adm_h = {"Authorization": f"Bearer {r_adm.json()['access_token']}"}

    r_mob = await m5_client.post(
        "/api/auth/register",
        json={"email": "mob@kirx.tv", "password": "Password123!", "device_id": "mob-1"},
    )
    mob_id = r_mob.json()["user"]["id"]
    mob_h = {"Authorization": f"Bearer {r_mob.json()['access_token']}"}

    # Grant mobile-only plan (allow_tv == False)
    await m5_client.post(
        "/api/admin/subscriptions/grant",
        headers=adm_h,
        json={"user_id": mob_id, "plan_code": "mobile", "duration_days": 30},
    )

    # 1. TV requests 6-digit code + poll_secret
    r_code = await m5_client.post(
        "/api/auth/tv-code",
        json={"device_id": "firetv-livingroom", "device_name": "Fire TV 4K"},
    )
    assert r_code.status_code == 200
    code = r_code.json()["code"]
    poll_secret = r_code.json()["poll_secret"]
    assert len(code) == 6
    assert len(poll_secret) >= 16
    assert r_code.json()["qr_payload"] == f"kirxtv://tv-login?code={code}"

    # Wrong poll_secret -> 403
    r_wrong = await m5_client.get(
        f"/api/auth/tv-code/{code}/poll", params={"poll_secret": "wrong-secret-value-12345"}
    )
    assert r_wrong.status_code == 403

    # Poll before approval -> pending
    r_poll1 = await m5_client.get(
        f"/api/auth/tv-code/{code}/poll", params={"poll_secret": poll_secret}
    )
    assert r_poll1.json()["status"] == "pending"

    # Mobile-only user attempting to approve TV -> 403 PLAN_DEVICE_NOT_ALLOWED
    r_deny = await m5_client.post(
        "/api/auth/tv-code/approve", headers=mob_h, json={"code": code}
    )
    assert r_deny.status_code == 403
    assert r_deny.json()["detail"] == "PLAN_DEVICE_NOT_ALLOWED"

    # Upgrade user to pro_family (allow_tv == True) -> approval succeeds!
    await m5_client.post(
        "/api/admin/subscriptions/grant",
        headers=adm_h,
        json={"user_id": mob_id, "plan_code": "pro_family", "duration_days": 30},
    )
    r_ok = await m5_client.post(
        "/api/auth/tv-code/approve", headers=mob_h, json={"code": code}
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["status"] == "approved"

    # TV polls with valid poll_secret -> receives TV session tokens
    r_poll2 = await m5_client.get(
        f"/api/auth/tv-code/{code}/poll", params={"poll_secret": poll_secret}
    )
    assert r_poll2.status_code == 200
    assert r_poll2.json()["status"] == "approved"
    assert "access_token" in r_poll2.json()

    # 2. In-app self-updater release check
    sha = "a" * 64
    r_rel = await m5_client.post(
        "/api/admin/releases",
        headers=adm_h,
        json={
            "platform": "android_tv",
            "version_code": 2,
            "version_name": "1.1.0",
            "apk_url": "https://kirxtv.example.com/releases/kirxtv-tv-1.1.0.apk",
            "sha256": sha,
            "min_supported_code": 2,
            "changelog": "D-pad improvements",
        },
    )
    assert r_rel.status_code == 200

    r_upd = await m5_client.get(
        "/api/updates", params={"platform": "android_tv", "current_version_code": 1}
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["update_available"] is True
    assert r_upd.json()["force_update"] is True
    assert r_upd.json()["latest"]["sha256"] == sha
