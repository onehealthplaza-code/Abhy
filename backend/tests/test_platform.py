"""Auth/RBAC, AI agents, scoring, assistant, finance and storage safety."""
from __future__ import annotations

import io

import pytest

from app.models import Role
from app.services.ai.provider import set_provider_override
from app.services.scoring import FACTORS, confidence, score
from app.services.storage import LocalStorage, StorageError

from .conftest import PASSWORD, FakeProvider, auth, make_user


def test_register_login_me_and_validation(client):
    r = client.post("/api/auth/register", json={"email": "New@Example.com", "password": "short"})
    assert r.status_code == 422
    r = client.post("/api/auth/register", json={"email": "New@Example.com", "password": "long-enough-pass", "country": "fr"})
    assert r.status_code == 201 and r.json()["user"]["role"] == "customer" and r.json()["user"]["country"] == "FR"
    assert "nexora_session" in r.cookies or "set-cookie" in r.headers
    assert client.post("/api/auth/register", json={"email": "new@example.com", "password": "long-enough-pass"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "new@example.com", "password": "wrong-password"}).status_code == 401
    me = client.get("/api/auth/me")  # cookie session
    assert me.status_code == 200 and me.json()["is_staff"] is False


def test_login_rate_limited(client):
    for _ in range(10):
        client.post("/api/auth/login", json={"email": "x@y.io", "password": "nope-nope"})
    assert client.post("/api/auth/login", json={"email": "x@y.io", "password": "nope-nope"}).status_code == 429


def test_rbac(client, customer, editor, ceo):
    assert client.get("/api/admin/dashboard", headers=customer).status_code == 403
    assert client.get("/api/admin/products", headers=customer).status_code == 403
    assert client.get("/api/admin/dashboard").status_code == 401
    assert client.get("/api/admin/finance", headers=editor).status_code == 403
    assert client.get("/api/admin/users", headers=editor).status_code == 403
    assert client.get("/api/admin/dashboard", headers=ceo).status_code == 200
    make_user("admin@test.io", Role.admin)
    admin = auth(client, "admin@test.io")
    r = client.post("/api/admin/users", json={"email": "ceo2@test.io", "full_name": "Second", "role": "ceo",
                                              "password": PASSWORD}, headers=admin)
    assert r.status_code == 403
    r = client.post("/api/admin/users", json={"email": "fin@test.io", "full_name": "Fin", "role": "finance",
                                              "password": PASSWORD}, headers=admin)
    assert r.status_code == 201
    fin = auth(client, "fin@test.io")
    assert client.get("/api/admin/finance", headers=fin).status_code == 200
    assert client.post("/api/admin/products", json={"title": "No", "workspace": "books"}, headers=fin).status_code == 403
    # deactivated users lose access immediately
    client.patch(f"/api/admin/users/{r.json()['id']}", json={"is_active": False}, headers=admin)
    assert client.get("/api/admin/finance", headers=fin).status_code == 401


def test_agent_without_provider_is_blocked_and_logged(client, editor):
    pid = client.post("/api/admin/products", json={"title": "AI test", "workspace": "books"}, headers=editor).json()["id"]
    r = client.post(f"/api/admin/products/{pid}/ai/run", json={"task": "product_outline"}, headers=editor)
    assert r.status_code == 503 and "configured" in r.json()["detail"]["message"]
    runs = client.get(f"/api/admin/products/{pid}/ai", headers=editor).json()["runs"]
    assert runs[0]["status"] == "blocked"


def test_agent_draft_requires_human_apply_and_detects_conflicts(client, editor, ceo):
    fake = FakeProvider({"outline": "1. Intro\n2. Method"})
    set_provider_override(fake)
    pid = client.post("/api/admin/products", json={"title": "AI outline", "workspace": "books"}, headers=editor).json()["id"]
    run = client.post(f"/api/admin/products/{pid}/ai/run", json={"task": "product_outline"}, headers=editor).json()
    assert run["status"] == "awaiting_approval" and run["tokens_in"] == 1000 and run["cost_microusd"] > 0
    assert client.get(f"/api/admin/products/{pid}", headers=editor).json()["outline"] == ""  # not applied yet
    applied = client.post(f"/api/admin/products/{pid}/ai/runs/{run['id']}/apply", headers=editor)
    assert applied.status_code == 200 and applied.json()["product"]["outline"].startswith("1. Intro")
    assert client.post(f"/api/admin/products/{pid}/ai/runs/{run['id']}/apply", headers=editor).status_code == 409

    run2 = client.post(f"/api/admin/products/{pid}/ai/run", json={"task": "product_outline"}, headers=editor).json()
    lv = client.get(f"/api/admin/products/{pid}", headers=editor).json()["lock_version"]
    client.patch(f"/api/admin/products/{pid}", json={"lock_version": lv, "outline": "Human edit"}, headers=editor)
    conflict = client.post(f"/api/admin/products/{pid}/ai/runs/{run2['id']}/apply", headers=editor)
    assert conflict.status_code == 409
    assert client.get(f"/api/admin/products/{pid}", headers=editor).json()["outline"] == "Human edit"

    costs = client.get("/api/admin/dashboard", headers=ceo).json()["ai_costs"]
    assert costs["by_agent"][0]["agent"] == "product_creation" and costs["by_agent"][0]["runs"] == 2


def test_agent_budget_and_daily_limit(client, editor, ceo):
    set_provider_override(FakeProvider({"summary": "ok", "issues": []}))
    pid = client.post("/api/admin/products", json={"title": "Budget", "workspace": "books"}, headers=editor).json()["id"]
    assert client.put("/api/admin/agents/editorial", json={"enabled": True, "monthly_budget_cents": 1000,
                                                          "max_runs_per_day": 1, "requires_approval": False},
                      headers=editor).status_code == 403
    assert client.put("/api/admin/agents/editorial", json={"enabled": True, "monthly_budget_cents": 1000,
                                                          "max_runs_per_day": 1, "requires_approval": False},
                      headers=ceo).status_code == 200
    assert client.post(f"/api/admin/products/{pid}/ai/run", json={"task": "editorial_review"}, headers=editor).status_code == 201
    r = client.post(f"/api/admin/products/{pid}/ai/run", json={"task": "editorial_review"}, headers=editor)
    assert r.status_code == 503 and "limit" in r.json()["detail"]["message"]


def test_opportunity_scoring_is_explainable(client, editor):
    factors = {k: {"score": 5, "rationale": "r"} for k in FACTORS}
    s, breakdown = score(factors)
    assert s == 50.0 and len(breakdown) == 8
    best = {k: {"score": 0 if FACTORS[k]["invert"] else 10} for k in FACTORS}
    assert score(best)[0] == 100.0
    assert confidence("hypothesis", [{"url": "u", "published_at": "2026-01-01"}] * 5) == "low"
    assert confidence("verified", [{"url": "u", "published_at": "2026-01-01"}] * 3) == "high"

    r = client.post("/api/admin/opportunities", json={"title": "Verified idea", "factors": factors,
                                                      "evidence_type": "verified"}, headers=editor)
    assert r.status_code == 422  # verified needs sources
    r = client.post("/api/admin/opportunities", json={
        "title": "Verified idea", "factors": factors, "evidence_type": "verified", "workspace": "research_reports",
        "sources": [{"title": "Survey", "url": "https://example.org/s", "published_at": "2026-05-01"}]}, headers=editor)
    assert r.status_code == 201 and r.json()["confidence"] == "medium" and r.json()["score"] == 50.0
    bad = client.post("/api/admin/opportunities", json={"title": "Bad", "factors": {"demand_evidence": 11}}, headers=editor)
    assert bad.status_code == 422
    conv = client.post(f"/api/admin/opportunities/{r.json()['id']}/convert", headers=editor)
    assert conv.status_code == 201
    p = client.get(f"/api/admin/products/{conv.json()['product_id']}", headers=editor).json()
    assert p["stage"] == "research" and "https://example.org/s" in p["market_research"]


def test_executive_assistant_uses_data_and_admits_limits(client, ceo):
    r = client.post("/api/admin/assistant", json={"question": "Which products generated the highest net profit this month?"},
                    headers=ceo).json()
    assert r["supported"] and r["intent"] == "profit" and "No paid sales" in r["answer"]
    r = client.post("/api/admin/assistant", json={"question": "What is the weather in Lagos?"}, headers=ceo).json()
    assert r["supported"] is False and r["examples"]


def test_finance_multi_currency_and_forecast_separation(client, ceo):
    from datetime import date, datetime, timezone

    from app.db import SessionLocal
    from app.models import Order, OrderItem, OrderStatus, Product, User, Workspace

    make_user("eu@test.io", Role.customer, "FR")
    with SessionLocal() as db:
        cust = db.query(User).filter_by(email="eu@test.io").one()
        prod = Product(title="EUR product", slug="eur-product", workspace=Workspace.books)
        db.add(prod)
        db.flush()
        o = Order(number="EUR-1", customer_id=cust.id, status=OrderStatus.paid, currency="EUR", subtotal_cents=1000,
                  total_cents=1000, paid_at=datetime.now(timezone.utc), country="FR")
        o.items.append(OrderItem(product_id=prod.id, title="EUR product", license_type="personal", unit_price_cents=1000))
        db.add(o)
        db.commit()
    s = client.get("/api/admin/finance", headers=ceo).json()
    assert s["gross_sales_cents"] == 0 and s["unconverted_cents_by_currency"] == {"EUR": 1000}
    assert client.post("/api/admin/exchange-rates", json={"currency": "EUR", "rate_to_base": 1.1, "as_of": "2020-01-01",
                                                          "source": "Test bank"}, headers=ceo).status_code == 201
    s = client.get("/api/admin/finance", headers=ceo).json()
    assert s["gross_sales_cents"] == 1100 and s["unconverted_cents_by_currency"] == {}
    client.post("/api/admin/expenses", json={"category": "marketing", "description": "Plan", "amount_cents": 500,
                                             "incurred_on": date.today().isoformat(), "is_forecast": True}, headers=ceo)
    s = client.get("/api/admin/finance", headers=ceo).json()
    assert s["forecast_expenses_cents"] == 500 and s["operating_expenses_cents"] == 0


def test_storage_rejects_path_traversal(tmp_path):
    st = LocalStorage(tmp_path)
    with pytest.raises(StorageError):
        st.path_for("../../etc/passwd")
    key, size, _ = st.put("p", "../../evil.md", io.BytesIO(b"hi"), 100)
    assert ".." not in key and st.path_for(key).read_bytes() == b"hi"
    with pytest.raises(StorageError):
        st.put("p", "big.md", io.BytesIO(b"x" * 101), 100)


def test_calendar_recurrence(client, editor):
    client.post("/api/admin/calendar", json={"title": "Weekly review", "kind": "review", "starts_on": "2026-01-05",
                                             "recurrence": "weekly"}, headers=editor)
    client.post("/api/admin/calendar", json={"title": "Month end", "kind": "research", "starts_on": "2026-01-31",
                                             "recurrence": "monthly"}, headers=editor)
    ev = client.get("/api/admin/calendar", params={"start": "2026-02-01", "end": "2026-03-31"}, headers=editor).json()
    weekly = [e["date"] for e in ev if e["title"] == "Weekly review"]
    monthly = [e["date"] for e in ev if e["title"] == "Month end"]
    assert weekly[0] == "2026-02-02" and len(weekly) == 9
    assert monthly == ["2026-02-28", "2026-03-31"]


def test_campaign_activation_needs_approval_role(client, ceo):
    make_user("mkt@test.io", Role.marketing)
    mkt = auth(client, "mkt@test.io")
    c = client.post("/api/admin/campaigns", json={"code": "TEST-1", "name": "Test", "channel": "email"}, headers=mkt).json()
    assert client.post(f"/api/admin/campaigns/{c['id']}/status", params={"status": "active"}, headers=mkt).status_code == 403
    assert client.post(f"/api/admin/campaigns/{c['id']}/status", params={"status": "active"}, headers=ceo).status_code == 200


def test_anonymous_session_is_null_not_error(client):
    r = client.get("/api/auth/session")
    assert r.status_code == 200 and r.json() is None
