"""Milestone 4 backend tests: Ed25519 offline licenses, expiry cap, and sync-time."""

from __future__ import annotations

import time
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.main import create_app
from app.security.offline_licenses import OfflineLicenseSigner


@pytest_asyncio.fixture
async def m4_client(tmp_path: Path):
    settings = Settings(
        db_path=str(tmp_path / "kirxtv_m4.db"),
        jwt_secret="test-jwt-secret-32-chars-minimum-len",
        stream_hmac_secret="test-hmac-secret-32-chars-minimum-len",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.mark.asyncio
async def test_ed25519_offline_license_and_sync_time(m4_client: httpx.AsyncClient):
    # Register admin + user
    r_adm = await m4_client.post(
        "/api/auth/register",
        json={"email": "admin@kirx.test", "password": "Password123!", "device_id": "adm-1"},
    )
    adm_h = {"Authorization": f"Bearer {r_adm.json()['access_token']}"}

    r_u = await m4_client.post(
        "/api/auth/register",
        json={"email": "u@kirx.test", "password": "Password123!", "device_id": "phone-m4"},
    )
    uid = r_u.json()["user"]["id"]
    u_h = {"Authorization": f"Bearer {r_u.json()['access_token']}"}

    # Index a sample file
    idx = await m4_client.post(
        "/api/admin/index/item",
        headers=adm_h,
        json={
            "source_type": "local",
            "source_ref": "Test.2025.1080p.mkv",
            "file_unique_id": "uniq-m4-1",
            "file_name": "Test.2025.1080p.mkv",
            "file_size": 2048,
            "tmdb_id_override": 555001,
        },
    )
    mf_id = idx.json()["media_file_id"]

    # Free user rejected for offline license
    r_free = await m4_client.post(
        "/api/downloads/license", headers=u_h, json={"media_file_id": mf_id}
    )
    assert r_free.status_code == 403

    # Grant 30-day mobile plan (downloads allowed)
    await m4_client.post(
        "/api/admin/subscriptions/grant",
        headers=adm_h,
        json={"user_id": uid, "plan_code": "mobile", "duration_days": 30},
    )

    # Issue Ed25519 offline license
    r_lic = await m4_client.post(
        "/api/downloads/license", headers=u_h, json={"media_file_id": mf_id}
    )
    assert r_lic.status_code == 200
    data = r_lic.json()

    # Verify Ed25519 signature offline using returned public key
    verified = OfflineLicenseSigner.verify_license(
        data["public_key_b64"], data["license_payload_b64"], data["signature_b64"]
    )
    assert verified["media_file_id"] == mf_id
    assert verified["device_id"] == "phone-m4"
    assert verified["max_offline_hours"] == 48
    # Expiry must be capped to <= now + 7 days (even though plan is 30 days)
    assert verified["expires_at"] <= int(time.time()) + (7 * 86400) + 10

    # Sync-time endpoint returns authoritative server epoch
    r_time = await m4_client.post("/api/downloads/sync-time", headers=u_h)
    assert r_time.status_code == 200
    assert abs(r_time.json()["server_time"] - int(time.time())) < 10
