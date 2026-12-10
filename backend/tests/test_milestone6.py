"""Milestone 6: 2FA code replay guard, coupon reservations, bundle checkout."""
from __future__ import annotations

import pyotp
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Product, ProductRelation, Role, Stage, User
from app.services.payments import StripeGateway

from .conftest import PASSWORD, auth, make_user
from .test_milestone2 import published_product, webhook


# ---------------------------------------------------------------- 2FA replay guard
def test_authenticator_code_is_accepted_once(client, customer, totp_clock):
    secret = client.post("/api/auth/mfa/setup", headers=customer).json()["secret"]
    code = pyotp.TOTP(secret).now()
    assert client.post("/api/auth/mfa/enable", json={"code": code}, headers=customer).status_code == 200

    def verify(c):
        t = client.post("/api/auth/login", json={"email": "buyer@test.io", "password": PASSWORD}).json()["mfa_token"]
        return client.post("/api/auth/mfa/verify", json={"mfa_token": t, "code": c})

    assert verify(code).status_code == 401  # same code again: refused even though it's still in its window
    older = pyotp.TOTP(secret).at(totp_clock["t"])  # the code for the step already used
    assert verify(older).status_code == 401
    assert verify(pyotp.TOTP(secret).now()).status_code == 200  # the next code works
    with SessionLocal() as db:
        assert db.scalar(select(User.mfa_last_step).where(User.email == "buyer@test.io")) is not None


# ---------------------------------------------------------------- coupon reservations
def test_single_use_code_is_reserved_during_checkout(client, ceo, customer, monkeypatch):
    _, po = published_product("Reserved Guide", None, 2000)
    client.post("/api/admin/coupons", json={"code": "ONLYONE", "percent_off": 10, "max_redemptions": 1}, headers=ceo)
    sessions = []

    def fake_session(self, order, s, c, **k):
        sessions.append(order.number)
        return (f"cs_{len(sessions)}", "https://checkout.stripe.test")

    monkeypatch.setattr(StripeGateway, "create_checkout_session", fake_session)
    body = {"items": [{"price_option_id": po}], "coupon_code": "ONLYONE"}
    assert client.post("/api/checkout", json=body, headers=customer).status_code == 201
    # the same customer abandoning and retrying is not locked out of their own reservation
    assert client.post("/api/checkout", json=body, headers=customer).status_code == 201
    # another customer cannot take the last place while that checkout is open
    make_user("second@test.io", Role.customer)
    other = auth(client, "second@test.io")
    r = client.post("/api/checkout", json=body, headers=other)
    assert r.status_code == 400 and "fully redeemed" in r.json()["detail"]
    # the check endpoint (no reservation) still describes the code
    assert client.post("/api/store/coupons/check", json={"code": "ONLYONE", "subtotal_cents": 2000, "currency": "USD"}).status_code == 200
    # once the first customer's checkouts expire, the place is free again
    for n, number in enumerate(sessions, 1):
        webhook(client, {"id": f"ex{n}", "type": "checkout.session.expired", "data": {"object": {
            "id": f"cs_{n}", "mode": "payment", "payment_status": "unpaid", "currency": "usd"}}})
    assert client.post("/api/checkout", json=body, headers=other).status_code == 201


def test_checkout_session_with_code_expires_with_reservation(monkeypatch):
    import stripe

    from app.services import coupons
    captured = {}
    monkeypatch.setattr(stripe.Coupon, "create", staticmethod(lambda **kw: {"id": "co"}))
    monkeypatch.setattr(stripe.checkout.Session, "create", staticmethod(lambda **kw: captured.update(kw) or {"id": "cs", "url": "u"}))

    class O:  # minimal order stand-in
        id, number, currency, discount_cents, coupon_code = 1, "NX-1", "USD", 100, "X"
        items = []
        customer = type("C", (), {"email": "a@b.c"})()

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_x")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_x")
    from app.config import reset_settings
    reset_settings()
    import time
    StripeGateway().create_checkout_session(O(), "s", "c")
    assert abs(captured["expires_at"] - (time.time() + coupons.RESERVATION_MINUTES * 60)) < 10
    reset_settings()


# ---------------------------------------------------------------- bundles
def _make_bundle(price=3000):
    a_id, _ = published_product("Budget Sheet", None, 1500)
    b_id, b_po = published_product("Cash Planner", None, 1800)
    bundle_id, bundle_po = published_product("Money Bundle", None, price)
    with SessionLocal() as db:
        for pid in (a_id, b_id):
            db.add(ProductRelation(product_id=bundle_id, related_id=pid, kind="bundle_item"))
        db.commit()
    return a_id, b_id, b_po, bundle_id, bundle_po


def test_bundle_checkout_grants_every_included_product(client, ceo, customer, monkeypatch):
    a_id, b_id, b_po, bundle_id, bundle_po = _make_bundle()
    page = client.get("/api/store/products/money-bundle").json()
    assert [x["title"] for x in page["bundle_items"]] == ["Budget Sheet", "Cash Planner"]
    assert all(x["relation"] != "bundle_item" for x in page["related"])

    monkeypatch.setattr(StripeGateway, "create_checkout_session", lambda self, o, s, c, **k: ("cs_b", "https://x.test"))
    r = client.post("/api/checkout", json={"items": [{"price_option_id": bundle_po}, {"price_option_id": b_po}]}, headers=customer)
    assert r.status_code == 400 and "already included" in r.json()["detail"]
    r = client.post("/api/checkout", json={"items": [{"price_option_id": bundle_po}]}, headers=customer)
    assert r.status_code == 201, r.text
    assert client.get("/api/account/library", headers=customer).json() == []  # nothing before payment
    webhook(client, {"id": "eb", "type": "checkout.session.completed", "data": {"object": {
        "id": "cs_b", "mode": "payment", "payment_status": "paid", "amount_total": 3000, "currency": "usd",
        "payment_intent": "pi_b"}}})
    titles = sorted(x["product"]["title"] for x in client.get("/api/account/library", headers=customer).json())
    assert titles == ["Budget Sheet", "Cash Planner", "Money Bundle"]
    r = webhook(client, {"id": "ebr", "type": "charge.refunded", "data": {"object": {"payment_intent": "pi_b", "amount_refunded": 3000}}})
    assert r.json()["outcome"] == "refunded"
    assert client.get("/api/account/library", headers=customer).json() == []  # a refund revokes the whole bundle


def test_bundle_not_sold_while_an_included_product_is_unavailable(client, customer, monkeypatch):
    a_id, _, _, _, bundle_po = _make_bundle()
    with SessionLocal() as db:
        db.get(Product, a_id).stage = Stage.archived
        db.commit()
    monkeypatch.setattr(StripeGateway, "create_checkout_session", lambda self, o, s, c, **k: ("cs_x", "https://x.test"))
    r = client.post("/api/checkout", json={"items": [{"price_option_id": bundle_po}]}, headers=customer)
    assert r.status_code == 400 and "unavailable" in r.json()["detail"]
    page = client.get("/api/store/products/money-bundle").json()
    assert [x["title"] for x in page["bundle_items"]] == ["Cash Planner"]
