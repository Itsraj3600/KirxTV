"""Core billing service: country pricing, trials, promos, unique-cent/paise orders, vouchers."""

from __future__ import annotations

import secrets
import urllib.parse
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from app.config import Settings
from app.db.database import Database
from app.security.passwords import hash_token


@dataclass(frozen=True)
class PromoResult:
    promo_id: int
    code: str
    discount_minor: int
    final_amount_minor: int


class BillingService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def list_plans_for_country(self, country_code: str) -> List[Dict[str, Any]]:
        cc = country_code if country_code in ("CA", "IN") else "DEFAULT"
        cur = await self.db.conn.execute(
            """
            SELECT p.id, p.code, p.name, p.max_screens, p.max_resolution,
                   p.allow_tv, p.allow_pc, p.allow_external_display,
                   p.allow_downloads, p.duration_days,
                   COALESCE(pp_c.currency, pp_d.currency) AS currency,
                   COALESCE(pp_c.amount_minor, pp_d.amount_minor) AS amount_minor
            FROM plans p
            LEFT JOIN plan_prices pp_c ON pp_c.plan_id = p.id AND pp_c.country_code = ?
            LEFT JOIN plan_prices pp_d ON pp_d.plan_id = p.id AND pp_d.country_code = 'DEFAULT'
            WHERE p.code != 'free'
            ORDER BY p.max_resolution ASC;
            """,
            (cc,),
        )
        plans = []
        for r in await cur.fetchall():
            plans.append(
                {
                    "id": r["id"],
                    "code": r["code"],
                    "name": r["name"],
                    "max_screens": r["max_screens"],
                    "max_resolution": r["max_resolution"],
                    "allow_tv": bool(r["allow_tv"]),
                    "allow_pc": bool(r["allow_pc"]),
                    "allow_external_display": bool(r["allow_external_display"]),
                    "allow_downloads": bool(r["allow_downloads"]),
                    "duration_days": r["duration_days"],
                    "country_code": cc,
                    "currency": r["currency"],
                    "amount_minor": int(r["amount_minor"] or 0),
                }
            )
        return plans

    async def activate_trial(self, user_id: int, device_attestation_hash: str) -> Dict[str, Any]:
        """Enforce one-time free trial across normalized email AND device attestation hash."""
        cur_u = await self.db.conn.execute(
            "SELECT trial_used FROM users WHERE id = ?;", (user_id,)
        )
        u = await cur_u.fetchone()
        if u is None:
            raise HTTPException(status_code=404, detail="User not found")
        if u["trial_used"]:
            raise HTTPException(status_code=409, detail="TRIAL_ALREADY_USED")

        dev_hash = hash_token(device_attestation_hash.strip())
        cur_dev = await self.db.conn.execute(
            "SELECT id FROM users WHERE trial_device_hash = ?;", (dev_hash,)
        )
        if await cur_dev.fetchone() is not None:
            raise HTTPException(status_code=409, detail="TRIAL_DEVICE_ALREADY_USED")

        cur_plan = await self.db.conn.execute(
            "SELECT id FROM plans WHERE code = 'mobile';"
        )
        plan_row = await cur_plan.fetchone()
        days = self.settings.trial_duration_days

        await self.db.conn.execute(
            "UPDATE users SET trial_used = 1, trial_device_hash = ? WHERE id = ?;",
            (dev_hash, user_id),
        )
        await self.db.conn.execute(
            """
            INSERT INTO subscriptions (user_id, plan_id, status, starts_at, expires_at, source)
            VALUES (?, ?, 'trial', datetime('now'), datetime('now', ?), 'trial');
            """,
            (user_id, int(plan_row["id"]), f"+{days} days"),
        )
        await self.db.conn.commit()
        return {"status": "trial_activated", "plan_code": "mobile", "duration_days": days}

    async def validate_promo(
        self,
        *,
        code: str,
        user_id: int,
        plan_code: str,
        country_code: str,
        base_amount_minor: int,
    ) -> PromoResult:
        cleaned = code.strip().upper()
        cur = await self.db.conn.execute(
            """
            SELECT * FROM promo_codes
            WHERE UPPER(code) = ? AND is_active = 1
              AND (starts_at IS NULL OR starts_at <= datetime('now'))
              AND (ends_at IS NULL OR ends_at >= datetime('now'));
            """,
            (cleaned,),
        )
        promo = await cur.fetchone()
        if promo is None:
            raise HTTPException(status_code=400, detail="INVALID_OR_EXPIRED_PROMO")

        if promo["country_code"] and promo["country_code"].upper() != country_code.upper():
            raise HTTPException(status_code=400, detail="PROMO_NOT_VALID_FOR_COUNTRY")
        if promo["plan_code"] and promo["plan_code"] != plan_code:
            raise HTTPException(status_code=400, detail="PROMO_NOT_VALID_FOR_PLAN")
        if promo["max_uses"] > 0 and promo["used_count"] >= promo["max_uses"]:
            raise HTTPException(status_code=400, detail="PROMO_USAGE_LIMIT_REACHED")

        if promo["first_time_only"]:
            cur_sub = await self.db.conn.execute(
                "SELECT COUNT(*) FROM subscriptions WHERE user_id = ? AND source != 'trial';",
                (user_id,),
            )
            if (await cur_sub.fetchone())[0] > 0:
                raise HTTPException(status_code=400, detail="PROMO_FIRST_TIME_ONLY")

        cur_user_uses = await self.db.conn.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id = ? AND promo_code_id = ? AND status = 'verified';",
            (user_id, promo["id"]),
        )
        if (await cur_user_uses.fetchone())[0] >= promo["per_user_limit"]:
            raise HTTPException(status_code=400, detail="PROMO_USER_LIMIT_REACHED")

        if promo["discount_type"] == "percent":
            discount = (base_amount_minor * int(promo["discount_value"])) // 100
        else:
            discount = int(promo["discount_value"])

        discount = min(discount, max(0, base_amount_minor - 100))  # keep at least 1.00 unit
        final_amount = base_amount_minor - discount
        return PromoResult(
            promo_id=int(promo["id"]),
            code=promo["code"],
            discount_minor=discount,
            final_amount_minor=final_amount,
        )

    async def _allocate_unique_amount(self, currency: str, target_minor: int) -> int:
        """Allocate a deterministic unused minor-unit offset (+1..+99) among pending orders."""
        cur = await self.db.conn.execute(
            """
            SELECT unique_amount_minor FROM orders
            WHERE status = 'pending' AND currency = ? AND expires_at > datetime('now');
            """,
            (currency,),
        )
        used = {int(r["unique_amount_minor"]) for r in await cur.fetchall()}
        for offset in range(1, 100):
            candidate = target_minor + offset
            if candidate not in used:
                return candidate
        raise HTTPException(status_code=503, detail="No unique payment slot available; retry shortly")

    async def _generate_order_code(self) -> str:
        for _ in range(10):
            code = f"KX-{secrets.randbelow(9000) + 1000}"
            cur = await self.db.conn.execute(
                "SELECT 1 FROM orders WHERE order_code = ?;", (code,)
            )
            if await cur.fetchone() is None:
                return code
        return f"KX-{secrets.token_hex(3).upper()}"

    async def create_order(
        self,
        *,
        user_id: int,
        plan_code: str,
        country_code: str,
        method: str,
        promo_code: Optional[str] = None,
    ) -> Dict[str, Any]:
        plans = await self.list_plans_for_country(country_code)
        selected = next((p for p in plans if p["code"] == plan_code), None)
        if selected is None:
            raise HTTPException(status_code=404, detail="Plan not found")

        base_minor = selected["amount_minor"]
        currency = selected["currency"]
        promo_id: Optional[int] = None
        discount_minor = 0
        final_minor = base_minor

        if promo_code:
            res = await self.validate_promo(
                code=promo_code,
                user_id=user_id,
                plan_code=plan_code,
                country_code=selected["country_code"],
                base_amount_minor=base_minor,
            )
            promo_id = res.promo_id
            discount_minor = res.discount_minor
            final_minor = res.final_amount_minor

        unique_minor = await self._allocate_unique_amount(currency, final_minor)
        order_code = await self._generate_order_code()

        await self.db.conn.execute(
            """
            INSERT INTO orders (
                order_code, user_id, plan_id, promo_code_id, method, currency,
                base_amount_minor, discount_minor, unique_amount_minor,
                status, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', datetime('now', ?));
            """,
            (
                order_code,
                user_id,
                selected["id"],
                promo_id,
                method,
                currency,
                base_minor,
                discount_minor,
                unique_minor,
                f"+{self.settings.order_ttl_minutes} minutes",
            ),
        )
        await self.db.conn.commit()

        amount_str = f"{unique_minor / 100:.2f}"
        instructions: Dict[str, Any] = {
            "order_code": order_code,
            "method": method,
            "currency": currency,
            "base_amount_minor": base_minor,
            "discount_minor": discount_minor,
            "unique_amount_minor": unique_minor,
            "amount_display": amount_str,
            "expires_in_minutes": self.settings.order_ttl_minutes,
        }

        if method == "interac":
            instructions["interac"] = {
                "email": self.settings.canada_interac_email,
                "exact_amount": amount_str,
                "memo": order_code,
            }
        elif method == "upi":
            params = urllib.parse.urlencode(
                {
                    "pa": self.settings.india_upi_vpa,
                    "pn": self.settings.india_upi_payee_name,
                    "am": amount_str,
                    "cu": "INR",
                    "tn": order_code,
                }
            )
            instructions["upi"] = {
                "vpa": self.settings.india_upi_vpa,
                "payee_name": self.settings.india_upi_payee_name,
                "exact_amount": amount_str,
                "note": order_code,
                "upi_uri": f"upi://pay?{params}",
            }

        return instructions

    async def approve_order(self, order_code: str, source: Optional[str] = None) -> Dict[str, Any]:
        """Mark pending order verified and activate user's subscription."""
        cur = await self.db.conn.execute(
            """
            SELECT o.*, p.duration_days, p.code AS plan_code
            FROM orders o
            JOIN plans p ON p.id = o.plan_id
            WHERE o.order_code = ?;
            """,
            (order_code,),
        )
        order = await cur.fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order["status"] == "verified":
            return {"status": "already_verified", "order_code": order_code}
        if order["status"] not in ("pending",):
            raise HTTPException(status_code=409, detail=f"Order cannot be approved (status={order['status']})")

        sub_source = source or order["method"]
        if sub_source not in ("interac", "upi", "voucher", "trial", "admin"):
            sub_source = "admin"

        await self.db.conn.execute(
            "UPDATE orders SET status = 'verified', verified_at = datetime('now') WHERE id = ?;",
            (order["id"],),
        )
        if order["promo_code_id"]:
            await self.db.conn.execute(
                "UPDATE promo_codes SET used_count = used_count + 1 WHERE id = ?;",
                (order["promo_code_id"],),
            )
        await self.db.conn.execute(
            """
            INSERT INTO subscriptions (user_id, plan_id, status, starts_at, expires_at, source)
            VALUES (?, ?, 'active', datetime('now'), datetime('now', ?), ?);
            """,
            (
                order["user_id"],
                order["plan_id"],
                f"+{int(order['duration_days'])} days",
                sub_source,
            ),
        )
        await self.db.conn.commit()
        return {
            "status": "verified",
            "order_code": order_code,
            "user_id": int(order["user_id"]),
            "plan_code": order["plan_code"],
        }

    async def reject_order(self, order_code: str) -> Dict[str, Any]:
        """Mark a pending order rejected."""
        cur = await self.db.conn.execute(
            "SELECT id, status FROM orders WHERE order_code = ?;", (order_code,)
        )
        order = await cur.fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order["status"] != "pending":
            raise HTTPException(status_code=409, detail=f"Order cannot be rejected (status={order['status']})")
        await self.db.conn.execute(
            "UPDATE orders SET status = 'rejected' WHERE id = ?;", (order["id"],)
        )
        await self.db.conn.commit()
        return {"status": "rejected", "order_code": order_code}

    async def create_voucher(self, plan_code: str, duration_days: int) -> Tuple[str, int]:
        cur = await self.db.conn.execute("SELECT id FROM plans WHERE code = ?;", (plan_code,))
        plan = await cur.fetchone()
        if plan is None:
            raise HTTPException(status_code=404, detail="Plan not found")

        raw_code = f"KX-{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
        code_h = hash_token(raw_code)
        cur_ins = await self.db.conn.execute(
            """
            INSERT INTO vouchers (code_hash, plan_id, duration_days, expires_at)
            VALUES (?, ?, ?, datetime('now', '+180 days'));
            """,
            (code_h, int(plan["id"]), duration_days),
        )
        await self.db.conn.commit()
        return raw_code, int(cur_ins.lastrowid)

    async def redeem_voucher(self, user_id: int, raw_code: str) -> Dict[str, Any]:
        code_h = hash_token(raw_code.strip().upper())
        cur = await self.db.conn.execute(
            """
            SELECT v.*, p.code AS plan_code
            FROM vouchers v
            JOIN plans p ON p.id = v.plan_id
            WHERE v.code_hash = ?
              AND v.redeemed_by_user_id IS NULL
              AND (v.expires_at IS NULL OR v.expires_at > datetime('now'));
            """,
            (code_h,),
        )
        v = await cur.fetchone()
        if v is None:
            raise HTTPException(status_code=400, detail="INVALID_OR_REDEEMED_VOUCHER")

        await self.db.conn.execute(
            "UPDATE vouchers SET redeemed_by_user_id = ?, redeemed_at = datetime('now') WHERE id = ?;",
            (user_id, v["id"]),
        )
        await self.db.conn.execute(
            """
            INSERT INTO subscriptions (user_id, plan_id, status, starts_at, expires_at, source)
            VALUES (?, ?, 'active', datetime('now'), datetime('now', ?), 'voucher');
            """,
            (user_id, v["plan_id"], f"+{int(v['duration_days'])} days"),
        )
        await self.db.conn.commit()
        return {
            "status": "redeemed",
            "plan_code": v["plan_code"],
            "duration_days": int(v["duration_days"]),
        }
