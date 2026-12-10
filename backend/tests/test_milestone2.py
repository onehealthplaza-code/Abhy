"""Milestone 2: 2FA, password reset, email outbox, newsletter double opt-in, subscriptions + tax,
jobs, support assistant, S3 storage, observability, migrations."""
from __future__ import annotations

import re
import time
from datetime import timedelta

import pyotp
import pytest
from sqlalchemy import select

from app.config import reset_settings
from app.db import SessionLocal
from app.models import (
    AuditLog, EmailMessage, Entitlement, JobRun, NewsletterSubscriber, Order, OrderItem, OrderStatus, PolicyDocument,
    PriceOption, Product, ProductFile, Role, Stage, Subscription, User, Workspace, utcnow,
)
from app.services.payments import StripeGateway

from .conftest import PASSWORD, FakeProvider, auth, make_user, stripe_signed


@pytest.fixture
def setenv(monkeypatch):
    def _set(**kw):
        for k, v in kw.items():
            monkeypatch.setenv(k, v)
        reset_settings()
    yield _set
    monkeypatch.undo()
    reset_settings()


def outbox(kind: str | None = None) -> list[EmailMessage]:
    with SessionLocal() as db:
        q = select(EmailMessage).order_by(EmailMessage.id)
        if kind:
            q = q.where(EmailMessage.kind == kind)
        return list(db.scalars(q))


def token_from(body: str, param: str = "token") -> str:
    return re.search(rf"[?&]{param}=([A-Za-z0-9_\-%]+)", body).group(1)


# ---------------------------------------------------------------- two-factor authentication
def enable_mfa(client, h) -> str:
    r = client.post("/api/auth/mfa/setup", headers=h)
    assert r.status_code == 200, r.text
    secret = r.json()["secret"]
    assert r.json()["otpauth_uri"].startswith("otpauth://totp/")
    assert client.post("/api/auth/mfa/enable", json={"code": "000000"}, headers=h).status_code == 400
    r = client.post("/api/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["mfa_enabled"] is True
    return secret


def test_mfa_login_flow_and_session_revocation(client, ceo):
    time.sleep(1.1)  # tokens issued in an earlier second than the revocation become invalid
    secret = enable_mfa(client, ceo)
    assert client.get("/api/auth/me", headers=ceo).status_code == 401  # old session signed out

    r = client.post("/api/auth/login", json={"email": "ceo@test.io", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["mfa_required"] is True
    assert "access_token" not in r.json() and "nexora_session" not in r.cookies
    mfa_token = r.json()["mfa_token"]
    assert client.post("/api/auth/mfa/verify", json={"mfa_token": mfa_token, "code": "123456"}).status_code == 401
    r = client.post("/api/auth/mfa/verify", json={"mfa_token": mfa_token, "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/admin/dashboard", headers=h).status_code == 200
    # an mfa token is not an access token
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {mfa_token}"}).status_code == 401


def test_staff_mfa_enforced_and_admin_reset(client, setenv):
    setenv(REQUIRE_STAFF_MFA="true")
    make_user("ceo@test.io", Role.ceo)
    make_user("editor@test.io", Role.editor)
    ceo = auth(client, "ceo@test.io")
    ed = auth(client, "editor@test.io")
    r = client.get("/api/admin/products", headers=ed)
    assert r.status_code == 403 and "Two-factor" in r.json()["detail"]
    assert client.get("/api/auth/me", headers=ed).json()["mfa_setup_required"] is True
    secret = enable_mfa(client, ed)
    r = client.post("/api/auth/login", json={"email": "editor@test.io", "password": PASSWORD})
    r = client.post("/api/auth/mfa/verify", json={"mfa_token": r.json()["mfa_token"], "code": pyotp.TOTP(secret).now()})
    ed = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/admin/products", headers=ed).status_code == 200
    # staff cannot switch 2FA off while it is mandatory
    assert client.post("/api/auth/mfa/disable", json={"password": PASSWORD, "code": pyotp.TOTP(secret).now()},
                       headers=ed).status_code == 403
    # CEO (who must set up 2FA too) resets the editor's lost authenticator
    ceo_secret = enable_mfa(client, ceo)
    r = client.post("/api/auth/login", json={"email": "ceo@test.io", "password": PASSWORD})
    r = client.post("/api/auth/mfa/verify", json={"mfa_token": r.json()["mfa_token"], "code": pyotp.TOTP(ceo_secret).now()})
    ceo = {"Authorization": f"Bearer {r.json()['access_token']}"}
    with SessionLocal() as db:
        ed_id = db.scalar(select(User.id).where(User.email == "editor@test.io"))
    r = client.post(f"/api/admin/users/{ed_id}/reset-mfa", headers=ceo)
    assert r.status_code == 200 and r.json()["mfa_enabled"] is False
    r = client.post("/api/auth/login", json={"email": "editor@test.io", "password": PASSWORD})
    assert "access_token" in r.json()  # password-only again, then forced to set up 2FA


def test_customer_can_disable_mfa(client, customer):
    secret = enable_mfa(client, customer)
    r = client.post("/api/auth/login", json={"email": "buyer@test.io", "password": PASSWORD})
    r = client.post("/api/auth/mfa/verify", json={"mfa_token": r.json()["mfa_token"], "code": pyotp.TOTP(secret).now()})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.post("/api/auth/mfa/disable", json={"password": "wrong-password", "code": pyotp.TOTP(secret).now()},
                       headers=h).status_code == 400
    r = client.post("/api/auth/mfa/disable", json={"password": PASSWORD, "code": pyotp.TOTP(secret).now()}, headers=h)
    assert r.status_code == 200 and r.json()["user"]["mfa_enabled"] is False


# ---------------------------------------------------------------- passwords
def test_password_reset_flow(client, customer):
    same = client.post("/api/auth/password/forgot", json={"email": "nobody@test.io"})
    r = client.post("/api/auth/password/forgot", json={"email": "BUYER@test.io"})
    assert r.status_code == same.status_code == 200 and r.json() == same.json()  # no account enumeration
    msgs = outbox("password_reset")
    assert len(msgs) == 1 and msgs[0].to_email == "buyer@test.io"
    assert msgs[0].status == "not_configured"  # SMTP not configured: recorded honestly, nothing claimed as sent
    token = token_from(msgs[0].body_text)
    time.sleep(1.1)
    assert client.post("/api/auth/password/reset", json={"token": "x" * 30, "password": "Another-Pass-77"}).status_code == 400
    r = client.post("/api/auth/password/reset", json={"token": token, "password": "Another-Pass-77"})
    assert r.status_code == 200, r.text
    assert client.post("/api/auth/password/reset", json={"token": token, "password": "Third-Pass-777"}).status_code == 400
    assert client.get("/api/auth/me", headers=customer).status_code == 401  # all sessions revoked
    assert client.post("/api/auth/login", json={"email": "buyer@test.io", "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "buyer@test.io", "password": "Another-Pass-77"}).status_code == 200
    # the admin outbox never shows the reset link
    make_user("ceo@test.io", Role.ceo)
    ceo = auth(client, "ceo@test.io")
    shown = client.get("/api/admin/emails", headers=ceo).json()["messages"][0]
    assert token not in shown["body"]


def test_expired_reset_token_rejected(client, customer):
    client.post("/api/auth/password/forgot", json={"email": "buyer@test.io"})
    token = token_from(outbox("password_reset")[0].body_text)
    from app.models import PasswordResetToken
    with SessionLocal() as db:
        for t in db.scalars(select(PasswordResetToken)):
            t.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert client.post("/api/auth/password/reset", json={"token": token, "password": "Another-Pass-77"}).status_code == 400


def test_password_change(client, customer):
    assert client.post("/api/auth/password/change", json={"current_password": "nope", "new_password": "Brand-New-Pass-1"},
                       headers=customer).status_code == 400
    r = client.post("/api/auth/password/change", json={"current_password": PASSWORD, "new_password": "Brand-New-Pass-1"},
                    headers=customer)
    assert r.status_code == 200 and r.json()["access_token"]


# ---------------------------------------------------------------- newsletter
def test_newsletter_double_opt_in_and_unsubscribe(client, ceo):
    assert client.post("/api/store/newsletter", json={"email": "Reader@Test.io"}).status_code == 201
    assert client.get("/api/admin/subscribers", headers=ceo).json()["count"] == 0  # unconfirmed is not a subscriber
    token = token_from(outbox("newsletter_confirm")[0].body_text)
    assert client.post("/api/store/newsletter/confirm", json={"token": "bogus-token-123"}).status_code == 400
    assert client.post("/api/store/newsletter/confirm", json={"token": token}).status_code == 200
    assert client.get("/api/admin/subscribers", headers=ceo).json()["count"] == 1
    from app.services.email import unsubscribe_sig
    assert client.post("/api/store/newsletter/unsubscribe", json={"email": "reader@test.io", "sig": "0" * 32}).status_code == 400
    r = client.post("/api/store/newsletter/unsubscribe", json={"email": "reader@test.io", "sig": unsubscribe_sig("reader@test.io")})
    assert r.status_code == 200
    counts = client.get("/api/admin/subscribers", headers=ceo).json()
    assert counts["count"] == 0 and counts["unsubscribed"] == 1


# ---------------------------------------------------------------- subscriptions & tax
def published_product(title="Monthly Templates", interval: str | None = "month", price=1500) -> tuple[int, int]:
    with SessionLocal() as db:
        p = Product(slug=title.lower().replace(" ", "-"), title=title, workspace=Workspace.financial_templates,
                    stage=Stage.published, published_at=utcnow(), description="Fresh spreadsheet templates every month.")
        db.add(p)
        db.flush()
        po = PriceOption(product_id=p.id, name="Monthly" if interval else "Personal", price_cents=price,
                         currency="USD", billing_interval=interval)
        db.add(po)
        db.add(ProductFile(product_id=p.id, kind="deliverable", filename="pack.xlsx", storage_key="products/x/pack.xlsx",
                           mime_type="application/octet-stream", size_bytes=1, sha256="0" * 64))
        db.commit()
        return p.id, po.id


def webhook(client, event: dict):
    body, headers = stripe_signed(event)
    return client.post("/api/payments/stripe/webhook", content=body, headers=headers)


def test_subscription_lifecycle_with_tax(client, ceo, customer, monkeypatch):
    pid, po_id = published_product()
    _, one_time_po = published_product("Cash Guide", None, 900)
    calls = {}

    def fake_session(self, order, s, c, interval=None):
        calls["interval"] = interval
        return "cs_sub_1", "https://checkout.stripe.test/cs_sub_1"

    monkeypatch.setattr(StripeGateway, "create_checkout_session", fake_session)
    mixed = client.post("/api/checkout", json={"items": [{"price_option_id": po_id}, {"price_option_id": one_time_po}]},
                        headers=customer)
    assert mixed.status_code == 400 and "on its own" in mixed.json()["detail"]
    r = client.post("/api/checkout", json={"items": [{"price_option_id": po_id}]}, headers=customer)
    assert r.status_code == 201, r.text
    number = r.json()["order_number"]
    assert calls["interval"] == "month"

    # Stripe may deliver subscription.created before checkout.session.completed: retried, not dropped
    sub_obj = {"id": "sub_1", "object": "subscription", "status": "active", "customer": "cus_1",
               "cancel_at_period_end": False, "metadata": {"order_id": "1"},
               "items": {"data": [{"current_period_end": int(time.time()) + 30 * 86400}]}}
    assert webhook(client, {"id": "evt_0", "type": "customer.subscription.created", "data": {"object": sub_obj}}).status_code == 409

    # tax is on top of the price: amount_total - amount_tax must equal the order total
    session = {"id": "cs_sub_1", "object": "checkout.session", "mode": "subscription", "payment_status": "paid",
               "amount_total": 1785, "currency": "usd", "total_details": {"amount_tax": 285},
               "subscription": "sub_1", "customer": "cus_1"}
    bad = webhook(client, {"id": "evt_bad", "type": "checkout.session.completed",
                           "data": {"object": {**session, "total_details": {"amount_tax": 0}}}})
    assert bad.json()["outcome"] == "amount_mismatch"
    assert client.get(f"/api/account/orders/{number}", headers=customer).json()["status"] == "pending"
    r = webhook(client, {"id": "evt_1", "type": "checkout.session.completed", "data": {"object": session}})
    assert r.json()["outcome"] == "paid", r.text
    order = client.get(f"/api/account/orders/{number}", headers=customer).json()
    assert order["status"] == "paid" and order["tax_cents"] == 285 and order["kind"] == "subscription_initial"
    assert outbox("receipt")[0].to_email == "buyer@test.io"
    assert len(client.get("/api/account/library", headers=customer).json()) == 1

    # the early event is redelivered and now applies
    r = webhook(client, {"id": "evt_0", "type": "customer.subscription.created", "data": {"object": sub_obj}})
    assert r.json()["outcome"] == "subscription_active"
    subs = client.get("/api/account/subscriptions", headers=customer).json()
    assert subs[0]["status"] == "active" and subs[0]["current_period_end"] and subs[0]["interval"] == "month"
    fin = client.get("/api/admin/finance", headers=ceo).json()
    assert fin["subscription"]["mrr_cents"] == 1500 and fin["subscription"]["arr_cents"] == 18000
    assert fin["tax_collected_cents"] == 285
    assert fin["net_sales_cents"] == 1500  # tax is not revenue

    # renewal invoice (newer API shape: parent.subscription_details)
    inv = {"id": "in_2", "object": "invoice", "billing_reason": "subscription_cycle", "amount_paid": 1785,
           "currency": "usd", "total_taxes": [{"amount": 285}],
           "parent": {"subscription_details": {"subscription": "sub_1"}}}
    assert webhook(client, {"id": "evt_2", "type": "invoice.paid", "data": {"object": inv}}).json()["outcome"] == "renewal_paid"
    assert webhook(client, {"id": "evt_2b", "type": "invoice.paid", "data": {"object": inv}}).json()["outcome"] == "duplicate_invoice"
    orders = client.get("/api/account/orders", headers=customer).json()
    renewal = [o for o in orders if o["kind"] == "subscription_renewal"]
    assert len(renewal) == 1 and renewal[0]["total_cents"] == 1500 and renewal[0]["tax_cents"] == 285
    # first invoice is ignored (already handled through checkout)
    first = {**inv, "id": "in_1", "billing_reason": "subscription_create"}
    assert webhook(client, {"id": "evt_3", "type": "invoice.paid", "data": {"object": first}}).json()["outcome"] == "ignored"

    # cancellation at period end keeps access; deletion ends it
    upd = {**sub_obj, "cancel_at_period_end": True}
    webhook(client, {"id": "evt_4", "type": "customer.subscription.updated", "data": {"object": upd}})
    assert client.get("/api/account/subscriptions", headers=customer).json()[0]["cancel_at_period_end"] is True
    assert len(client.get("/api/account/library", headers=customer).json()) == 1
    assert client.get("/api/admin/finance", headers=ceo).json()["subscription"]["mrr_cancelling_cents"] == 1500
    r = webhook(client, {"id": "evt_5", "type": "customer.subscription.deleted",
                         "data": {"object": {**upd, "status": "canceled"}}})
    assert r.json()["outcome"] == "subscription_canceled"
    assert client.get("/api/account/library", headers=customer).json() == []
    assert client.get("/api/admin/finance", headers=ceo).json()["subscription"]["mrr_cents"] == 0


def test_cancel_subscription_endpoint_uses_provider_result(client, customer, monkeypatch):
    pid, po_id = published_product()
    with SessionLocal() as db:
        cust = db.scalar(select(User).where(User.email == "buyer@test.io"))
        sub = Subscription(customer_id=cust.id, product_id=pid, price_option_id=po_id, provider_subscription_id="sub_9",
                           provider_customer_id="cus_9", status="active", interval="month", amount_cents=1500,
                           currency="USD")
        db.add(sub)
        db.commit()
        sid = sub.id
    monkeypatch.setattr(StripeGateway, "set_cancel_at_period_end",
                        lambda self, sub_id, cancel: {"cancel_at_period_end": cancel, "status": "active"})
    monkeypatch.setattr(StripeGateway, "create_portal_session", lambda self, cus, ret: f"https://billing.stripe.test/{cus}")
    r = client.post(f"/api/account/subscriptions/{sid}/cancel", json={"cancel": True}, headers=customer)
    assert r.status_code == 200 and r.json()["cancel_at_period_end"] is True and r.json()["has_access"] is True
    assert client.post("/api/account/billing-portal", headers=customer).json()["url"].endswith("cus_9")
    make_user("other@test.io", Role.customer)
    other = auth(client, "other@test.io")
    assert client.post(f"/api/account/subscriptions/{sid}/cancel", json={"cancel": True}, headers=other).status_code == 404


def test_refund_with_tax_records_pre_tax_share(client, ceo, customer, monkeypatch):
    _, po = published_product("Tax Guide", None, 1000)
    monkeypatch.setattr(StripeGateway, "create_checkout_session", lambda self, o, s, c, **k: ("cs_t", "https://x.test"))
    number = client.post("/api/checkout", json={"items": [{"price_option_id": po}]}, headers=customer).json()["order_number"]
    webhook(client, {"id": "e1", "type": "checkout.session.completed", "data": {"object": {
        "id": "cs_t", "mode": "payment", "payment_status": "paid", "amount_total": 1200, "currency": "usd",
        "total_details": {"amount_tax": 200}, "payment_intent": "pi_t"}}})
    r = webhook(client, {"id": "e2", "type": "charge.refunded", "data": {"object": {"payment_intent": "pi_t", "amount_refunded": 600}}})
    assert r.json()["outcome"] == "partially_refunded"
    assert client.get(f"/api/account/orders/{number}", headers=customer).json()["refunded_cents"] == 500
    r = webhook(client, {"id": "e3", "type": "charge.refunded", "data": {"object": {"payment_intent": "pi_t", "amount_refunded": 1200}}})
    assert r.json()["outcome"] == "refunded"


# ---------------------------------------------------------------- jobs
def test_jobs_cart_recovery_expiry_retention(client, ceo):
    _, po = published_product("Recovery Pack", None, 700)
    with SessionLocal() as db:
        opted = User(email="opted@test.io", role=Role.customer, password_hash="x", marketing_opt_in=True)
        quiet = User(email="quiet@test.io", role=Role.customer, password_hash="x", marketing_opt_in=False)
        db.add_all([opted, quiet])
        db.flush()
        pid = db.get(PriceOption, po).product_id

        def order(u, hours, number):
            o = Order(number=number, customer_id=u.id, currency="USD", subtotal_cents=700, total_cents=700,
                      discount_cents=0, status=OrderStatus.pending, created_at=utcnow() - timedelta(hours=hours))
            o.items.append(OrderItem(product_id=pid, price_option_id=po, title="Recovery Pack", license_type="personal",
                                     unit_price_cents=700, quantity=1))
            db.add(o)

        order(opted, 2, "NX-A")      # eligible
        order(quiet, 2, "NX-B")      # not opted in
        order(opted, 0.2, "NX-C")    # too recent
        order(opted, 60, "NX-D")     # stale -> expired
        db.add(AuditLog(action="old.thing", entity_type="x", created_at=utcnow() - timedelta(days=4000)))
        db.commit()

    jobs = client.get("/api/admin/jobs", headers=ceo).json()
    assert {j["name"] for j in jobs["jobs"]} == {"cart_recovery", "expire_stale_orders", "retention_purge"}
    r = client.post("/api/admin/jobs/cart_recovery/run", headers=ceo)
    assert r.json()["status"] == "completed"
    mails = outbox("cart_recovery")
    assert [m.to_email for m in mails] == ["opted@test.io"]
    assert "unsubscribe" in mails[0].body_text.lower()
    client.post("/api/admin/jobs/cart_recovery/run", headers=ceo)
    assert len(outbox("cart_recovery")) == 1  # never twice

    assert client.post("/api/admin/jobs/expire_stale_orders/run", headers=ceo).json()["result"]["orders_canceled"] == 1
    res = client.post("/api/admin/jobs/retention_purge/run", headers=ceo).json()["result"]
    assert res["audit_logs_deleted"] == 1
    with SessionLocal() as db:
        assert db.scalar(select(Order).where(Order.number == "NX-D")).status == OrderStatus.canceled
        assert db.scalar(select(JobRun).where(JobRun.job == "retention_purge")).status == "completed"
    assert client.post("/api/admin/jobs/nope/run", headers=ceo).status_code == 404


def test_late_payment_on_expired_order_still_grants_access(client, customer, monkeypatch):
    _, po = published_product("Late Pack", None, 500)
    monkeypatch.setattr(StripeGateway, "create_checkout_session", lambda self, o, s, c, **k: ("cs_late", "https://x.test"))
    number = client.post("/api/checkout", json={"items": [{"price_option_id": po}]}, headers=customer).json()["order_number"]
    with SessionLocal() as db:
        db.scalar(select(Order).where(Order.number == number)).status = OrderStatus.canceled
        db.commit()
    r = webhook(client, {"id": "e_late", "type": "checkout.session.completed", "data": {"object": {
        "id": "cs_late", "mode": "payment", "payment_status": "paid", "amount_total": 500, "currency": "usd"}}})
    assert r.json()["outcome"] == "paid"


# ---------------------------------------------------------------- support assistant & help centre
def test_support_assistant_grounded_and_safe(client, editor, ceo):
    with SessionLocal() as db:
        db.add(PolicyDocument(slug="refund-policy", title="Refund policy", is_published=True,
                              body="You can request a refund within 14 days from Account Support."))
        db.add(PolicyDocument(slug="secret-draft", title="Draft pricing", is_published=False,
                              body="Internal draft: refund window will become 60 days."))
        p = Product(slug="pro-guide", title="Pro Guide", workspace=Workspace.books, stage=Stage.published,
                    description="A guide to forecasting.", content="PAIDCONTENTMARKER chapter text")
        db.add(p)
        db.commit()

    assert [d["slug"] for d in client.get("/api/store/policies").json()] == ["refund-policy"]
    assert client.get("/api/store/policies/secret-draft").status_code == 404

    r = client.post("/api/store/support/ask", json={"question": "How long is the refund window?"}).json()
    assert r["mode"] == "passages"  # no AI configured: shows approved passages, never an invented answer
    assert [s["id"] for s in r["sources"]] == ["policy:refund-policy"]
    assert "60 days" not in str(r)
    assert r["handoff"]  # refund questions are pointed to a human ticket

    assert client.post("/api/store/support/ask", json={"question": "PAIDCONTENTMARKER"}).json()["mode"] == "no_match"

    from app.services.ai.provider import set_provider_override
    set_provider_override(FakeProvider({"answer": "Refunds can be requested within 14 days.",
                                        "source_ids": ["policy:refund-policy"], "needs_human": False}))
    r = client.post("/api/store/support/ask", json={"question": "refund window?"}).json()
    assert r["mode"] == "ai" and r["cited"] == ["policy:refund-policy"] and r["needs_human"] is True
    set_provider_override(FakeProvider({"answer": "Refunds within 90 days.", "source_ids": ["policy:made-up"],
                                        "needs_human": False}))
    r = client.post("/api/store/support/ask", json={"question": "refund window?"}).json()
    assert r["mode"] == "passages" and r["ai_status"] == "uncited_answer_discarded"

    # admin CRUD with permissions
    page = {"slug": "faq", "title": "FAQ", "body": "Answers.", "is_published": True}
    assert client.post("/api/admin/policies", json=page, headers=editor).status_code == 403
    r = client.post("/api/admin/policies", json=page, headers=ceo)
    assert r.status_code == 201
    assert client.post("/api/admin/policies", json=page, headers=ceo).status_code == 409
    assert client.put(f"/api/admin/policies/{r.json()['id']}", json={**page, "is_published": False}, headers=ceo).status_code == 200
    assert client.get("/api/store/policies/faq").status_code == 404


# ---------------------------------------------------------------- S3 storage
def test_s3_storage_presigned_redirect(setenv):
    import io

    import boto3
    from moto import mock_aws

    from app.services.storage import StorageError, get_storage, reset_storage

    setenv(STORAGE_BACKEND="s3", S3_BUCKET="nexora-test-files", S3_REGION="us-east-1",
           AWS_ACCESS_KEY_ID="testing", AWS_SECRET_ACCESS_KEY="testing")
    reset_storage()
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="nexora-test-files")
        st = get_storage()
        key, size, digest = st.put("products/1/deliverable", "../../evil name.pdf", io.BytesIO(b"%PDF-1.4 data"), 1000)
        assert key.startswith("products/1/deliverable/") and ".." not in key and size == 13
        resp = st.response(key, "application/pdf", "guide.pdf")
        assert resp.status_code == 302
        loc = resp.headers["location"]
        assert "nexora-test-files" in loc and ("X-Amz-Expires=60" in loc or "Expires=" in loc)
        with pytest.raises(StorageError):
            st.put("p", "big.pdf", io.BytesIO(b"x" * 2000), 1000)
        with pytest.raises(StorageError):
            st.response("products/missing.pdf", "application/pdf")
        st.delete(key)
        assert not st.exists(key)
    reset_storage()


# ---------------------------------------------------------------- observability & status
def test_request_id_and_status(client, ceo):
    r = client.get("/api/health", headers={"X-Request-ID": "abc12345-req"})
    assert r.headers["x-request-id"] == "abc12345-req"
    assert len(client.get("/api/health", headers={"X-Request-ID": "bad id!"}).headers["x-request-id"]) == 32
    st = client.get("/api/admin/system/status", headers=ceo).json()
    assert st["email"]["configured"] is False and st["storage"]["backend"] == "local"


# ---------------------------------------------------------------- migrations
def test_migrations_match_models():
    """alembic upgrade head on an empty database produces exactly the schema the models describe."""
    import os

    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine, text

    from app.db import Base

    base_url = os.environ["DATABASE_URL"]
    admin = create_engine(base_url.rsplit("/", 1)[0] + "/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text("DROP DATABASE IF EXISTS nexora_migcheck"))
        c.execute(text("CREATE DATABASE nexora_migcheck"))
    url = base_url.rsplit("/", 1)[0] + "/nexora_migcheck"
    try:
        cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
        cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "migrations"))
        cfg.attributes["url"] = url
        command.upgrade(cfg, "head")
        eng = create_engine(url)
        with eng.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
        eng.dispose()
        assert diff == [], diff
        command.downgrade(cfg, "base")
    finally:
        with admin.connect() as c:
            c.execute(text("DROP DATABASE IF EXISTS nexora_migcheck WITH (FORCE)"))
        admin.dispose()
