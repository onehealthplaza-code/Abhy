"""End-to-end product lifecycle: idea → published → purchased → delivered → refunded."""
from __future__ import annotations

import io

import pytest

from app.services.payments import StripeGateway

from .conftest import stripe_signed

QC = {"factual_accuracy": True, "originality": True, "copyright_cleared": True, "files_verified": True, "proofread": True}


def move(client, h, pid, stage, **kw):
    return client.post(f"/api/admin/products/{pid}/transition", json={"to_stage": stage, **kw}, headers=h)


def patch(client, h, pid, **fields):
    lv = client.get(f"/api/admin/products/{pid}", headers=h).json()["lock_version"]
    r = client.patch(f"/api/admin/products/{pid}", json={"lock_version": lv, **fields}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def build_publishable(client, editor, ceo, title="Cash Flow Field Guide", price=2500) -> dict:
    r = client.post("/api/admin/products", json={"title": title, "workspace": "books"}, headers=editor)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert move(client, editor, pid, "research").status_code == 200
    bad = move(client, editor, pid, "validation")
    assert bad.status_code == 422 and "Market research" in bad.json()["detail"]["problems"][0]
    patch(client, editor, pid, market_research="Interviews with 12 founders", target_market="Founders",
          customer_persona="First-time founder", outline="1. Basics\n2. Forecasting")
    for stage in ("validation", "outline", "production"):
        assert move(client, editor, pid, stage).status_code == 200, stage
    patch(client, editor, pid, content="# Chapter 1\nOriginal text.", description="A practical guide.")
    for stage in ("design", "quality_control"):
        assert move(client, editor, pid, stage).status_code == 200, stage
    r = move(client, editor, pid, "approval", checklist=QC)
    assert r.status_code == 422
    problems = " ".join(r.json()["detail"]["problems"])
    assert "deliverable" in problems and "price" in problems
    up = client.post(f"/api/admin/products/{pid}/files", data={"kind": "deliverable"},
                     files={"file": ("guide.md", io.BytesIO(b"# The full guide\n"), "text/markdown")}, headers=editor)
    assert up.status_code == 201, up.text
    pr = client.post(f"/api/admin/products/{pid}/prices", json={"name": "Personal", "price_cents": price}, headers=editor)
    assert pr.status_code == 201
    assert move(client, editor, pid, "approval", checklist={**QC, "proofread": False}).status_code == 422
    assert move(client, editor, pid, "approval", checklist=QC).status_code == 200
    denied = move(client, editor, pid, "published")
    assert denied.status_code == 422 and "CEO" in denied.json()["detail"]["message"]
    r = move(client, ceo, pid, "published", note="Approved")
    assert r.status_code == 200, r.text
    return r.json()


def test_full_lifecycle_purchase_delivery_refund(client, editor, ceo, customer, monkeypatch):
    product = build_publishable(client, editor, ceo)
    slug, pid = product["slug"], product["id"]
    assert product["stage"] == "published"

    # storefront shows it
    listing = client.get("/api/store/products", params={"q": "cash flow"}).json()
    assert [p["slug"] for p in listing["items"]] == [slug]
    detail = client.get(f"/api/store/products/{slug}").json()
    po_id = detail["price_options"][0]["id"]
    assert "files" not in detail  # deliverable storage keys never exposed publicly

    # published products are read-only
    lv = client.get(f"/api/admin/products/{pid}", headers=editor).json()["lock_version"]
    assert client.patch(f"/api/admin/products/{pid}", json={"lock_version": lv, "title": "X x"}, headers=editor).status_code == 409

    # checkout creates a pending order; the gateway call is mocked (no network)
    monkeypatch.setattr(StripeGateway, "create_checkout_session",
                        lambda self, order, s, c, **k: ("cs_test_123", "https://checkout.stripe.test/cs_test_123"))
    r = client.post("/api/checkout", json={"items": [{"price_option_id": po_id}]}, headers=customer)
    assert r.status_code == 201, r.text
    number = r.json()["order_number"]
    assert client.get(f"/api/account/orders/{number}", headers=customer).json()["status"] == "pending"

    # nothing is downloadable before confirmed payment
    assert client.get("/api/account/library", headers=customer).json() == []
    file_id = client.get(f"/api/admin/products/{pid}", headers=ceo).json()["files"][0]["id"]
    assert client.post(f"/api/account/files/{file_id}/download-link", headers=customer).status_code == 404

    session = {"id": "cs_test_123", "payment_status": "paid", "amount_total": 2500, "currency": "usd",
               "payment_intent": "pi_123"}
    # forged webhook is rejected
    body, headers = stripe_signed({"id": "evt_1", "type": "checkout.session.completed", "data": {"object": session}},
                                  secret="whsec_wrong")
    assert client.post("/api/payments/stripe/webhook", content=body, headers=headers).status_code == 400
    # amount mismatch never grants access
    body, headers = stripe_signed({"id": "evt_2", "type": "checkout.session.completed",
                                   "data": {"object": {**session, "amount_total": 1}}})
    assert client.post("/api/payments/stripe/webhook", content=body, headers=headers).json()["outcome"] == "amount_mismatch"
    assert client.get("/api/account/library", headers=customer).json() == []
    # genuine signed event marks paid and grants entitlement
    body, headers = stripe_signed({"id": "evt_3", "type": "checkout.session.completed", "data": {"object": session}})
    assert client.post("/api/payments/stripe/webhook", content=body, headers=headers).json()["outcome"] == "paid"
    assert client.post("/api/payments/stripe/webhook", content=body, headers=headers).json()["outcome"] == "duplicate"
    assert client.get(f"/api/account/orders/{number}", headers=customer).json()["status"] == "paid"

    lib = client.get("/api/account/library", headers=customer).json()
    assert len(lib) == 1 and lib[0]["files"][0]["id"] == file_id
    link = client.post(f"/api/account/files/{file_id}/download-link", headers=customer).json()
    dl = client.get(link["url"])
    assert dl.status_code == 200 and dl.content == b"# The full guide\n"
    assert "no-store" in dl.headers["cache-control"]
    assert client.get("/api/downloads/not-a-token").status_code == 401

    # buying again is refused
    assert client.post("/api/checkout", json={"items": [{"price_option_id": po_id}]}, headers=customer).status_code == 409

    # analytics reflect the real (non-sample) sale
    dash = client.get("/api/admin/dashboard", params={"include_sample": False}, headers=ceo).json()
    assert dash["summary"]["gross_sales_cents"] == 2500
    assert dash["summary"]["by_country"][0]["country"] == "DE"
    assert dash["pipeline"]["published"] == 1

    # verified buyer can review; review waits for moderation
    assert client.post(f"/api/store/products/{slug}/reviews", json={"rating": 5, "body": "Great"}, headers=customer).status_code == 201

    # refund request → provider refund webhook revokes access
    t = client.post("/api/account/tickets", json={"kind": "refund", "subject": "Refund please", "body": "Not for me",
                                                  "order_number": number}, headers=customer)
    assert t.status_code == 201
    body, headers = stripe_signed({"id": "evt_4", "type": "charge.refunded",
                                   "data": {"object": {"id": "ch_1", "payment_intent": "pi_123", "amount_refunded": 2500}}})
    assert client.post("/api/payments/stripe/webhook", content=body, headers=headers).json()["outcome"] == "refunded"
    assert client.get(link["url"]).status_code == 403
    assert client.get("/api/account/library", headers=customer).json() == []

    # audit trail recorded the key steps
    actions = {a["action"] for a in client.get("/api/admin/audit-logs", headers=ceo).json()}
    assert {"product.create", "product.transition", "product.file_upload", "order.checkout_started"} <= actions


def test_checkout_refuses_when_payments_not_configured(client, editor, ceo, customer, monkeypatch):
    product = build_publishable(client, editor, ceo)
    monkeypatch.delenv("STRIPE_SECRET_KEY")
    from app.config import reset_settings

    reset_settings()
    try:
        po_id = product["price_options"][0]["id"]
        r = client.post("/api/checkout", json={"items": [{"price_option_id": po_id}]}, headers=customer)
        assert r.status_code == 503 and "not configured" in r.json()["detail"]
    finally:
        monkeypatch.undo()
        reset_settings()


def test_sample_products_cannot_be_bought(client, editor, ceo, customer):
    product = build_publishable(client, editor, ceo)
    from app.db import SessionLocal
    from app.models import Product

    with SessionLocal() as db:
        db.get(Product, product["id"]).is_sample = True
        db.commit()
    r = client.post("/api/checkout", json={"items": [{"price_option_id": product["price_options"][0]["id"]}]}, headers=customer)
    assert r.status_code == 400 and "sample" in r.json()["detail"]


def test_unapproved_asset_blocks_publication(client, editor, ceo):
    r = client.post("/api/admin/products", json={"title": "Asset Gate Test", "workspace": "books"}, headers=editor)
    pid = r.json()["id"]
    a = client.post("/api/admin/assets", data={"title": "AI cover", "kind": "image", "source": "ai", "product_id": str(pid)},
                    headers=editor)
    assert a.status_code == 201
    from app.db import SessionLocal
    from app.models import Product, Stage

    with SessionLocal() as db:  # fast-forward to approval for this focused test
        p = db.get(Product, pid)
        p.stage = Stage.approval
        db.commit()
    client.post(f"/api/admin/products/{pid}/files", data={"kind": "deliverable"},
                files={"file": ("x.md", io.BytesIO(b"x"), "text/markdown")}, headers=editor)
    client.post(f"/api/admin/products/{pid}/prices", json={"name": "P", "price_cents": 100}, headers=editor)
    r = move(client, ceo, pid, "published")
    assert r.status_code == 422 and "AI cover" in r.json()["detail"]["problems"][0]
    aid = a.json()["id"]
    assert client.post(f"/api/admin/assets/{aid}/review", json={"decision": "approved"}, headers=editor).status_code == 422
    ok = client.post(f"/api/admin/assets/{aid}/review", json={"decision": "approved", "factual_accuracy_checked": True,
                                                             "originality_checked": True, "license_verified": True}, headers=editor)
    assert ok.status_code == 200
    assert move(client, ceo, pid, "published").status_code == 200


def test_archive_and_republish_bumps_version(client, editor, ceo):
    product = build_publishable(client, editor, ceo)
    pid = product["id"]
    assert move(client, ceo, pid, "archived").status_code == 200
    assert client.get(f"/api/store/products/{product['slug']}").status_code == 404
    assert move(client, editor, pid, "production").status_code == 200
    for stage in ("design", "quality_control"):
        assert move(client, editor, pid, stage).status_code == 200
    assert move(client, editor, pid, "approval", checklist=QC).status_code == 200
    r = move(client, ceo, pid, "published")
    assert r.json()["version"] == 2
    hist = client.get(f"/api/admin/products/{pid}/history", headers=ceo).json()
    assert [v["version"] for v in hist["versions"] if v["note"].startswith("Published")] == [2, 1]


def test_concurrent_edit_is_rejected(client, editor):
    pid = client.post("/api/admin/products", json={"title": "Concurrency", "workspace": "books"}, headers=editor).json()["id"]
    lv = client.get(f"/api/admin/products/{pid}", headers=editor).json()["lock_version"]
    assert client.patch(f"/api/admin/products/{pid}", json={"lock_version": lv, "subtitle": "A"}, headers=editor).status_code == 200
    stale = client.patch(f"/api/admin/products/{pid}", json={"lock_version": lv, "subtitle": "B"}, headers=editor)
    assert stale.status_code == 409


@pytest.mark.parametrize("name", ["evil.exe", "script.html", "noext"])
def test_disallowed_uploads(client, editor, name):
    pid = client.post("/api/admin/products", json={"title": "Upload test", "workspace": "books"}, headers=editor).json()["id"]
    r = client.post(f"/api/admin/products/{pid}/files", data={"kind": "deliverable"},
                    files={"file": (name, io.BytesIO(b"x"), "application/octet-stream")}, headers=editor)
    assert r.status_code == 400
