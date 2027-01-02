"""Milestone 2 tests: country pricing, trials, promos, unique-cent/paise orders, IMAP verifier, vouchers, requests."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.billing.imap_verifier import match_and_verify_payment, parse_payment_email
from app.config import Settings
from app.main import create_app


@pytest_asyncio.fixture
async def m2_app(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        app_env="development",
        db_path=str(tmp_path / "kirxtv_m2.db"),
        allow_country_override=True,
        jwt_secret="test-jwt-secret-32-chars-minimum-len",
        stream_hmac_secret="test-hmac-secret-32-chars-minimum-len",
        canada_interac_email="pay@kirxtv.test",
        india_upi_vpa="kirxtv@oksbi",
        india_upi_payee_name="KirxTV",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield app, client


@pytest.mark.asyncio
async def test_billing_trials_promos_orders_imap_and_requests(m2_app):
    app, client = m2_app

    # 1. Register admin + two users
    r_admin = await client.post(
        "/api/auth/register",
        json={"email": "admin@kirxtv.test", "password": "Password123!", "device_id": "adm-1"},
    )
    admin_h = {"Authorization": f"Bearer {r_admin.json()['access_token']}"}

    r_u1 = await client.post(
        "/api/auth/register",
        json={"email": "ca.user@example.com", "password": "Password123!", "device_id": "ca-dev-1"},
    )
    u1_h = {"Authorization": f"Bearer {r_u1.json()['access_token']}"}

    r_u2 = await client.post(
        "/api/auth/register",
        json={"email": "in.user@example.com", "password": "Password123!", "device_id": "in-dev-1"},
    )
    u2_h = {"Authorization": f"Bearer {r_u2.json()['access_token']}"}

    # 2. Country pricing (CA -> CAD, IN -> INR)
    r_plans_ca = await client.get("/api/plans", headers={"X-Country-Code": "CA"})
    assert r_plans_ca.status_code == 200
    assert r_plans_ca.json()["plans"][0]["currency"] == "CAD"

    r_plans_in = await client.get("/api/plans", headers={"X-Country-Code": "IN"})
    assert r_plans_in.json()["plans"][0]["currency"] == "INR"

    # 3. Free trial guard (1st time succeeds, 2nd time or same device hash rejected)
    r_t1 = await client.post(
        "/api/trials/activate",
        headers=u1_h,
        json={"device_attestation_hash": "attest-device-xyz-001"},
    )
    assert r_t1.status_code == 200
    assert r_t1.json()["status"] == "trial_activated"

    # Same user retry -> 409
    r_t1_again = await client.post(
        "/api/trials/activate",
        headers=u1_h,
        json={"device_attestation_hash": "attest-device-xyz-999"},
    )
    assert r_t1_again.status_code == 409

    # Different user on SAME device attestation hash -> 409
    r_t2_same_dev = await client.post(
        "/api/trials/activate",
        headers=u2_h,
        json={"device_attestation_hash": "attest-device-xyz-001"},
    )
    assert r_t2_same_dev.status_code == 409

    # 4. Promo codes + expired promo rejection
    r_promo = await client.post(
        "/api/admin/promos",
        headers=admin_h,
        json={"code": "DIWALI20", "discount_type": "percent", "discount_value": 20, "country_code": "IN"},
    )
    assert r_promo.status_code == 200

    r_bad_promo = await client.post(
        "/api/promos/validate",
        headers={**u1_h, "X-Country-Code": "CA"},
        json={"code": "DIWALI20", "plan_code": "mobile"},
    )
    assert r_bad_promo.status_code == 400
    assert r_bad_promo.json()["detail"] == "PROMO_NOT_VALID_FOR_COUNTRY"

    # 5. Create CA Interac order (unique cents) + auto-verify via Interac IMAP email
    r_ord_ca = await client.post(
        "/api/orders",
        headers={**u1_h, "X-Country-Code": "CA"},
        json={"plan_code": "mobile", "method": "interac"},
    )
    assert r_ord_ca.status_code == 200
    ord_ca = r_ord_ca.json()
    assert ord_ca["currency"] == "CAD"
    assert ord_ca["unique_amount_minor"] == 501  # $5.00 + $0.01 unique cent
    assert ord_ca["interac"]["email"] == "pay@kirxtv.test"

    # Spoofed Interac email without SPF/DKIM pass MUST be rejected
    spoof_email = (
        f"From: notify@payments.interac.ca\r\n"
        f"Authentication-Results: mx.google.com; spf=fail dkim=fail\r\n"
        f"Subject: Interac e-Transfer\r\n\r\n"
        f"You received $5.01 with memo {ord_ca['order_code']}"
    ).encode("utf-8")
    assert parse_payment_email(spoof_email) is None

    # Legitimate Interac email with SPF+DKIM pass auto-activates subscription
    valid_interac = (
        f"From: notify@payments.interac.ca\r\n"
        f"Authentication-Results: mx.google.com; spf=pass dkim=pass\r\n"
        f"Subject: INTERAC e-Transfer: You received $5.01\r\n\r\n"
        f"Amount: $5.01 CAD\nMessage: {ord_ca['order_code']}\n"
    ).encode("utf-8")
    parsed_ca = parse_payment_email(valid_interac)
    assert parsed_ca is not None
    verified = await match_and_verify_payment(app.state.db, app.state.billing, parsed_ca)
    assert verified is not None
    assert verified["status"] == "verified"

    r_status = await client.get(f"/api/orders/{ord_ca['order_code']}/status", headers=u1_h)
    assert r_status.json()["status"] == "verified"

    # 6. Create IN UPI order with DIWALI20 promo -> generates Dynamic UPI URI + unique paise
    r_ord_in = await client.post(
        "/api/orders",
        headers={**u2_h, "X-Country-Code": "IN"},
        json={"plan_code": "mobile", "method": "upi", "promo_code": "DIWALI20"},
    )
    assert r_ord_in.status_code == 200
    ord_in = r_ord_in.json()
    assert ord_in["currency"] == "INR"
    assert ord_in["discount_minor"] == 2980  # 20% of 14900
    assert ord_in["unique_amount_minor"] == 11921  # 119.20 + 0.01 paise
    assert ord_in["upi"]["upi_uri"].startswith("upi://pay?")
    assert "am=119.21" in ord_in["upi"]["upi_uri"]

    # Auto-verify via SBI UPI credit email (allowlisted sender + SPF/DKIM pass)
    upi_email = (
        f"From: alerts@sbi.co.in\r\n"
        f"Authentication-Results: mx.google.com; spf=pass dkim=pass\r\n"
        f"Subject: UPI Credit Alert\r\n\r\n"
        f"Your A/c is credited by INR 119.21 via UPI Ref 412345678901 ({ord_in['order_code']})."
    ).encode("utf-8")
    parsed_in = parse_payment_email(upi_email)
    assert parsed_in is not None
    verified_in = await match_and_verify_payment(app.state.db, app.state.billing, parsed_in)
    assert verified_in["status"] == "verified"

    # 7. Voucher create & redeem (single-use)
    r_v = await client.post(
        "/api/admin/vouchers",
        headers=admin_h,
        json={"plan_code": "pro_family", "duration_days": 30},
    )
    v_code = r_v.json()["code"]
    r_red = await client.post("/api/vouchers/redeem", headers=u2_h, json={"code": v_code})
    assert r_red.status_code == 200
    assert r_red.json()["plan_code"] == "pro_family"
    # Second redeem rejected
    r_red2 = await client.post("/api/vouchers/redeem", headers=u1_h, json={"code": v_code})
    assert r_red2.status_code == 400

    # 8. Movie Request + auto-fulfillment when indexed
    r_req = await client.post(
        "/api/requests",
        headers=u1_h,
        json={"tmdb_id": 693134, "media_type": "movie", "title": "Dune: Part Two", "release_year": 2024},
    )
    assert r_req.status_code == 200
    assert r_req.json()["vote_count"] == 1

    # Index the movie -> request auto-fulfilled
    await client.post(
        "/api/admin/index/item",
        headers=admin_h,
        json={
            "source_type": "local",
            "source_ref": "Dune.Part.Two.2024.1080p.mkv",
            "file_unique_id": "uniq-dune-2",
            "file_name": "Dune.Part.Two.2024.1080p.mkv",
            "file_size": 1024,
            "tmdb_id_override": 693134,
        },
    )
    r_mine = await client.get("/api/requests/mine", headers=u1_h)
    assert r_mine.json()["requests"][0]["status"] == "fulfilled"
