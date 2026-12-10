"""Payment gateway integration (Stripe Checkout).

Payment success is NEVER simulated: an order becomes `paid` only when a webhook whose signature
verifies against STRIPE_WEBHOOK_SECRET reports a paid Checkout Session whose amount and currency
match the order. Entitlements (download rights) are created in that same transaction.
"""
from __future__ import annotations

import json

import stripe
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Entitlement, Order, OrderStatus, PaymentEvent, utcnow


class PaymentsNotConfigured(Exception):
    pass


class PaymentVerificationError(Exception):
    pass


class StripeGateway:
    name = "stripe"

    def __init__(self):
        s = get_settings()
        if not s.payments_configured:
            raise PaymentsNotConfigured(
                "Payments are not configured. Set STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET."
            )
        self.secret_key = s.stripe_secret_key
        self.webhook_secret = s.stripe_webhook_secret

    def create_checkout_session(self, order: Order, success_url: str, cancel_url: str) -> tuple[str, str]:
        line_items = [
            {
                "quantity": item.quantity,
                "price_data": {
                    "currency": order.currency.lower(),
                    "unit_amount": item.unit_price_cents,
                    "product_data": {"name": item.title[:250], "metadata": {"product_id": str(item.product_id)}},
                },
            }
            for item in order.items
        ]
        session = stripe.checkout.Session.create(
            api_key=self.secret_key,
            mode="payment",
            line_items=line_items,
            customer_email=order.customer.email,
            client_reference_id=order.number,
            metadata={"order_id": str(order.id), "order_number": order.number},
            payment_intent_data={"metadata": {"order_id": str(order.id), "order_number": order.number}},
            success_url=success_url,
            cancel_url=cancel_url,
        )
        return session["id"], session["url"]

    def parse_webhook(self, payload: bytes, signature: str | None) -> dict:
        if not signature:
            raise PaymentVerificationError("Missing Stripe-Signature header")
        try:
            stripe.WebhookSignature.verify_header(payload.decode(), signature, self.webhook_secret, tolerance=300)
        except stripe.SignatureVerificationError as exc:
            raise PaymentVerificationError("Invalid webhook signature") from exc
        return json.loads(payload)

    def refund(self, payment_intent_id: str, amount_cents: int | None = None) -> str:
        params = {"payment_intent": payment_intent_id}
        if amount_cents is not None:
            params["amount"] = amount_cents
        refund = stripe.Refund.create(api_key=self.secret_key, **params)
        return refund["id"]


def get_gateway() -> StripeGateway:
    return StripeGateway()


def _grant_entitlements(db: Session, order: Order) -> None:
    existing = {e.product_id for e in db.scalars(select(Entitlement).where(Entitlement.order_id == order.id))}
    for item in order.items:
        if item.product_id not in existing:
            db.add(
                Entitlement(
                    customer_id=order.customer_id,
                    product_id=item.product_id,
                    order_id=order.id,
                    license_type=item.license_type,
                )
            )
            existing.add(item.product_id)


def _revoke_entitlements(db: Session, order: Order) -> None:
    for ent in db.scalars(select(Entitlement).where(Entitlement.order_id == order.id, Entitlement.revoked_at.is_(None))):
        ent.revoked_at = utcnow()


def process_event(db: Session, event: dict) -> str:
    """Apply a verified Stripe event. Idempotent per event id. Returns a short outcome string."""
    event_id = event.get("id")
    etype = event.get("type", "")
    if not event_id:
        raise PaymentVerificationError("Event has no id")
    if db.scalar(select(PaymentEvent).where(PaymentEvent.event_id == event_id)):
        return "duplicate"

    obj = (event.get("data") or {}).get("object") or {}
    order: Order | None = None
    outcome = "ignored"

    if etype.startswith("checkout.session."):
        order = db.scalar(select(Order).where(Order.payment_session_id == obj.get("id")).with_for_update())
        if order is None:
            outcome = "unknown_order"
        elif etype in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            if obj.get("payment_status") != "paid":
                outcome = "awaiting_async_payment"
            elif obj.get("amount_total") != order.total_cents or str(obj.get("currency", "")).upper() != order.currency:
                outcome = "amount_mismatch"  # never grant access when amounts disagree
            elif order.status == OrderStatus.pending:
                order.status = OrderStatus.paid
                order.paid_at = utcnow()
                order.payment_intent_id = obj.get("payment_intent")
                _grant_entitlements(db, order)
                outcome = "paid"
            else:
                outcome = f"already_{order.status.value}"
        elif etype == "checkout.session.async_payment_failed" and order.status == OrderStatus.pending:
            order.status = OrderStatus.failed
            outcome = "failed"
        elif etype == "checkout.session.expired" and order.status == OrderStatus.pending:
            order.status = OrderStatus.canceled
            outcome = "canceled"
    elif etype == "charge.refunded":
        order = db.scalar(select(Order).where(Order.payment_intent_id == obj.get("payment_intent")).with_for_update())
        if order is None:
            outcome = "unknown_order"
        else:
            order.refunded_cents = int(obj.get("amount_refunded") or 0)
            if order.refunded_cents >= order.total_cents:
                order.status = OrderStatus.refunded
                _revoke_entitlements(db, order)
                outcome = "refunded"
            else:
                outcome = "partially_refunded"

    db.add(
        PaymentEvent(
            provider="stripe",
            event_id=event_id,
            event_type=etype,
            order_id=order.id if order else None,
            payload={"type": etype, "object_id": obj.get("id"), "outcome": outcome},
        )
    )
    return outcome
