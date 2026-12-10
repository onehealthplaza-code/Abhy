from __future__ import annotations

import hashlib
import hmac
import json
import os
import tempfile
import time

import pytest

os.environ.update(
    DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://nexora:nexora@localhost:5432/nexora_test"),
    STORAGE_DIR=tempfile.mkdtemp(prefix="nexora-test-"),
    STRIPE_SECRET_KEY="sk_test_not_used_network_is_mocked",
    STRIPE_WEBHOOK_SECRET="whsec_test_secret",
    NEXORA_SECRET_KEY="test-secret-key-that-is-long-enough-123456",
)
os.environ.pop("OPENAI_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import reset_settings  # noqa: E402
from app.db import Base, SessionLocal, get_engine, reset_engine  # noqa: E402

reset_settings()
reset_engine()

from app import models  # noqa: E402,F401
from app.main import create_app  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.security import hash_password, reset_all_limiters  # noqa: E402
from app.services.ai.agents import ensure_agents  # noqa: E402
from app.services.ai.provider import set_provider_override  # noqa: E402

PASSWORD = "Correct-Horse-Battery-9"


@pytest.fixture(scope="session", autouse=True)
def schema():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    Base.metadata.create_all(engine)
    # record the schema as being at the latest migration (as `alembic upgrade head` would)
    from alembic import command
    from alembic.config import Config

    here = os.path.dirname(__file__)
    cfg = Config(os.path.join(here, "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "..", "migrations"))
    cfg.attributes["url"] = os.environ["DATABASE_URL"]
    command.stamp(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def clean_db():
    engine = get_engine()
    names = ", ".join(f'"{t.name}"' for t in reversed(Base.metadata.sorted_tables))
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    with SessionLocal() as db:
        ensure_agents(db)
    reset_all_limiters()
    set_provider_override(None)
    yield
    set_provider_override(None)


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def make_user(email: str, role: Role, country: str | None = None) -> User:
    with SessionLocal() as db:
        u = User(email=email, full_name=email.split("@")[0].title(), role=role, password_hash=hash_password(PASSWORD),
                 country=country)
        db.add(u)
        db.commit()
        return u


def auth(client: TestClient, email: str) -> dict:
    r = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    client.cookies.clear()  # use explicit bearer tokens so several identities can share one client
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def ceo(client):
    make_user("ceo@test.io", Role.ceo)
    return auth(client, "ceo@test.io")


@pytest.fixture
def editor(client):
    make_user("editor@test.io", Role.editor)
    return auth(client, "editor@test.io")


@pytest.fixture
def customer(client):
    make_user("buyer@test.io", Role.customer, "DE")
    return auth(client, "buyer@test.io")


def stripe_signed(payload: dict, secret: str = "whsec_test_secret") -> tuple[bytes, dict]:
    body = json.dumps(payload).encode()
    ts = int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return body, {"stripe-signature": f"t={ts},v1={sig}", "content-type": "application/json"}


class FakeProvider:
    """Test double for the AI provider interface (no network)."""

    name = "fake"

    def __init__(self, data: dict, tokens: tuple[int, int] = (1000, 500)):
        self.data = data
        self.tokens = tokens
        self.calls = 0

    def complete(self, system, prompt, schema=None):
        from app.services.ai.provider import AIResult

        self.calls += 1
        return AIResult(text=json.dumps(self.data), data=self.data, tokens_in=self.tokens[0],
                        tokens_out=self.tokens[1], model="fake-model", provider="fake")


@pytest.fixture(autouse=True)
def totp_clock(monkeypatch):
    """Authenticator codes are accepted once (replay guard), so each `pyotp.TOTP(...).now()` in a test
    moves a shared fake clock on by one 30-second step, like a person waiting for the next code."""
    import pyotp
    from datetime import datetime, timedelta, timezone

    from app import security

    clock = {"t": datetime.now(timezone.utc)}

    def fresh(self):
        clock["t"] += timedelta(seconds=30)
        return self.at(clock["t"])

    monkeypatch.setattr(pyotp.TOTP, "now", fresh)
    monkeypatch.setattr(security, "_now", lambda: clock["t"])
    return clock
