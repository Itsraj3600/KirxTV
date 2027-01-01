"""Production security hardening tests: disabled /docs and sliding-window 429 rate limiting."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.main import create_app


@pytest_asyncio.fixture
async def prod_client(tmp_path: Path):
    settings = Settings(
        app_env="production",
        db_path=str(tmp_path / "kirxtv_prod.db"),
        allow_country_override=True,  # Must be forced False in production
        rate_limit_enabled=True,
        jwt_secret="test-jwt-secret-32-chars-minimum-len",
        stream_hmac_secret="test-hmac-secret-32-chars-minimum-len",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield app, client


@pytest.mark.asyncio
async def test_production_disables_docs_and_enforces_rate_limits(prod_client):
    app, client = prod_client

    # 1. Production mode forces allow_country_override = False and disables Swagger/OpenAPI
    assert app.state.settings.allow_country_override is False
    assert (await client.get("/docs")).status_code == 404
    assert (await client.get("/redoc")).status_code == 404
    assert (await client.get("/openapi.json")).status_code == 404

    # 2. Rate limiting on /api/auth/* (10 req/min -> 11th returns 429)
    for i in range(10):
        r = await client.post(
            "/api/auth/login",
            headers={"X-Forwarded-For": "203.0.113.55"},
            json={"email": "nobody@test.com", "password": "wrong", "device_id": f"dev-{i}"},
        )
        assert r.status_code == 401

    r_limited = await client.post(
        "/api/auth/login",
        headers={"X-Forwarded-For": "203.0.113.55"},
        json={"email": "nobody@test.com", "password": "wrong", "device_id": "d-11"},
    )
    assert r_limited.status_code == 429
    assert r_limited.json()["detail"] == "RATE_LIMIT_EXCEEDED"
