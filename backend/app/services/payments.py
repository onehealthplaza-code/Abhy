"""Payment gateway integration (Stripe Checkout + Stripe Billing).

Payment success is NEVER simulated: an order becomes `paid` only when a webhook whose signature
verifies against STRIPE_WEBHOOK_SECRET reports a paid Checkout Session (or a paid renewal invoice)
whose pre-tax amount and currency match the order. Entitlements (download rights) are created in
that same transaction. Subscription entitlements are revoked when Stripe reports the subscription
canceled/unpaid and restored if it becomes active again.
"""
from __future__ import annotations

import time

import json
import secrets
from datetime import datetime, timezone

import stripe
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from . import bundles, coupons
from ..models import Entitlement, Order, OrderItem, OrderStatus, PaymentEvent, PriceOption, Subscription, utcnow

ACCESS_STATUSES = {"active", "trialing", "past_due"}  # past_due: Stripe is retrying payment; keep access meanwhile
ENDED_STATUSES = {"canceled", "unpaid", "incomplete_expired"}


class PaymentsNotConfigured(Exception):
    pass


class PaymentVerificationError(Exception):
    pass


class RetryLater(Exception):
    """The event refers to a record we have not seen yet (Stripe events can arrive out of order).
    The webhook answers non-2xx WITHOUT recording the event, so Stripe redelivers it later."""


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
        self.automatic_tax = s.stripe_automatic_tax

    def create_checkout_session(self, order: Order, success_url: str, cancel_url: str,
                                interval: str | None = None) -> tuple[str, str]:
        """interval=None -> one-time payment; 'month'/'year' -> Stripe Billing subscription (single item)."""
        meta = {"order_id": str(order.id), "order_number": order.number}
        line_items = []
        for item in order.items:
            price_data = {
                "currency": order.currency.lower(),
                "unit_amount": item.unit_price_cents,
                "product_data": {"name": item.title[:250], "metadata": {"product_id": str(item.product_id)}},
            }
            if interval:
                price_data["recurring"] = {"interval": interval}
            if self.automatic_tax:
                price_data["tax_behavior"] = "exclusive"  # tax is added on top of the listed price
            line_items.append({"quantity": item.quantity, "price_data": price_data})
        params = dict(
            api_key=self.secret_key, line_items=line_items, customer_email=order.customer.email,
            client_reference_id=order.number, metadata=meta, success_url=success_url, cancel_url=cancel_url,
        )
        if order.discount_cents and not interval:
            # a single-use Stripe coupon mirrors the server-computed discount so Stripe's receipt shows it
            c = stripe.Coupon.create(api_key=self.secret_key, amount_off=order.discount_cents,
                                     currency=order.currency.lower(), duration="once", max_redemptions=1,
                                     name=(order.coupon_code or "Discount")[:40], metadata=meta)
            params["discounts"] = [{"coupon": c["id"]}]
            # the code is reserved for this checkout only as long as the session can be paid (see services/coupons.py)
            params["expires_at"] = int(time.time()) + coupons.RESERVATION_MINUTES * 60
        if interval:
            params.update(mode="subscription", subscription_data={"metadata": meta})
        else:
            params.update(mode="payment", payment_intent_data={"metadata": meta})
        if self.automatic_tax:
            params["automatic_tax"] = {"enabled": True}
        session = stripe.checkout.Session.create(**params)
        return session["id"], session["url"]

    def create_portal_session(self, provider_customer_id: str, return_url: str) -> str:
        portal = stripe.billing_portal.Session.create(api_key=self.secret_key, customer=provider_customer_id,
                                                      return_url=return_url)
        return portal["url"]

    def set_cancel_at_period_end(self, provider_subscription_id: str, cancel: bool) -> dict:
        sub = stripe.Subscription.modify(provider_subscription_id, api_key=self.secret_key, cancel_at_period_end=cancel)
        return {"cancel_at_period_end": bool(sub["cancel_at_period_end"]), "status": sub["status"]}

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


def _grant_entitlements(db: Session, order: Order, subscription_id: int | None = None) -> None:
    existing = {e.product_id for e in db.scalars(select(Entitlement).where(Entitlement.order_id == order.id))}
    for item in order.items:
        # a bundle grants itself plus every product it includes, all on this order (refunds revoke them together)
        for pid in [item.product_id, *bundles.included_ids(db, item.product_id)]:
            if pid not in existing:
                db.add(Entitlement(customer_id=order.customer_id, product_id=pid, order_id=order.id,
                                   license_type=item.license_type, subscription_id=subscription_id))
                existing.add(pid)


def _revoke_entitlements(db: Session, order: Order) -> None:
    for ent in db.scalars(select(Entitlement).where(Entitlement.order_id == order.id, Entitlement.revoked_at.is_(None))):
        ent.revoked_at = utcnow()


def _set_subscription_access(db: Session, sub: Subscription, allowed: bool) -> None:
    for ent in db.scalars(select(Entitlement).where(Entitlement.subscription_id == sub.id)):
        if allowed and ent.revoked_at is not None:
            # only restore if the paying order itself was not refunded
            order = db.get(Order, ent.order_id)
            if order.status == OrderStatus.paid:
                ent.revoked_at = None
        elif not allowed and ent.revoked_at is None:
            ent.revoked_at = utcnow()


def _ts(value) -> datetime | None:
    return datetime.fromtimestamp(int(value), timezone.utc) if value else None


def _id(value) -> str | None:
    """Stripe fields may be an id string or an expanded object."""
    if isinstance(value, dict):
        return value.get("id")
    return value


def _invoice_subscription_id(inv: dict) -> str | None:
    # API versions before 2025-03 put it at invoice.subscription; later ones under parent.subscription_details.
    return _id(inv.get("subscription")) or _id(
        ((inv.get("parent") or {}).get("subscription_details") or {}).get("subscription"))


def _invoice_tax(inv: dict) -> int:
    if inv.get("tax") is not None:
        return int(inv["tax"])
    return sum(int(t.get("amount") or 0) for t in (inv.get("total_taxes") or []))


def _period_end(sub_obj: dict) -> datetime | None:
    if sub_obj.get("current_period_end"):
        return _ts(sub_obj["current_period_end"])
    items = ((sub_obj.get("items") or {}).get("data")) or []  # newer API versions: per item
    ends = [i.get("current_period_end") for i in items if i.get("current_period_end")]
    return _ts(max(ends)) if ends else None


def _apply_subscription_object(db: Session, sub: Subscription, obj: dict) -> None:
    sub.status = obj.get("status") or sub.status
    sub.cancel_at_period_end = bool(obj.get("cancel_at_period_end"))
    sub.current_period_end = _period_end(obj) or sub.current_period_end
    if obj.get("canceled_at"):
        sub.canceled_at = _ts(obj["canceled_at"])
    if obj.get("customer"):
        sub.provider_customer_id = _id(obj["customer"])
    _set_subscription_access(db, sub, sub.status in ACCESS_STATUSES)


def process_event(db: Session, event: dict) -> str:
    return process_event_detailed(db, event)[0]


def process_event_detailed(db: Session, event: dict) -> tuple[str, Order | None]:
    """Apply a verified Stripe event. Idempotent per event id. Returns (outcome, order touched)."""
    event_id = event.get("id")
    etype = event.get("type", "")
    if not event_id:
        raise PaymentVerificationError("Event has no id")
    if db.scalar(select(PaymentEvent).where(PaymentEvent.event_id == event_id)):
        return "duplicate", None

    obj = (event.get("data") or {}).get("object") or {}
    order: Order | None = None
    outcome = "ignored"

    if etype.startswith("checkout.session."):
        order = db.scalar(select(Order).where(Order.payment_session_id == obj.get("id")).with_for_update())
        if order is None:
            outcome = "unknown_order"
        elif etype in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            tax = int(((obj.get("total_details") or {}).get("amount_tax")) or 0)
            amount_total = obj.get("amount_total")
            if obj.get("payment_status") != "paid":
                outcome = "awaiting_async_payment"
            elif (amount_total is None or amount_total - tax != order.total_cents
                  or str(obj.get("currency", "")).upper() != order.currency):
                outcome = "amount_mismatch"  # never grant access when amounts disagree
            elif order.status in (OrderStatus.pending, OrderStatus.canceled):
                # canceled -> paid is allowed: the stale-order job may have expired it before Stripe's late
                # confirmation arrived; a verified, amount-matching payment always wins.
                order.status = OrderStatus.paid
                order.paid_at = utcnow()
                order.tax_cents = tax
                order.payment_intent_id = _id(obj.get("payment_intent"))
                sub = None
                coupons.record_redemption(db, order.coupon_code)
                if obj.get("mode") == "subscription":
                    sub = _create_subscription(db, order, obj)
                _grant_entitlements(db, order, sub.id if sub else None)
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
        order = db.scalar(select(Order).where(Order.payment_intent_id == _id(obj.get("payment_intent"))).with_for_update())
        if order is None:
            outcome = "unknown_order"
        else:
            gross_refunded = int(obj.get("amount_refunded") or 0)
            paid_incl_tax = order.total_cents + (order.tax_cents or 0)
            # Stripe refunds include tax proportionally; refunded_cents records only the pre-tax (revenue) share.
            order.refunded_cents = (min(order.total_cents, round(gross_refunded * order.total_cents / paid_incl_tax))
                                    if paid_incl_tax else 0)
            if gross_refunded >= paid_incl_tax:
                order.status = OrderStatus.refunded
                _revoke_entitlements(db, order)
                outcome = "refunded"
            else:
                outcome = "partially_refunded"
    elif etype in ("customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"):
        sub = db.scalar(select(Subscription).where(Subscription.provider_subscription_id == obj.get("id")).with_for_update())
        if sub is None:
            if obj.get("metadata", {}).get("order_id"):
                raise RetryLater("subscription not recorded yet")  # checkout.session.completed not processed yet
            outcome = "unknown_subscription"
        else:
            _apply_subscription_object(db, sub, obj)
            if etype == "customer.subscription.deleted":
                sub.status = "canceled"
                sub.canceled_at = sub.canceled_at or utcnow()
                _set_subscription_access(db, sub, False)
            outcome = f"subscription_{sub.status}"
    elif etype == "invoice.paid":
        reason = obj.get("billing_reason")
        sub_id = _invoice_subscription_id(obj)
        if not sub_id or reason == "subscription_create":
            outcome = "ignored"  # the first invoice is handled by checkout.session.completed
        else:
            sub = db.scalar(select(Subscription).where(Subscription.provider_subscription_id == sub_id).with_for_update())
            if sub is None:
                raise RetryLater("subscription not recorded yet")
            outcome, order = _record_renewal(db, sub, obj)

    db.add(
        PaymentEvent(
            provider="stripe",
            event_id=event_id,
            event_type=etype,
            order_id=order.id if order else None,
            payload={"type": etype, "object_id": obj.get("id"), "outcome": outcome},
        )
    )
    return outcome, order


def _create_subscription(db: Session, order: Order, session: dict) -> Subscription:
    item = order.items[0]
    po = db.get(PriceOption, item.price_option_id) if item.price_option_id else None
    sub = Subscription(
        customer_id=order.customer_id, product_id=item.product_id, price_option_id=item.price_option_id,
        provider_subscription_id=_id(session.get("subscription")) or f"unknown-{order.number}",
        provider_customer_id=_id(session.get("customer")), status="active",
        interval=(po.billing_interval if po and po.billing_interval else "month"),
        amount_cents=order.total_cents, currency=order.currency, cancel_at_period_end=False,
    )
    db.add(sub)
    db.flush()
    order.kind = "subscription_initial"
    order.subscription_id = sub.id
    return sub


def _record_renewal(db: Session, sub: Subscription, inv: dict) -> tuple[str, Order | None]:
    existing = db.scalar(select(Order).where(Order.payment_session_id == f"inv:{inv.get('id')}"))
    if existing is not None:
        return "duplicate_invoice", existing
    tax = _invoice_tax(inv)
    paid = int(inv.get("amount_paid") or 0)
    if str(inv.get("currency", "")).upper() != sub.currency:
        return "amount_mismatch", None
    first = db.scalar(select(Order).where(Order.subscription_id == sub.id, Order.kind == "subscription_initial"))
    template = first.items[0] if first and first.items else None
    order = Order(
        number=f"NX-{utcnow():%Y%m%d}-{secrets.token_hex(3).upper()}", customer_id=sub.customer_id,
        country=first.country if first else None, payment_provider="stripe", status=OrderStatus.paid,
        currency=sub.currency, subtotal_cents=paid - tax, discount_cents=0, total_cents=paid - tax, tax_cents=tax,
        paid_at=_ts((inv.get("status_transitions") or {}).get("paid_at")) or utcnow(),
        payment_intent_id=_id(inv.get("payment_intent")), payment_session_id=f"inv:{inv.get('id')}",
        kind="subscription_renewal", subscription_id=sub.id,
    )
    order.items.append(OrderItem(
        product_id=sub.product_id, price_option_id=sub.price_option_id,
        title=(template.title if template else "Subscription renewal"),
        license_type=(template.license_type if template else "personal"),
        unit_price_cents=paid - tax, quantity=1))
    db.add(order)
    db.flush()
    if sub.status not in ACCESS_STATUSES:
        sub.status = "active"
    _set_subscription_access(db, sub, True)
    return "renewal_paid", order
