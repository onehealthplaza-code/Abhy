"""Coupon codes for one-time purchases.

The discount is computed by the server (never trusted from the browser), sent to Stripe as a
single-use Stripe coupon so the customer's Stripe receipt shows it, and verified again by the
webhook amount check. A redemption is counted only when the order is actually paid.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Coupon, utcnow


class CouponError(Exception):
    pass


def find(db: Session, code: str, lock: bool = False) -> Coupon | None:
    q = select(Coupon).where(func.upper(Coupon.code) == code.strip().upper())
    return db.scalar(q.with_for_update() if lock else q)


def discount_for(db: Session, code: str, subtotal_cents: int, currency: str) -> tuple[Coupon, int]:
    c = find(db, code)
    now = utcnow()
    if c is None or not c.is_active:
        raise CouponError("This code is not valid")
    if c.starts_at and c.starts_at > now:
        raise CouponError("This code is not active yet")
    if c.expires_at and c.expires_at <= now:
        raise CouponError("This code has expired")
    if c.max_redemptions is not None and c.redeemed_count >= c.max_redemptions:
        raise CouponError("This code has been fully redeemed")
    if subtotal_cents < (c.min_subtotal_cents or 0):
        raise CouponError("Your order does not reach this code's minimum amount")
    if c.percent_off:
        amount = round(subtotal_cents * c.percent_off / 100)
    else:
        if (c.currency or "").upper() != currency.upper():
            raise CouponError(f"This code only applies to {c.currency} orders")
        amount = c.amount_off_cents or 0
    amount = max(0, min(amount, subtotal_cents - 50))  # Stripe needs a positive charge; keep at least 0.50
    if amount <= 0:
        raise CouponError("This code gives no discount on this order")
    return c, amount


def record_redemption(db: Session, code: str | None) -> None:
    """Called inside the webhook transaction that marks an order paid."""
    if not code:
        return
    c = find(db, code, lock=True)
    if c is not None:
        c.redeemed_count += 1
