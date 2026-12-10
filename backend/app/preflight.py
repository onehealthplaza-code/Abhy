"""Go-live preflight: verifies the configuration against the real services, read-only.

    python -m app.preflight            # in production: docker compose -f docker-compose.prod.yml run --rm api python -m app.preflight

Nothing is created, charged or sent. Exit code 0 only when every required check passes.
"""
from __future__ import annotations

import smtplib
import sys

from sqlalchemy import text

from .config import get_settings

REQUIRED_STRIPE_EVENTS = {
    "checkout.session.completed", "checkout.session.async_payment_succeeded", "checkout.session.async_payment_failed",
    "checkout.session.expired", "charge.refunded", "customer.subscription.created", "customer.subscription.updated",
    "customer.subscription.deleted", "invoice.paid",
}

results: list[tuple[str, str, str]] = []  # (status, check, detail) — status: PASS | FAIL | WARN


def record(status: str, check: str, detail: str = "") -> None:
    results.append((status, check, detail))


def check_config(s) -> None:
    problems = s.validate_for_production()
    if problems:
        for p in problems:
            record("FAIL", "configuration", p)
    else:
        record("PASS", "configuration", "all production settings present")


def check_database() -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    import os

    from .db import SessionLocal

    try:
        with SessionLocal() as db:
            current = db.execute(text("select version_num from alembic_version")).scalar()
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cfg = Config(os.path.join(here, "alembic.ini"))
        cfg.set_main_option("script_location", os.path.join(here, "migrations"))
        head = ScriptDirectory.from_config(cfg).get_current_head()
        if current == head:
            record("PASS", "database", f"reachable, schema at latest migration {head}")
        else:
            record("FAIL", "database", f"schema at {current}, latest is {head}: run `alembic upgrade head`")
    except Exception as exc:  # noqa: BLE001
        record("FAIL", "database", f"{exc.__class__.__name__}: {exc}"[:300])


def check_ceo() -> None:
    from sqlalchemy import select

    from .db import SessionLocal
    from .models import Role, User

    try:
        with SessionLocal() as db:
            ceo = db.scalar(select(User).where(User.role == Role.ceo, User.is_active.is_(True)))
            sample = db.execute(text("select count(*) from products where is_sample and stage = 'published'")).scalar()
            published_policies = db.execute(text("select count(*) from policy_documents where is_published")).scalar()
            drafts = db.execute(text("select count(*) from policy_documents where is_published and "
                                     "(body like '%[DRAFT TEMPLATE%' or body like '%[NUMBER]%' or body like '%[LEGAL ENTITY%' "
                                     "or body like '%[REGISTERED ADDRESS]%' or body like '%[SUPPORT EMAIL]%')")).scalar()
        record("PASS" if ceo else "FAIL", "CEO account", "present" if ceo else "missing: run `python -m app.seed`")
        if ceo and not ceo.mfa_enabled:
            record("WARN", "CEO account", "two-factor authentication not set up yet (required at first sign-in)")
        record("WARN" if sample else "PASS", "sample data", f"{sample} published SAMPLE products — archive them before launch"
               if sample else "no published sample products")
        record("PASS" if published_policies else "WARN", "help pages", f"{published_policies} published" if published_policies
               else "no help/policy pages published (refund policy, terms, privacy)")
        if drafts:
            record("FAIL", "help pages", f"{drafts} published page(s) still contain template placeholders like [DRAFT TEMPLATE] or [NUMBER]")
    except Exception as exc:  # noqa: BLE001
        record("FAIL", "CEO account", f"{exc.__class__.__name__}"[:300])


def check_redis(s) -> None:
    if not s.redis_url:
        return
    from .security import get_redis

    try:
        r = get_redis()
        record("PASS" if r is not None and r.ping() else "FAIL", "redis", "reachable")
    except Exception as exc:  # noqa: BLE001
        record("FAIL", "redis", f"{exc.__class__.__name__}: {exc}"[:300])


def check_storage(s) -> None:
    from .services.storage import get_storage

    try:
        st = get_storage()
        if s.storage_backend == "s3":
            st.client.head_bucket(Bucket=st.bucket)
            try:
                pab = st.client.get_public_access_block(Bucket=st.bucket)["PublicAccessBlockConfiguration"]
                if not all(pab.values()):
                    record("FAIL", "storage", "S3 Block Public Access is not fully enabled on the bucket")
            except Exception:  # noqa: BLE001
                record("WARN", "storage", "could not read the bucket's Block Public Access setting; verify it is ON")
            record("PASS", "storage", f"S3 bucket {st.bucket} reachable")
        else:
            probe = st.root / ".preflight"
            probe.write_text("ok")
            probe.unlink()
            record("PASS", "storage", f"local directory {st.root} writable (back it up; see OPERATIONS.md)")
    except Exception as exc:  # noqa: BLE001
        record("FAIL", "storage", f"{exc.__class__.__name__}: {exc}"[:300])


def check_smtp(s) -> None:
    if not s.email_configured:
        return
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            if s.smtp_starttls:
                smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password or "")
        record("PASS", "email", f"SMTP {s.smtp_host}:{s.smtp_port} accepted the connection and login (nothing sent)")
    except Exception as exc:  # noqa: BLE001
        record("FAIL", "email", f"SMTP: {exc.__class__.__name__}: {exc}"[:300])


def check_stripe(s) -> None:
    if not s.payments_configured:
        return
    import stripe

    try:
        acct = stripe.Account.retrieve(api_key=s.stripe_secret_key)
        mode = "TEST" if s.stripe_secret_key.startswith("sk_test_") else "LIVE"
        record("PASS" if acct.get("charges_enabled") else "FAIL", "stripe",
               f"{mode} account {acct.get('id')} charges_enabled={acct.get('charges_enabled')}")
        url = f"{s.public_base_url.rstrip('/')}/api/payments/stripe/webhook"
        hooks = [w for w in stripe.WebhookEndpoint.list(api_key=s.stripe_secret_key, limit=100)["data"] if w["url"] == url]
        if not hooks:
            record("FAIL", "stripe webhook", f"no webhook endpoint for {url}")
        else:
            events = set(hooks[0]["enabled_events"])
            missing = sorted(REQUIRED_STRIPE_EVENTS - events) if "*" not in events else []
            record("FAIL" if missing else "PASS", "stripe webhook",
                   f"missing events: {', '.join(missing)}" if missing else f"{url} with all required events")
        if s.stripe_automatic_tax:
            try:
                settings = stripe.tax.Settings.retrieve(api_key=s.stripe_secret_key)
                record("PASS" if settings.get("status") == "active" else "FAIL", "stripe tax", f"status={settings.get('status')}")
            except Exception as exc:  # noqa: BLE001
                record("WARN", "stripe tax", f"could not read Stripe Tax settings: {exc.__class__.__name__}")
    except Exception as exc:  # noqa: BLE001
        record("FAIL", "stripe", f"{exc.__class__.__name__}: {exc}"[:300])


def check_ai(s) -> None:
    if not s.ai_configured:
        record("WARN", "AI provider", "not configured: AI drafting and AI support answers stay disabled")
        return
    import httpx

    try:
        r = httpx.get(f"{s.openai_base_url.rstrip('/')}/models", headers={"Authorization": f"Bearer {s.openai_api_key}"}, timeout=15)
        record("PASS" if r.status_code == 200 else "FAIL", "AI provider", f"HTTP {r.status_code} from model list")
    except Exception as exc:  # noqa: BLE001
        record("FAIL", "AI provider", f"{exc.__class__.__name__}"[:300])


def main() -> int:
    s = get_settings()
    check_config(s)
    check_database()
    check_ceo()
    check_redis(s)
    check_storage(s)
    check_smtp(s)
    check_stripe(s)
    check_ai(s)
    width = max(len(c) for _, c, _ in results)
    for status, check, detail in results:
        print(f"[{status}] {check.ljust(width)}  {detail}")
    fails = sum(1 for st, _, _ in results if st == "FAIL")
    print(f"\n{fails} failing check(s)." if fails else "\nAll required checks passed.")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
