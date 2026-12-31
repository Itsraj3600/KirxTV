"""Unit tests verifying all 5 AI Studio audit fixes before Milestone 3."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio

from app.billing.imap_verifier import (
    ParsedPaymentEmail,
    match_and_verify_payment,
    parse_payment_email,
)
from app.config import Settings
from app.main import create_app
from app.media.telegram_source import TelegramByteStreamer
from app.notifications.admin_bot import AdminTelegramBot


def test_imap_upi_security_allowlist_spf_dkim_and_html_fallback():
    # 1. Attacker Gmail pretending to be UPI alert -> MUST be rejected
    spoof_gmail = (
        b"From: attacker@gmail.com\r\n"
        b"Authentication-Results: mx.google.com; spf=pass dkim=pass\r\n"
        b"Subject: UPI Credit Alert\r\n\r\n"
        b"Your A/c is credited by INR 149.17 via UPI Ref 412345678901."
    )
    assert parse_payment_email(spoof_gmail) is None

    # 2. Allowlisted bank sender WITHOUT spf=pass & dkim=pass -> MUST be rejected
    no_dkim = (
        b"From: alerts@sbi.co.in\r\n"
        b"Authentication-Results: mx.google.com; spf=pass dkim=fail\r\n"
        b"Subject: UPI Credit Alert\r\n\r\n"
        b"Your A/c is credited by INR 149.17 via UPI Ref 412345678901."
    )
    assert parse_payment_email(no_dkim) is None

    # 3. HTML-only email from allowlisted bank with spf=pass + dkim=pass -> MUST parse
    html_only = (
        b"From: alerts@sbi.co.in\r\n"
        b"Authentication-Results: mx.google.com; spf=pass dkim=pass\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n"
        b"Subject: UPI Alert\r\n\r\n"
        b"<html><body><p>Your A/c is <b>credited</b> by <span>INR 149.17</span> "
        b"via UPI Ref <code>412345678901</code> (KX-7788).</p></body></html>"
    )
    parsed = parse_payment_email(html_only)
    assert parsed is not None
    assert parsed.method == "upi"
    assert parsed.amount_minor == 14917
    assert parsed.utr == "412345678901"
    assert parsed.order_code == "KX-7788"


@pytest.mark.asyncio
async def test_telegram_media_ttl_cache_avoids_repeated_get_messages():
    calls = 0

    class FakeClient:
        async def get_messages(self, chat_id: int, message_id: int):
            nonlocal calls
            calls += 1
            return SimpleNamespace(
                video=SimpleNamespace(file_size=1024, mime_type="video/mp4", file_name="movie.mp4"),
                document=None,
            )

    streamer = TelegramByteStreamer(api_id=1, api_hash="h", bot_tokens=["t"], media_cache_ttl_seconds=600)
    streamer.clients[0] = FakeClient()
    streamer.work_loads[0] = 0

    info1 = await streamer.get_info("-100123:42")
    info2 = await streamer.get_info("-100123:42")
    assert info1.file_size == 1024
    assert info2.file_size == 1024
    assert calls == 1  # Second call served from 10-min TTL cache


@pytest_asyncio.fixture
async def prod_mode_app(tmp_path: Path):
    settings = Settings(
        db_path=str(tmp_path / "kirxtv_audit.db"),
        allow_country_override=False,  # Production default: ignore X-Country-Code
        jwt_secret="test-jwt-secret-32-chars-minimum-len",
        stream_hmac_secret="test-hmac-secret-32-chars-minimum-len",
        admin_bot_token="fake-token",
        admin_chat_id="999888",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield app, client


@pytest.mark.asyncio
async def test_country_override_blocked_utr_amount_check_admin_cb_and_m3_endpoints(prod_mode_app):
    app, client = prod_mode_app

    # 1. X-Country-Code spoof MUST be ignored when allow_country_override=False
    r_plans = await client.get("/api/plans", headers={"X-Country-Code": "IN"})
    assert r_plans.status_code == 200
    assert r_plans.json()["country_code"] == "DEFAULT"
    assert r_plans.json()["plans"][0]["currency"] == "USD"

    # Register user
    r_reg = await client.post(
        "/api/auth/register",
        json={"email": "tester@example.com", "password": "Password123!", "device_id": "dev-1"},
    )
    headers = {"Authorization": f"Bearer {r_reg.json()['access_token']}"}

    # 2. UTR matcher MUST reject mismatched amount
    r_ord = await client.post(
        "/api/orders",
        headers=headers,
        json={"plan_code": "mobile", "method": "upi"},
    )
    order_code = r_ord.json()["order_code"]
    unique_minor = r_ord.json()["unique_amount_minor"]
    await client.post(
        f"/api/orders/{order_code}/submit-ref",
        headers=headers,
        json={"utr_or_ref": "999888777666"},
    )
    wrong_amt = ParsedPaymentEmail(
        method="upi",
        currency=r_ord.json()["currency"],
        amount_minor=unique_minor - 100,  # Underpaid!
        utr="999888777666",
    )
    assert await match_and_verify_payment(app.state.db, app.state.billing, wrong_amt) is None

    # 3. Admin Telegram Bot callback_query strictly verifies sender == ADMIN_CHAT_ID
    bot = AdminTelegramBot(bot_token="", chat_id="999888", billing=app.state.billing)
    unauth = await bot.handle_callback_query(
        {"id": "cb1", "from": {"id": 111111}, "data": f"approve:{order_code}"}
    )
    assert unauth["status"] == "unauthorized"

    auth_ok = await bot.handle_callback_query(
        {"id": "cb2", "from": {"id": 999888}, "data": f"approve:{order_code}"}
    )
    assert auth_ok["status"] == "verified"

    # 4. POST /api/onboarding/taste + for_you rail in GET /api/home
    r_taste = await client.post(
        "/api/onboarding/taste",
        headers=headers,
        json={"preferred_languages": ["Hindi", "English"], "preferred_genres": ["Sci-Fi"]},
    )
    assert r_taste.status_code == 200
    r_home = await client.get("/api/home", headers=headers)
    assert r_home.status_code == 200
    assert "for_you" in r_home.json()

    # 5. GET /api/requests/tmdb-search?q=
    r_tmdb = await client.get("/api/requests/tmdb-search", params={"q": "Dune"}, headers=headers)
    assert r_tmdb.status_code == 200
    assert "results" in r_tmdb.json()
