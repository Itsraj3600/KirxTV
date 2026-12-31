"""Milestone 1 end-to-end verification tests for KirxTV Backend."""

from __future__ import annotations

import time
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.main import create_app
from app.metadata.parser import parse_filename


def test_filename_parser_movie_and_tv():
    m = parse_filename("Inception.2010.2160p.UHD.BluRay.x265.Hindi.English.mkv")
    assert m.title == "Inception"
    assert m.media_type == "movie"
    assert m.year == 2010
    assert m.quality == "2160p"
    assert m.codec == "HEVC"
    assert "Hindi" in m.languages and "English" in m.languages

    tv = parse_filename("Breaking.Bad.S02E09.1080p.WEB-DL.H264.English.mkv")
    assert tv.title == "Breaking Bad"
    assert tv.media_type == "tv"
    assert tv.season == 2
    assert tv.episode == 9
    assert tv.quality == "1080p"
    assert tv.codec == "H264"


@pytest_asyncio.fixture
async def client_and_media(tmp_path: Path):
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    sample_bytes = bytes(range(256)) * 4096  # 1 MB deterministic payload
    sample_file = media_dir / "Interstellar.2014.1080p.HEVC.Hindi.English.mkv"
    sample_file.write_bytes(sample_bytes)

    sample_4k = media_dir / "Interstellar.2014.2160p.HEVC.English.mkv"
    sample_4k.write_bytes(sample_bytes)

    db_file = tmp_path / "kirxtv_test.db"
    settings = Settings(
        db_path=str(db_file),
        db_max_page_count=230000,
        jwt_secret="test-jwt-secret-32-chars-minimum-len",
        stream_hmac_secret="test-hmac-secret-32-chars-minimum-len",
        local_media_root=str(media_dir),
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, sample_bytes


@pytest.mark.asyncio
async def test_full_milestone1_flow(client_and_media):
    client, sample_bytes = client_and_media

    # 1. Health check
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    # 2. Register first user (auto-admin) + second user (regular)
    r_admin = await client.post(
        "/api/auth/register",
        json={
            "email": "Admin.User+tag@gmail.com",
            "password": "StrongPassword123!",
            "device_id": "admin-dev-1",
            "device_class": "mobile",
        },
    )
    assert r_admin.status_code == 201
    admin_data = r_admin.json()
    assert admin_data["user"]["role"] == "admin"
    assert admin_data["user"]["email"] == "adminuser@gmail.com"
    admin_headers = {"Authorization": f"Bearer {admin_data['access_token']}"}

    r_user = await client.post(
        "/api/auth/register",
        json={
            "email": "viewer@example.com",
            "password": "ViewerPassword123!",
            "device_id": "phone-1",
            "device_class": "mobile",
        },
    )
    assert r_user.status_code == 201
    user_data = r_user.json()
    user_id = user_data["user"]["id"]
    user_headers = {"Authorization": f"Bearer {user_data['access_token']}"}

    # 3. Verify SQLite WAL + max_page_count=230000 via /api/admin/stats
    r_stats = await client.get("/api/admin/stats", headers=admin_headers)
    assert r_stats.status_code == 200
    db_stats = r_stats.json()["database"]
    assert db_stats["max_page_count"] == 230000
    assert db_stats["journal_mode"].lower() == "wal"

    # 4. Index 1080p + 4K files & verify file_unique_id deduplication
    idx_1080 = await client.post(
        "/api/admin/index/item",
        headers=admin_headers,
        json={
            "source_type": "local",
            "source_ref": "Interstellar.2014.1080p.HEVC.Hindi.English.mkv",
            "file_unique_id": "uniq-interstellar-1080",
            "file_name": "Interstellar.2014.1080p.HEVC.Hindi.English.mkv",
            "file_size": len(sample_bytes),
            "tmdb_id_override": 157336,
        },
    )
    assert idx_1080.status_code == 200
    assert idx_1080.json()["status"] == "indexed"
    file_1080_id = idx_1080.json()["media_file_id"]

    # Duplicate check
    idx_dup = await client.post(
        "/api/admin/index/item",
        headers=admin_headers,
        json={
            "source_type": "local",
            "source_ref": "Interstellar.2014.1080p.HEVC.Hindi.English.mkv",
            "file_unique_id": "uniq-interstellar-1080",
            "file_name": "Interstellar.2014.1080p.HEVC.Hindi.English.mkv",
            "file_size": len(sample_bytes),
            "tmdb_id_override": 157336,
        },
    )
    assert idx_dup.json()["status"] == "duplicate"

    idx_4k = await client.post(
        "/api/admin/index/item",
        headers=admin_headers,
        json={
            "source_type": "local",
            "source_ref": "Interstellar.2014.2160p.HEVC.English.mkv",
            "file_unique_id": "uniq-interstellar-4k",
            "file_name": "Interstellar.2014.2160p.HEVC.English.mkv",
            "file_size": len(sample_bytes),
            "tmdb_id_override": 157336,
        },
    )
    file_4k_id = idx_4k.json()["media_file_id"]

    # 5. FTS5 search speed & filtering
    t0 = time.perf_counter()
    r_search = await client.get("/api/search", params={"q": "Interstel", "lang": "Hindi", "quality": "1080p"})
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert r_search.status_code == 200
    assert r_search.json()["count"] == 1
    assert r_search.json()["results"][0]["tmdb_id"] == 157336
    assert elapsed_ms < 250  # generous CI ceiling; SQLite FTS5 query itself is <5 ms

    # 6. Zero-trust: unsubscribed user gets NO files and 403 on authorize
    r_detail_free = await client.get("/api/titles/157336", headers=user_headers)
    assert r_detail_free.status_code == 200
    assert r_detail_free.json()["can_stream"] is False
    assert r_detail_free.json()["files"] == []

    r_auth_free = await client.post(
        "/api/stream/authorize",
        headers=user_headers,
        json={"media_file_id": file_1080_id},
    )
    assert r_auth_free.status_code == 403
    assert r_auth_free.json()["detail"] == "SUBSCRIPTION_REQUIRED"

    # 7. Grant 'mobile' plan (1 screen, max 1080p)
    r_grant = await client.post(
        "/api/admin/subscriptions/grant",
        headers=admin_headers,
        json={"user_id": user_id, "plan_code": "mobile", "duration_days": 30},
    )
    assert r_grant.status_code == 200

    # Subscribed user now sees files
    r_detail_sub = await client.get("/api/titles/157336", headers=user_headers)
    assert r_detail_sub.json()["can_stream"] is True
    assert len(r_detail_sub.json()["files"]) == 2

    # 4K rejected on 1080p mobile plan
    r_auth_4k = await client.post(
        "/api/stream/authorize",
        headers=user_headers,
        json={"media_file_id": file_4k_id},
    )
    assert r_auth_4k.status_code == 403
    assert "PLAN_RESOLUTION_EXCEEDED" in r_auth_4k.json()["detail"]

    # 1080p authorized -> HTTP 206 Partial Content byte-range seeking
    r_auth_1080 = await client.post(
        "/api/stream/authorize",
        headers=user_headers,
        json={"media_file_id": file_1080_id},
    )
    assert r_auth_1080.status_code == 200
    stream_url = r_auth_1080.json()["stream_url"]

    r_range = await client.get(stream_url, headers={"Range": "bytes=1024-2047"})
    assert r_range.status_code == 206
    assert r_range.headers["content-range"] == f"bytes 1024-2047/{len(sample_bytes)}"
    assert r_range.content == sample_bytes[1024:2048]

    # Tampered token rejected
    r_tamper = await client.get(stream_url + "tamper")
    assert r_tamper.status_code == 403

    # 8. Concurrent screen limit (2nd device on 1-screen mobile plan -> 409)
    r_login_dev2 = await client.post(
        "/api/auth/login",
        json={
            "email": "viewer@example.com",
            "password": "ViewerPassword123!",
            "device_id": "phone-2",
            "device_class": "mobile",
        },
    )
    assert r_login_dev2.status_code == 200
    dev2_headers = {"Authorization": f"Bearer {r_login_dev2.json()['access_token']}"}

    r_auth_dev2 = await client.post(
        "/api/stream/authorize",
        headers=dev2_headers,
        json={"media_file_id": file_1080_id},
    )
    assert r_auth_dev2.status_code == 409
    assert r_auth_dev2.json()["detail"] == "STREAM_LIMIT_REACHED"
