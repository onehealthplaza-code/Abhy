"""Checkout, customer account, secure delivery and payment webhooks."""
from __future__ import annotations

import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..models import (
    DownloadEvent, Entitlement, Order, OrderItem, OrderStatus, PriceOption, Product, ProductFile, Stage,
    Subscription, SupportTicket, User, utcnow,
)
from ..security import COOKIE_NAME, RateLimiter, client_ip, create_token, decode_token, get_current_user, verify_password
from ..serializers import file_out, order_out, product_card, ticket_out
from ..services import bundles, coupons, privacy
from ..services import email as mail
from ..services.payments import (
    ACCESS_STATUSES, PaymentsNotConfigured, PaymentVerificationError, RetryLater, get_gateway, process_event_detailed,
)
from ..services.storage import StorageError, get_storage

router = APIRouter(tags=["commerce"])
download_limiter = RateLimiter(limit=30, window_seconds=600, name="download")
coupon_limiter = RateLimiter(limit=20, window_seconds=600, name="coupon")  # slows down code guessing


class CheckoutItem(BaseModel):
    price_option_id: int


class CheckoutIn(BaseModel):
    items: list[CheckoutItem] = Field(min_length=1, max_length=20)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    campaign_code: str | None = Field(default=None, max_length=60)
    coupon_code: str | None = Field(default=None, max_length=40)


@router.post("/api/checkout", status_code=201)
def checkout(body: CheckoutIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        gateway = get_gateway()
    except PaymentsNotConfigured as exc:
        raise HTTPException(503, str(exc))

    ids = list(dict.fromkeys(i.price_option_id for i in body.items))
    options = {po.id: po for po in db.scalars(select(PriceOption).where(PriceOption.id.in_(ids)))}
    owned = {e.product_id for e in db.scalars(select(Entitlement).where(
        Entitlement.customer_id == user.id, Entitlement.revoked_at.is_(None)))}
    order = Order(number=f"NX-{utcnow():%Y%m%d}-{secrets.token_hex(3).upper()}", customer_id=user.id,
                  country=(body.country or user.country or None), campaign_code=body.campaign_code,
                  payment_provider=gateway.name, discount_cents=0)
    seen_products: set[int] = set()
    bundle_of: dict[int, str] = {}  # included product id -> bundle title
    interval: str | None = None
    currencies = set()
    for oid in ids:
        po = options.get(oid)
        if po is None or not po.is_active:
            raise HTTPException(400, f"Price option {oid} is not available")
        product = db.get(Product, po.product_id)
        if product.stage != Stage.published:
            raise HTTPException(400, f"{product.title} is not available for purchase")
        if product.is_sample:
            raise HTTPException(400, f"{product.title} is a sample listing and cannot be purchased")
        if product.id in owned:
            raise HTTPException(409, f"You already own {product.title}; find it in your library")
        if product.id in seen_products:
            raise HTTPException(400, f"Choose one package of {product.title}")
        if po.billing_interval:
            if len(ids) > 1:
                raise HTTPException(400, "A subscription must be checked out on its own")
            if db.scalar(select(Subscription).where(Subscription.customer_id == user.id,
                                                    Subscription.product_id == product.id,
                                                    Subscription.status.in_(ACCESS_STATUSES))):
                raise HTTPException(409, f"You already subscribe to {product.title}")
            interval = po.billing_interval
        try:
            included = bundles.check_purchasable(db, product)
        except bundles.BundleError as exc:
            raise HTTPException(400, str(exc))
        if included and po.billing_interval:
            raise HTTPException(400, "Bundles are sold as one-time purchases")
        bundle_of.update({p.id: product.title for p in included})
        seen_products.add(product.id)
        currencies.add(po.currency)
        order.items.append(OrderItem(product_id=product.id, price_option_id=po.id,
                                     title=f"{product.title} — {po.name}", license_type=po.license_type,
                                     unit_price_cents=po.effective_price_cents(), quantity=1))
    for pid in seen_products & bundle_of.keys():
        raise HTTPException(400, f"{db.get(Product, pid).title} is already included in {bundle_of[pid]}; remove one of them")
    if len(currencies) != 1:
        raise HTTPException(400, "All items in one order must use the same currency")
    order.currency = currencies.pop()
    order.subtotal_cents = sum(i.unit_price_cents * i.quantity for i in order.items)
    if body.coupon_code and body.coupon_code.strip():
        if interval:
            raise HTTPException(400, "Codes apply to one-time purchases, not subscriptions")
        try:
            coupon, order.discount_cents = coupons.discount_for(db, body.coupon_code, order.subtotal_cents, order.currency,
                                                                  reserve=True, customer_id=user.id)
        except coupons.CouponError as exc:
            raise HTTPException(400, str(exc))
        order.coupon_code = coupon.code
    order.total_cents = order.subtotal_cents - order.discount_cents
    order.customer = user
    if interval:
        order.kind = "subscription_initial"
    db.add(order)
    db.flush()
    base = get_settings().public_base_url
    try:
        session_id, url = gateway.create_checkout_session(
            order, f"{base}/checkout/success?order={order.number}", f"{base}/cart?canceled={order.number}",
            interval=interval)
    except Exception as exc:  # gateway/network errors: keep a record, never mark paid
        order.status = OrderStatus.failed
        audit(db, user, "order.checkout_failed", "order", order.id, {"error": exc.__class__.__name__}, request)
        db.commit()
        raise HTTPException(502, "The payment provider could not start checkout. Please try again.")
    order.payment_session_id = session_id
    audit(db, user, "order.checkout_started", "order", order.id, {"total_cents": order.total_cents}, request)
    db.commit()
    return {"order_number": order.number, "checkout_url": url}


@router.post("/api/payments/stripe/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    payload = await request.body()
    try:
        gateway = get_gateway()
        event = gateway.parse_webhook(payload, request.headers.get("stripe-signature"))
    except PaymentsNotConfigured:
        raise HTTPException(503, "Payments not configured")
    except PaymentVerificationError as exc:
        raise HTTPException(400, str(exc))
    try:
        outcome, order = process_event_detailed(db, event)
    except RetryLater as exc:
        db.rollback()
        # Not recorded as processed: Stripe redelivers with backoff, by which time the related record exists.
        raise HTTPException(409, f"Retry later: {exc}")
    db.commit()
    if outcome in ("paid", "renewal_paid") and order is not None:
        try:
            mail.order_receipt(db, order)  # after commit: an email failure can never undo a confirmed payment
        except Exception:  # noqa: BLE001 - logged in the outbox; never fail the webhook over email
            db.rollback()
    return {"received": True, "outcome": outcome}


# ---------------------------------------------------------------- subscriptions
def _sub_out(s: Subscription, product: Product) -> dict:
    return {"id": s.id, "product": {"id": product.id, "title": product.title, "slug": product.slug},
            "status": s.status, "interval": s.interval, "amount_cents": s.amount_cents, "currency": s.currency,
            "current_period_end": s.current_period_end.isoformat() if s.current_period_end else None,
            "cancel_at_period_end": s.cancel_at_period_end, "has_access": s.status in ACCESS_STATUSES,
            "created_at": s.created_at.isoformat()}


@router.get("/api/account/subscriptions")
def my_subscriptions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Subscription, Product).join(Product, Product.id == Subscription.product_id)
                      .where(Subscription.customer_id == user.id).order_by(Subscription.created_at.desc())).all()
    return [_sub_out(s, p) for s, p in rows]


class CancelIn(BaseModel):
    cancel: bool = True


@router.post("/api/account/subscriptions/{sub_id}/cancel")
def cancel_subscription(sub_id: int, body: CancelIn, request: Request, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    """Cancel (or undo cancelling) at period end. Access continues until the paid period ends."""
    sub = db.get(Subscription, sub_id)
    if not sub or sub.customer_id != user.id:
        raise HTTPException(404, "Subscription not found")
    if sub.status in ("canceled", "incomplete_expired"):
        raise HTTPException(409, "This subscription has already ended")
    try:
        result = get_gateway().set_cancel_at_period_end(sub.provider_subscription_id, body.cancel)
    except PaymentsNotConfigured as exc:
        raise HTTPException(503, str(exc))
    except Exception:
        raise HTTPException(502, "The payment provider could not update the subscription. Please try again.")
    sub.cancel_at_period_end = result["cancel_at_period_end"]  # as reported by Stripe, not assumed
    sub.status = result["status"]
    audit(db, user, "subscription.cancel_at_period_end" if body.cancel else "subscription.resume",
          "subscription", sub.id, request=request)
    db.commit()
    return _sub_out(sub, db.get(Product, sub.product_id))


@router.post("/api/account/billing-portal")
def billing_portal(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = db.scalar(select(Subscription).where(Subscription.customer_id == user.id,
                                               Subscription.provider_customer_id.is_not(None))
                    .order_by(Subscription.created_at.desc()))
    if not sub:
        raise HTTPException(404, "No billing account yet; it is created with your first subscription")
    try:
        url = get_gateway().create_portal_session(sub.provider_customer_id, f"{get_settings().public_base_url}/account")
    except PaymentsNotConfigured as exc:
        raise HTTPException(503, str(exc))
    except Exception:
        raise HTTPException(502, "The billing portal is unavailable right now. Please try again.")
    return {"url": url}


# ---------------------------------------------------------------- customer account
@router.get("/api/account/orders")
def my_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    orders = db.scalars(select(Order).where(Order.customer_id == user.id).options(selectinload(Order.items))
                        .order_by(Order.created_at.desc()))
    return [order_out(o) for o in orders]


@router.get("/api/account/orders/{number}")
def my_order(number: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    o = db.scalar(select(Order).where(Order.number == number, Order.customer_id == user.id))
    if not o:
        raise HTTPException(404, "Order not found")
    return order_out(o)


@router.get("/api/account/library")
def library(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Entitlement, Product).join(Product, Product.id == Entitlement.product_id)
        .where(Entitlement.customer_id == user.id, Entitlement.revoked_at.is_(None))
        .order_by(Entitlement.granted_at.desc())
    ).all()
    out = []
    for ent, p in rows:
        files = [file_out(f) for f in p.files if f.kind == "deliverable"]
        out.append({"product": product_card(p), "license_type": ent.license_type, "granted_at": ent.granted_at.isoformat(),
                    "order_id": ent.order_id, "files": files})
    return out


def _entitled(db: Session, user: User, product_id: int) -> bool:
    return db.scalar(select(Entitlement.id).where(
        Entitlement.customer_id == user.id, Entitlement.product_id == product_id, Entitlement.revoked_at.is_(None))) is not None


@router.post("/api/account/files/{file_id}/download-link")
def download_link(file_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    f = db.get(ProductFile, file_id)
    if not f or f.kind != "deliverable" or not _entitled(db, user, f.product_id):
        raise HTTPException(404, "File not found in your library")
    token = create_token({"typ": "download", "sub": str(user.id), "fid": f.id},
                         timedelta(seconds=get_settings().download_token_seconds))
    return {"url": f"/api/downloads/{token}", "expires_in": get_settings().download_token_seconds}


@router.get("/api/downloads/{token}")
def download(token: str, request: Request, db: Session = Depends(get_db)):
    data = decode_token(token, "download")
    user = db.get(User, int(data["sub"]))
    f = db.get(ProductFile, int(data["fid"]))
    if not user or not user.is_active or not f or not _entitled(db, user, f.product_id):
        raise HTTPException(403, "Download not authorised")
    download_limiter.check(f"user:{user.id}")
    try:
        response = get_storage().response(f.storage_key, f.mime_type, f.filename, headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
    except StorageError:
        raise HTTPException(404, "File unavailable; please contact support")
    db.add(DownloadEvent(customer_id=user.id, file_id=f.id, ip=client_ip(request)))
    db.commit()
    return response


class TicketIn(BaseModel):
    kind: str = Field(default="support", pattern="^(support|refund|complaint|feedback)$")
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=5, max_length=5000)
    order_number: str | None = Field(default=None, max_length=30)


@router.post("/api/account/tickets", status_code=201)
def create_ticket(body: TicketIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    order_id = None
    if body.order_number:
        o = db.scalar(select(Order).where(Order.number == body.order_number, Order.customer_id == user.id))
        if not o:
            raise HTTPException(404, "Order not found")
        order_id = o.id
        if body.kind == "refund" and o.status != OrderStatus.paid:
            raise HTTPException(400, "Only paid orders can be refunded")
    elif body.kind == "refund":
        raise HTTPException(400, "A refund request must reference an order")
    t = SupportTicket(customer_id=user.id, kind=body.kind, subject=body.subject.strip(), body=body.body.strip(),
                      order_id=order_id)
    db.add(t)
    db.flush()
    audit(db, user, f"ticket.create.{body.kind}", "ticket", t.id, request=request)
    db.commit()
    return ticket_out(t)


@router.get("/api/account/tickets")
def my_tickets(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [ticket_out(t) for t in db.scalars(select(SupportTicket).where(SupportTicket.customer_id == user.id)
                                               .order_by(SupportTicket.created_at.desc()))]


class CouponCheckIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    subtotal_cents: int = Field(ge=0)
    currency: str = Field(pattern="^[A-Z]{3}$")


@router.post("/api/store/coupons/check")
def check_coupon(body: CouponCheckIn, request: Request, db: Session = Depends(get_db)):
    """Preview for the cart. The real discount is recomputed from server prices at checkout."""
    coupon_limiter.check(client_ip(request))
    try:
        c, amount = coupons.discount_for(db, body.code, body.subtotal_cents, body.currency)
    except coupons.CouponError as exc:
        raise HTTPException(400, str(exc))
    return {"code": c.code, "discount_cents": amount, "description": c.description}


# ---------------------------------------------------------------- privacy: export & delete
@router.get("/api/account/export")
def export_my_data(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = privacy.export(db, user)
    audit(db, user, "account.export", "user", user.id, request=request)
    db.commit()
    return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="nexora-my-data.json"',
                                       "Cache-Control": "private, no-store"})


class DeleteAccountIn(BaseModel):
    password: str = Field(max_length=128)
    confirm: str = Field(pattern="^DELETE$")


@router.post("/api/account/delete")
def delete_my_account(body: DeleteAccountIn, request: Request, user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(400, "Password is incorrect")
    uid = user.id
    try:
        privacy.delete_account(db, user)
    except privacy.PrivacyError as exc:
        raise HTTPException(409, str(exc))
    audit(db, None, "account.deleted", "user", uid, request=request)  # no personal data in the log entry
    db.commit()
    response = JSONResponse({"ok": True, "message": "Your account has been deleted."})
    response.delete_cookie(COOKIE_NAME, path="/")
    return response
