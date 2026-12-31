"""Billing, config/campaigns, trials, promos, orders, and voucher redemption endpoints."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.billing.geoip import GeoIPResolver
from app.billing.service import BillingService
from app.db.database import Database
from app.deps import AuthContext, get_db, require_auth
from app.notifications.admin_bot import AdminTelegramBot

router = APIRouter(prefix="/api", tags=["billing"])


def _get_billing(request: Request) -> BillingService:
    return request.app.state.billing


def _get_geoip(request: Request) -> GeoIPResolver:
    return request.app.state.geoip


def _get_admin_bot(request: Request) -> AdminTelegramBot:
    return request.app.state.admin_bot


class TrialActivateRequest(BaseModel):
    device_attestation_hash: str = Field(min_length=8, max_length=256)


class PromoValidateRequest(BaseModel):
    code: str = Field(min_length=2, max_length=64)
    plan_code: Literal["mobile", "pro_family"]


class CreateOrderRequest(BaseModel):
    plan_code: Literal["mobile", "pro_family"]
    method: Literal["interac", "upi"]
    promo_code: Optional[str] = Field(default=None, max_length=64)


class SubmitRefRequest(BaseModel):
    utr_or_ref: str = Field(min_length=4, max_length=128)


class RedeemVoucherRequest(BaseModel):
    code: str = Field(min_length=4, max_length=64)


def _resolve_country(
    request: Request,
    geoip: GeoIPResolver,
    x_country_override: Optional[str],
) -> str:
    ip = request.client.host if request.client else None
    hint = x_country_override if request.app.state.settings.allow_country_override else None
    return geoip.resolve_country(ip, hint=hint)


@router.get("/config")
async def get_app_config(
    request: Request,
    x_country_override: Optional[str] = Header(default=None, alias="X-Country-Code"),
    db: Database = Depends(get_db),
    geoip: GeoIPResolver = Depends(_get_geoip),
):
    country = _resolve_country(request, geoip, x_country_override)

    cur = await db.conn.execute(
        """
        SELECT c.id, c.title, c.subtitle, c.banner_image_url, c.priority,
               p.code AS promo_code
        FROM campaigns c
        LEFT JOIN promo_codes p ON p.id = c.promo_code_id
        WHERE c.is_active = 1
          AND (c.country_code IS NULL OR UPPER(c.country_code) = ?)
          AND (c.starts_at IS NULL OR c.starts_at <= datetime('now'))
          AND (c.ends_at IS NULL OR c.ends_at >= datetime('now'))
        ORDER BY c.priority DESC, c.id DESC;
        """,
        (country,),
    )
    campaigns = [dict(r) for r in await cur.fetchall()]
    return {
        "country_code": country,
        "campaigns": campaigns,
        "features": {
            "interac_enabled": country == "CA",
            "upi_enabled": country == "IN",
            "vouchers_enabled": True,
        },
    }


@router.get("/plans")
async def list_plans(
    request: Request,
    x_country_override: Optional[str] = Header(default=None, alias="X-Country-Code"),
    billing: BillingService = Depends(_get_billing),
    geoip: GeoIPResolver = Depends(_get_geoip),
):
    country = _resolve_country(request, geoip, x_country_override)
    plans = await billing.list_plans_for_country(country)
    return {"country_code": country, "plans": plans}


@router.post("/trials/activate")
async def activate_trial(
    body: TrialActivateRequest,
    auth: AuthContext = Depends(require_auth),
    billing: BillingService = Depends(_get_billing),
):
    return await billing.activate_trial(auth.user_id, body.device_attestation_hash)


@router.post("/promos/validate")
async def validate_promo(
    body: PromoValidateRequest,
    request: Request,
    x_country_override: Optional[str] = Header(default=None, alias="X-Country-Code"),
    auth: AuthContext = Depends(require_auth),
    billing: BillingService = Depends(_get_billing),
    geoip: GeoIPResolver = Depends(_get_geoip),
):
    country = _resolve_country(request, geoip, x_country_override)
    plans = await billing.list_plans_for_country(country)
    selected = next((p for p in plans if p["code"] == body.plan_code), None)
    if selected is None:
        raise HTTPException(status_code=404, detail="Plan not found")

    res = await billing.validate_promo(
        code=body.code,
        user_id=auth.user_id,
        plan_code=body.plan_code,
        country_code=selected["country_code"],
        base_amount_minor=selected["amount_minor"],
    )
    return {
        "valid": True,
        "code": res.code,
        "currency": selected["currency"],
        "base_amount_minor": selected["amount_minor"],
        "discount_minor": res.discount_minor,
        "final_amount_minor": res.final_amount_minor,
    }


@router.post("/orders")
async def create_order(
    body: CreateOrderRequest,
    request: Request,
    x_country_override: Optional[str] = Header(default=None, alias="X-Country-Code"),
    auth: AuthContext = Depends(require_auth),
    billing: BillingService = Depends(_get_billing),
    geoip: GeoIPResolver = Depends(_get_geoip),
):
    country = _resolve_country(request, geoip, x_country_override)
    return await billing.create_order(
        user_id=auth.user_id,
        plan_code=body.plan_code,
        country_code=country,
        method=body.method,
        promo_code=body.promo_code,
    )


@router.post("/orders/{order_code}/submit-ref")
async def submit_order_ref(
    order_code: str,
    body: SubmitRefRequest,
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
    admin_bot: AdminTelegramBot = Depends(_get_admin_bot),
):
    cur = await db.conn.execute(
        "SELECT id, unique_amount_minor, currency, status FROM orders WHERE order_code = ? AND user_id = ?;",
        (order_code, auth.user_id),
    )
    order = await cur.fetchone()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order["status"] != "pending":
        raise HTTPException(status_code=409, detail=f"Order is already {order['status']}")

    await db.conn.execute(
        "UPDATE orders SET utr_or_ref = ? WHERE id = ?;",
        (body.utr_or_ref.strip(), order["id"]),
    )
    await db.conn.commit()
    await admin_bot.notify_manual_order(
        order_code=order_code,
        amount_display=f"{order['unique_amount_minor'] / 100:.2f}",
        currency=order["currency"],
        ref=body.utr_or_ref.strip(),
    )
    return {"status": "ref_submitted", "order_code": order_code}


@router.get("/orders/{order_code}/status")
async def order_status(
    order_code: str,
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute(
        """
        SELECT order_code, status, currency, unique_amount_minor, expires_at, verified_at
        FROM orders
        WHERE order_code = ? AND user_id = ?;
        """,
        (order_code, auth.user_id),
    )
    row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return dict(row)


@router.post("/vouchers/redeem")
async def redeem_voucher(
    body: RedeemVoucherRequest,
    auth: AuthContext = Depends(require_auth),
    billing: BillingService = Depends(_get_billing),
):
    return await billing.redeem_voucher(auth.user_id, body.code)
