"""Stage 5: 2FA recovery codes, coupons, data export / account deletion, readiness, production checks."""
from __future__ import annotations

from datetime import timedelta

import pyotp
import pytest
import stripe
from sqlalchemy import select

from app.config import Settings, reset_settings
from app.db import SessionLocal
from app.models import (
    AuditLog, Coupon, EmailMessage, NewsletterSubscriber, Order, Role, Subscription, User, utcnow,
)
from app.services.payments import StripeGateway

from .conftest import PASSWORD, auth, make_user
from .test_milestone2 import enable_mfa, published_product, setenv, webhook  # noqa: F401  (fixture re-export)


# ---------------------------------------------------------------- recovery codes
def test_recovery_codes(client, customer):
    r = client.post("/api/auth/mfa/setup", headers=customer)
    secret = r.json()["secret"]
    r = client.post("/api/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()}, headers=customer)
    codes = r.json()["recovery_codes"]
    assert len(codes) == 10 and len(set(codes)) == 10
    assert r.json()["user"]["mfa_recovery_codes_left"] == 10
    with SessionLocal() as db:  # only hashes are stored
        u = db.scalar(select(User).where(User.email == "buyer@test.io"))
        assert codes[0] not in str(u.mfa_recovery_hashes)

    def login_with(code):
        t = client.post("/api/auth/login", json={"email": "buyer@test.io", "password": PASSWORD}).json()["mfa_token"]
        return client.post("/api/auth/mfa/verify", json={"mfa_token": t, "code": code})

    r = login_with(codes[0].upper().replace("-", " "))  # tolerant of case, dashes and spaces
    assert r.status_code == 200 and r.json()["recovery_codes_left"] == 9
    assert login_with(codes[0]).status_code == 401  # single use
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.post("/api/auth/mfa/recovery-codes", json={"code": "000000"}, headers=h).status_code == 400
    new = client.post("/api/auth/mfa/recovery-codes", json={"code": pyotp.TOTP(secret).now()}, headers=h).json()["recovery_codes"]
    assert login_with(codes[1]).status_code == 401  # old set replaced
    assert login_with(new[0]).status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.login",
                                                AuditLog.data["mfa"].as_string() == "recovery_code")) is not None


# ---------------------------------------------------------------- coupons
@pytest.fixture
def marketing(client):
    make_user("mkt@test.io", Role.marketing)
    return auth(client, "mkt@test.io")


def test_coupon_permissions_and_validation(client, ceo, marketing):
    body = {"code": "launch20", "percent_off": 20, "description": "Launch week"}
    assert client.post("/api/admin/coupons", json=body, headers=marketing).status_code == 403
    assert client.post("/api/admin/coupons", json={**body, "amount_off_cents": 500}, headers=ceo).status_code == 400
    assert client.post("/api/admin/coupons", json={"code": "FIVE", "amount_off_cents": 500}, headers=ceo).status_code == 400
    r = client.post("/api/admin/coupons", json=body, headers=ceo)
    assert r.status_code == 201 and r.json()["code"] == "LAUNCH20"
    assert client.post("/api/admin/coupons", json=body, headers=ceo).status_code == 409
    assert len(client.get("/api/admin/coupons", headers=marketing).json()) == 1
    chk = client.post("/api/store/coupons/check", json={"code": "Launch20", "subtotal_cents": 2500, "currency": "USD"})
    assert chk.status_code == 200 and chk.json()["discount_cents"] == 500
    assert client.post("/api/store/coupons/check", json={"code": "NOPE", "subtotal_cents": 2500, "currency": "USD"}).status_code == 400
    client.post("/api/admin/coupons", json={"code": "EUR5", "amount_off_cents": 500, "currency": "EUR"}, headers=ceo)
    r = client.post("/api/store/coupons/check", json={"code": "EUR5", "subtotal_cents": 2500, "currency": "USD"})
    assert r.status_code == 400 and "EUR" in r.json()["detail"]
    client.post("/api/admin/coupons", json={"code": "OLD", "percent_off": 10,
                                            "expires_at": (utcnow() - timedelta(days=1)).isoformat()}, headers=ceo)
    assert "expired" in client.post("/api/store/coupons/check", json={"code": "OLD", "subtotal_cents": 2500, "currency": "USD"}).json()["detail"]


def test_coupon_checkout_payment_and_redemption(client, ceo, customer, monkeypatch):
    _, po = published_product("Guide", None, 2500)
    _, sub_po = published_product("Monthly", "month", 1500)
    client.post("/api/admin/coupons", json={"code": "ONCE", "percent_off": 20, "max_redemptions": 1}, headers=ceo)
    captured = {}

    def fake_coupon_create(**kw):
        captured["coupon"] = kw
        return {"id": "co_test"}

    def fake_session_create(**kw):
        captured["session"] = kw
        return {"id": "cs_cp", "url": "https://checkout.stripe.test/cs_cp"}

    monkeypatch.setattr(stripe.Coupon, "create", staticmethod(fake_coupon_create))
    monkeypatch.setattr(stripe.checkout.Session, "create", staticmethod(fake_session_create))
    r = client.post("/api/checkout", json={"items": [{"price_option_id": sub_po}], "coupon_code": "ONCE"}, headers=customer)
    assert r.status_code == 400 and "subscription" in r.json()["detail"]
    r = client.post("/api/checkout", json={"items": [{"price_option_id": po}], "coupon_code": "once"}, headers=customer)
    assert r.status_code == 201, r.text
    number = r.json()["order_number"]
    order = client.get(f"/api/account/orders/{number}", headers=customer).json()
    assert (order["subtotal_cents"], order["discount_cents"], order["total_cents"], order["coupon_code"]) == (2500, 500, 2000, "ONCE")
    # the real gateway code sends the discount to Stripe as a one-off coupon; line prices stay honest
    assert captured["coupon"]["amount_off"] == 500 and captured["coupon"]["max_redemptions"] == 1
    assert captured["session"]["discounts"] == [{"coupon": "co_test"}]
    assert captured["session"]["line_items"][0]["price_data"]["unit_amount"] == 2500
    with SessionLocal() as db:
        assert db.scalar(select(Coupon)).redeemed_count == 0  # not counted until paid
    full_price = webhook(client, {"id": "e0", "type": "checkout.session.completed", "data": {"object": {
        "id": "cs_cp", "mode": "payment", "payment_status": "paid", "amount_total": 2500, "currency": "usd"}}})
    assert full_price.json()["outcome"] == "amount_mismatch"
    r = webhook(client, {"id": "e1", "type": "checkout.session.completed", "data": {"object": {
        "id": "cs_cp", "mode": "payment", "payment_status": "paid", "amount_total": 2000, "currency": "usd"}}})
    assert r.json()["outcome"] == "paid"
    with SessionLocal() as db:
        assert db.scalar(select(Coupon)).redeemed_count == 1
    fin = client.get("/api/admin/finance", headers=ceo).json()
    assert fin["discounts_cents"] == 500 and fin["net_sales_cents"] == 2000
    _, po2 = published_product("Other", None, 900)
    r = client.post("/api/checkout", json={"items": [{"price_option_id": po2}], "coupon_code": "ONCE"}, headers=customer)
    assert r.status_code == 400 and "fully redeemed" in r.json()["detail"]


# ---------------------------------------------------------------- privacy
def test_export_and_delete_account(client, ceo, customer, monkeypatch):
    _, po = published_product("Kept Guide", None, 1000)
    monkeypatch.setattr(StripeGateway, "create_checkout_session", lambda self, o, s, c, **k: ("cs_d", "https://x.test"))
    number = client.post("/api/checkout", json={"items": [{"price_option_id": po}]}, headers=customer).json()["order_number"]
    webhook(client, {"id": "ed", "type": "checkout.session.completed", "data": {"object": {
        "id": "cs_d", "mode": "payment", "payment_status": "paid", "amount_total": 1000, "currency": "usd"}}})
    client.post("/api/store/newsletter", json={"email": "buyer@test.io"})
    client.post("/api/account/tickets", json={"kind": "support", "subject": "Hello there", "body": "My phone is 555-0100"}, headers=customer)

    r = client.get("/api/account/export", headers=customer)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["profile"]["email"] == "buyer@test.io" and data["orders"][0]["number"] == number
    assert data["library"][0]["product"] == "Kept Guide" and data["support_requests"][0]["body"] == "My phone is 555-0100"
    assert any(m["kind"] == "receipt" for m in data["emails_sent_to_you"])

    with SessionLocal() as db:
        uid = db.scalar(select(User.id).where(User.email == "buyer@test.io"))
        db.add(Subscription(customer_id=uid, product_id=1, provider_subscription_id="sub_x", status="active",
                            interval="month", amount_cents=100, currency="USD"))
        db.commit()
    bad = client.post("/api/account/delete", json={"password": "wrong", "confirm": "DELETE"}, headers=customer)
    assert bad.status_code == 400
    blocked = client.post("/api/account/delete", json={"password": PASSWORD, "confirm": "DELETE"}, headers=customer)
    assert blocked.status_code == 409 and "subscription" in blocked.json()["detail"]
    with SessionLocal() as db:
        db.scalar(select(Subscription)).cancel_at_period_end = True
        db.commit()
    r = client.post("/api/account/delete", json={"password": PASSWORD, "confirm": "DELETE"}, headers=customer)
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=customer).status_code == 401
    assert client.post("/api/auth/login", json={"email": "buyer@test.io", "password": PASSWORD}).status_code == 401
    with SessionLocal() as db:
        u = db.get(User, uid)
        assert u.deleted_at and u.email.endswith("@deleted.invalid") and u.full_name == "" and not u.is_active
        assert db.scalar(select(Order).where(Order.number == number)).status.value == "paid"  # financial record kept
        assert db.scalar(select(NewsletterSubscriber)) is None
        assert not db.scalar(select(EmailMessage).where(EmailMessage.to_email == "buyer@test.io"))
        assert "555-0100" not in str([a.data for a in db.scalars(select(AuditLog))])
        assert db.scalar(select(AuditLog).where(AuditLog.actor_email == "buyer@test.io")) is None
    # staff cannot delete themselves this way
    r = client.post("/api/account/delete", json={"password": PASSWORD, "confirm": "DELETE"}, headers=ceo)
    assert r.status_code == 409


# ---------------------------------------------------------------- operations
def test_readiness(client):
    r = client.get("/api/health/ready")
    assert r.status_code == 200, r.text
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    assert r.json()["checks"]["database"] == f"ok (schema {head})"
    assert r.json()["checks"]["storage"] == "ok"


def test_production_checks(setenv):  # noqa: F811
    setenv(NEXORA_ENV="production", STRIPE_SECRET_KEY="sk_test_x", PUBLIC_BASE_URL="http://shop.example.com",
           CORS_ORIGINS="http://localhost:3000", REQUIRE_STAFF_MFA="false")
    problems = " | ".join(Settings().validate_for_production())
    for word in ("test key", "https://", "CORS_ORIGINS", "SMTP_HOST", "REQUIRE_STAFF_MFA", "REDIS_URL"):
        assert word in problems, word
    from app.main import create_app
    with pytest.raises(RuntimeError, match="Refusing to start"):
        create_app()
    setenv(STRIPE_SECRET_KEY="sk_live_x", PUBLIC_BASE_URL="https://shop.example.com", CORS_ORIGINS="https://shop.example.com",
           REQUIRE_STAFF_MFA="true", SMTP_HOST="smtp.example.com", REDIS_URL="redis://localhost:6379/0",
           NEXORA_SECRET_KEY="x" * 40)
    assert Settings().validate_for_production() == []
    reset_settings()


def test_template_pages_cannot_be_published_with_placeholders(client, ceo):
    page = {"slug": "terms", "title": "Terms", "body": "Sold by [LEGAL ENTITY NAME].", "is_published": True}
    r = client.post("/api/admin/policies", json=page, headers=ceo)
    assert r.status_code == 422 and "placeholders" in r.json()["detail"]
    assert client.post("/api/admin/policies", json={**page, "is_published": False}, headers=ceo).status_code == 201
