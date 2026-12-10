"""Scheduled maintenance jobs.

    python -m app.jobs all              # run every job once
    python -m app.jobs cart_recovery    # run one job
    python -m app.jobs all --loop 900   # worker mode: repeat every 15 minutes

Each run is recorded in `job_runs` (visible in Governance → Jobs) with its real result or error.
"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import timedelta
from typing import Callable

from sqlalchemy import delete, exists, select, update
from sqlalchemy.orm import Session, aliased

from .db import SessionLocal
from .models import (
    AuditLog, DownloadEvent, Entitlement, JobRun, Order, OrderItem, OrderStatus, PasswordResetToken, PaymentEvent,
    SystemSetting, User, utcnow,
)
from .services import email as mail

log = logging.getLogger("nexora.jobs")

RETENTION_DEFAULTS = {"audit_log_days": 2555, "download_log_days": 730, "abandoned_order_days": 90}


def cart_recovery(db: Session) -> dict:
    """One reminder per abandoned checkout, only to customers who opted in to marketing email."""
    now = utcnow()
    later = aliased(Order)
    q = (select(Order).join(User, User.id == Order.customer_id)
         .where(Order.status == OrderStatus.pending, Order.kind != "subscription_renewal",
                Order.created_at < now - timedelta(hours=1), Order.created_at > now - timedelta(days=3),
                Order.recovery_email_sent_at.is_(None), Order.is_sample.is_(False),
                User.marketing_opt_in.is_(True), User.is_active.is_(True))
         .where(~exists().where(later.customer_id == Order.customer_id, later.created_at > Order.created_at,
                                later.status == OrderStatus.paid)))
    sent = skipped = 0
    recently_mailed = set(db.scalars(select(Order.customer_id).where(
        Order.recovery_email_sent_at > now - timedelta(days=3))))
    for order in db.scalars(q.order_by(Order.created_at.desc())).all():
        if order.customer_id in recently_mailed:  # at most one reminder per customer every 3 days
            continue
        recently_mailed.add(order.customer_id)
        order.recovery_email_sent_at = utcnow()  # mark first: never mail twice even if sending errors
        db.commit()
        m = mail.cart_recovery(db, order)
        sent += m.status == "sent"
        skipped += m.status != "sent"
    return {"emails_sent": sent, "not_sent": skipped}


def expire_stale_orders(db: Session) -> dict:
    """Stripe Checkout sessions expire after 24h; pending orders older than 48h can no longer be paid.
    (If Stripe still reports one as paid, the webhook accepts it: payment confirmation always wins.)"""
    cutoff = utcnow() - timedelta(hours=48)
    res = db.execute(update(Order).where(Order.status == OrderStatus.pending, Order.created_at < cutoff)
                     .values(status=OrderStatus.canceled))
    db.commit()
    return {"orders_canceled": res.rowcount}


def retention_purge(db: Session) -> dict:
    """Apply the data-retention policy from Governance → Policies (data_retention)."""
    stored = db.get(SystemSetting, "data_retention")
    policy = {**RETENTION_DEFAULTS, **(stored.value if stored else {})}
    now = utcnow()
    out = {"policy": policy}
    out["audit_logs_deleted"] = db.execute(
        delete(AuditLog).where(AuditLog.created_at < now - timedelta(days=int(policy["audit_log_days"])))).rowcount
    out["download_events_deleted"] = db.execute(
        delete(DownloadEvent).where(DownloadEvent.created_at < now - timedelta(days=int(policy["download_log_days"])))).rowcount
    out["reset_tokens_deleted"] = db.execute(
        delete(PasswordResetToken).where(PasswordResetToken.expires_at < now - timedelta(days=1))).rowcount
    # Never-paid orders only (canceled/failed, no entitlement, no refund): paid orders are financial records.
    old = select(Order.id).where(
        Order.status.in_((OrderStatus.canceled, OrderStatus.failed)), Order.paid_at.is_(None),
        Order.created_at < now - timedelta(days=int(policy["abandoned_order_days"])),
        ~exists().where(Entitlement.order_id == Order.id))
    ids = list(db.scalars(old))
    if ids:
        db.execute(update(PaymentEvent).where(PaymentEvent.order_id.in_(ids)).values(order_id=None))
        db.execute(delete(OrderItem).where(OrderItem.order_id.in_(ids)))
        db.execute(delete(Order).where(Order.id.in_(ids)))
    out["abandoned_orders_deleted"] = len(ids)
    db.commit()
    return out


JOBS: dict[str, Callable[[Session], dict]] = {
    "cart_recovery": cart_recovery,
    "expire_stale_orders": expire_stale_orders,
    "retention_purge": retention_purge,
}


def run_job(name: str) -> JobRun:
    fn = JOBS[name]
    with SessionLocal() as db:
        run = JobRun(job=name, status="running", started_at=utcnow())
        db.add(run)
        db.commit()
        run_id = run.id
    with SessionLocal() as db:
        try:
            result, status = fn(db), "completed"
        except Exception as exc:  # recorded, not hidden
            db.rollback()
            log.exception("Job %s failed", name)
            result, status = {"error": f"{exc.__class__.__name__}: {exc}"[:2000]}, "failed"
    with SessionLocal() as db:
        run = db.get(JobRun, run_id)
        run.status, run.result, run.finished_at = status, result, utcnow()
        db.commit()
        db.refresh(run)
        db.expunge(run)
        return run


def main(argv: list[str] | None = None) -> int:
    from .observability import configure_logging
    from .config import get_settings

    configure_logging(get_settings().log_format)
    ap = argparse.ArgumentParser(description="Run NEXORA maintenance jobs")
    ap.add_argument("job", choices=[*JOBS, "all"])
    ap.add_argument("--loop", type=int, default=0, help="repeat every N seconds (worker mode)")
    args = ap.parse_args(argv)
    names = list(JOBS) if args.job == "all" else [args.job]
    failed = False
    while True:
        for n in names:
            run = run_job(n)
            failed |= run.status == "failed"
            log.info("job %s %s %s", n, run.status, run.result)
        if not args.loop:
            return 1 if failed else 0
        time.sleep(args.loop)


if __name__ == "__main__":
    raise SystemExit(main())
