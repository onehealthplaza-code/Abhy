"""Executive dashboard, assistant, orders, CRM & support, finance, AI agents and governance."""
from __future__ import annotations

import re

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..models import (
    STAFF_ROLES, AgentDefinition, AgentRun, AuditLog, Entitlement, ExchangeRate, Expense, NewsletterSubscriber, Order,
    Coupon, EmailMessage, JobRun, OrderStatus, PolicyDocument, Product, Review, Role, SupportTicket, SystemSetting, User, utcnow,
)
from ..security import PERMISSIONS, get_current_user, hash_password, require
from ..serializers import order_out, run_out, ticket_out, user_out
from ..services import assistant, metrics
from ..services.ai.agents import month_spend_microusd
from ..services.ai.provider import ai_status
from ..services.payments import PaymentsNotConfigured, get_gateway

router = APIRouter(prefix="/api/admin", tags=["business"])


def _range(start: date | None, end: date | None, days: int = 30) -> tuple[date, date]:
    end = end or date.today()
    start = start or end - timedelta(days=days - 1)
    if start > end or (end - start).days > 3660:
        raise HTTPException(400, "Invalid date range")
    return start, end


# ---------------------------------------------------------------- executive command center
@router.get("/dashboard")
def dashboard(start: date | None = None, end: date | None = None, include_sample: bool = True,
              category_id: int | None = None, country: str | None = Query(None, max_length=2),
              user: User = Depends(require("dashboard:read")), db: Session = Depends(get_db)):
    start, end = _range(start, end)
    summary = metrics.finance_summary(db, start, end, include_sample, category_id, country)
    span = (end - start).days + 1
    prev = metrics.finance_summary(db, start - timedelta(days=span), start - timedelta(days=1), include_sample,
                                   category_id, country)
    today = date.today()
    return {
        "summary": summary,
        "previous_period": {k: prev[k] for k in ("gross_sales_cents", "net_revenue_cents", "orders", "new_customers",
                                                 "average_order_value_cents", "gross_profit_cents")},
        "today": metrics.finance_summary(db, today, today, include_sample)["net_sales_cents"],
        "month_to_date": metrics.finance_summary(db, today.replace(day=1), today, include_sample)["net_sales_cents"],
        "pipeline": metrics.pipeline_counts(db),
        "campaigns": metrics.campaign_performance(db, start, end, include_sample)[:5],
        "ai_costs": metrics.ai_costs(db, start, end),
        "alerts": metrics.alerts(db, summary),
        "top_opportunities": [{"id": o.id, "title": o.title, "score": o.score, "evidence_type": o.evidence_type}
                              for o in metrics.top_opportunities(db)],
    }


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    include_sample: bool = True


@router.post("/assistant")
def ask(body: AskIn, user: User = Depends(require("dashboard:read")), db: Session = Depends(get_db)):
    return assistant.answer(db, body.question, body.include_sample)


@router.get("/system/status")
def system_status(user: User = Depends(require("products:read"))):
    s = get_settings()
    return {
        "environment": s.env,
        "payments": {"provider": "stripe", "configured": s.payments_configured, "automatic_tax": s.stripe_automatic_tax},
        "ai": ai_status(),
        "storage": {"backend": s.storage_backend, "configured": s.storage_backend == "local" or bool(s.s3_bucket)},
        "email": {"configured": s.email_configured},
        "rate_limiting": {"shared_redis": bool(s.redis_url)},
        "error_tracking": {"sentry": bool(s.sentry_dsn)},
        "staff_mfa_required": s.require_staff_mfa,
        "production_readiness_problems": s.validate_for_production(),
    }


# ---------------------------------------------------------------- orders & customers (CRM)
@router.get("/orders")
def list_orders(status: OrderStatus | None = None, q: str | None = Query(None, max_length=100),
                limit: int = Query(100, le=500), user: User = Depends(require("orders:read")), db: Session = Depends(get_db)):
    stmt = select(Order).options(selectinload(Order.items), selectinload(Order.customer)).order_by(Order.created_at.desc())
    if status:
        stmt = stmt.where(Order.status == status)
    if q:
        stmt = stmt.join(User, User.id == Order.customer_id).where(
            (Order.number.ilike(f"%{q}%")) | (User.email.ilike(f"%{q}%")))
    return [order_out(o, include_customer=True) for o in db.scalars(stmt.limit(limit))]


@router.get("/customers")
def list_customers(q: str | None = Query(None, max_length=100), segment: str | None = None,
                   include_sample: bool = True, user: User = Depends(require("customers:read")), db: Session = Depends(get_db)):
    stmt = select(User).where(User.role == Role.customer).order_by(User.created_at.desc())
    if q:
        stmt = stmt.where(User.email.ilike(f"%{q}%") | User.full_name.ilike(f"%{q}%"))
    if not include_sample:
        stmt = stmt.where(User.is_sample.is_(False))
    ltv = metrics.customer_lifetime_values(db, include_sample)
    counts = dict(db.execute(select(Order.customer_id, func.count()).where(
        Order.status.in_(metrics.REVENUE_STATUSES)).group_by(Order.customer_id)).all())
    out = []
    for u in db.scalars(stmt.limit(500)):
        n = counts.get(u.id, 0)
        seg = "prospect" if n == 0 else "repeat" if n > 1 else "first_purchase"
        if ltv.get(u.id, 0) >= 50000:
            seg = "high_value"
        if segment and seg != segment:
            continue
        out.append({**user_out(u), "orders": n, "lifetime_value_cents": ltv.get(u.id, 0), "segment": seg,
                    "marketing_opt_in": u.marketing_opt_in})
    return out


@router.get("/customers/{customer_id}")
def customer_detail(customer_id: int, user: User = Depends(require("customers:read")), db: Session = Depends(get_db)):
    c = db.get(User, customer_id)
    if not c or c.role != Role.customer:
        raise HTTPException(404, "Customer not found")
    orders = db.scalars(select(Order).where(Order.customer_id == c.id).options(selectinload(Order.items)).order_by(Order.created_at.desc()))
    owned = db.execute(select(Product.title, Product.category_id).join(Entitlement, Entitlement.product_id == Product.id)
                       .where(Entitlement.customer_id == c.id, Entitlement.revoked_at.is_(None))).all()
    tickets = db.scalars(select(SupportTicket).where(SupportTicket.customer_id == c.id).order_by(SupportTicket.created_at.desc()))
    return {"customer": user_out(c), "marketing_opt_in": c.marketing_opt_in,
            "lifetime_value_cents": metrics.customer_lifetime_values(db).get(c.id, 0),
            "orders": [order_out(o) for o in orders], "library": [t for t, _ in owned],
            "tickets": [ticket_out(t) for t in tickets]}


@router.get("/tickets")
def list_tickets(status: str | None = None, kind: str | None = None, user: User = Depends(require("orders:read")),
                 db: Session = Depends(get_db)):
    stmt = select(SupportTicket, User.email).join(User, User.id == SupportTicket.customer_id).order_by(SupportTicket.created_at.desc())
    if status:
        stmt = stmt.where(SupportTicket.status == status)
    if kind:
        stmt = stmt.where(SupportTicket.kind == kind)
    return [{**ticket_out(t), "customer_email": e} for t, e in db.execute(stmt.limit(300)).all()]


class TicketUpdate(BaseModel):
    status: str = Field(pattern="^(open|pending|resolved|rejected)$")
    resolution: str = Field(default="", max_length=5000)


@router.patch("/tickets/{ticket_id}")
def update_ticket(ticket_id: int, body: TicketUpdate, request: Request, user: User = Depends(require("support:write")),
                  db: Session = Depends(get_db)):
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found")
    t.status, t.resolution, t.assigned_to = body.status, body.resolution, user.id
    audit(db, user, "ticket.update", "ticket", t.id, body.model_dump(), request)
    db.commit()
    return ticket_out(t)


@router.post("/tickets/{ticket_id}/approve-refund")
def approve_refund(ticket_id: int, request: Request, user: User = Depends(require("refunds:approve")),
                   db: Session = Depends(get_db)):
    t = db.get(SupportTicket, ticket_id)
    if not t or t.kind != "refund" or not t.order_id:
        raise HTTPException(404, "Refund request not found")
    order = db.get(Order, t.order_id)
    if order.status != OrderStatus.paid or not order.payment_intent_id:
        raise HTTPException(409, "Order is not in a refundable state")
    try:
        refund_id = get_gateway().refund(order.payment_intent_id)
    except PaymentsNotConfigured as exc:
        raise HTTPException(503, str(exc))
    except Exception:
        raise HTTPException(502, "Payment provider refused the refund")
    # The order becomes `refunded` (and access is revoked) when the provider confirms via webhook.
    t.status, t.resolution, t.assigned_to = "resolved", f"Refund initiated ({refund_id}).", user.id
    audit(db, user, "refund.initiate", "order", order.id, {"ticket_id": t.id, "refund_id": refund_id}, request)
    db.commit()
    return ticket_out(t)


@router.get("/reviews")
def list_reviews(status: str = "pending", user: User = Depends(require("support:write")), db: Session = Depends(get_db)):
    rows = db.execute(select(Review, Product.title).join(Product, Product.id == Review.product_id)
                      .where(Review.status == status).order_by(Review.created_at.desc())).all()
    return [{"id": r.id, "product": t, "rating": r.rating, "title": r.title, "body": r.body, "status": r.status,
             "verified_purchase": r.verified_purchase, "created_at": r.created_at.isoformat()} for r, t in rows]


@router.post("/reviews/{review_id}/{decision}")
def moderate_review(review_id: int, decision: str, request: Request, user: User = Depends(require("support:write")),
                    db: Session = Depends(get_db)):
    if decision not in ("approve", "reject"):
        raise HTTPException(404)
    r = db.get(Review, review_id)
    if not r:
        raise HTTPException(404, "Review not found")
    r.status = "approved" if decision == "approve" else "rejected"
    audit(db, user, f"review.{decision}", "review", r.id, request=request)
    db.commit()
    return {"id": r.id, "status": r.status}


@router.get("/subscribers")
def subscribers(user: User = Depends(require("customers:read")), db: Session = Depends(get_db)):
    base = select(func.count()).select_from(NewsletterSubscriber)
    return {"count": db.scalar(base.where(NewsletterSubscriber.confirmed.is_(True),
                                          NewsletterSubscriber.unsubscribed_at.is_(None))) or 0,
            "unconfirmed": db.scalar(base.where(NewsletterSubscriber.confirmed.is_(False),
                                                NewsletterSubscriber.unsubscribed_at.is_(None))) or 0,
            "unsubscribed": db.scalar(base.where(NewsletterSubscriber.unsubscribed_at.is_not(None))) or 0}


# ---------------------------------------------------------------- finance
@router.get("/finance")
def finance(start: date | None = None, end: date | None = None, include_sample: bool = True,
            user: User = Depends(require("finance:read")), db: Session = Depends(get_db)):
    start, end = _range(start, end)
    return metrics.finance_summary(db, start, end, include_sample)


class ExpenseIn(BaseModel):
    category: str = Field(pattern="^(marketing|ai_api|production|operating|payment_fees)$")
    description: str = Field(min_length=2, max_length=300)
    amount_cents: int = Field(gt=0, le=1_000_000_000)
    currency: str = Field(default="USD", pattern="^[A-Z]{3}$")
    incurred_on: date
    product_id: int | None = None
    campaign_code: str | None = Field(default=None, max_length=60)
    is_forecast: bool = False


@router.get("/expenses")
def list_expenses(start: date | None = None, end: date | None = None, user: User = Depends(require("finance:read")),
                  db: Session = Depends(get_db)):
    start, end = _range(start, end, 90)
    rows = db.scalars(select(Expense).where(Expense.incurred_on >= start, Expense.incurred_on <= end).order_by(Expense.incurred_on.desc()))
    return [{"id": e.id, "category": e.category, "description": e.description, "amount_cents": e.amount_cents,
             "currency": e.currency, "incurred_on": e.incurred_on.isoformat(), "product_id": e.product_id,
             "campaign_code": e.campaign_code, "is_forecast": e.is_forecast, "is_sample": e.is_sample} for e in rows]


@router.post("/expenses", status_code=201)
def add_expense(body: ExpenseIn, request: Request, user: User = Depends(require("finance:write")), db: Session = Depends(get_db)):
    if body.product_id and not db.get(Product, body.product_id):
        raise HTTPException(400, "Unknown product")
    e = Expense(**body.model_dump(), created_by=user.id)
    db.add(e)
    db.flush()
    audit(db, user, "expense.create", "expense", e.id, {"amount_cents": e.amount_cents, "category": e.category}, request)
    db.commit()
    return {"id": e.id}


class RateIn(BaseModel):
    currency: str = Field(pattern="^[A-Z]{3}$")
    rate_to_base: float = Field(gt=0)
    as_of: date
    source: str = Field(min_length=3, max_length=200)


@router.get("/exchange-rates")
def list_rates(user: User = Depends(require("finance:read")), db: Session = Depends(get_db)):
    return [{"currency": r.currency, "rate_to_base": r.rate_to_base, "as_of": r.as_of.isoformat(), "source": r.source}
            for r in db.scalars(select(ExchangeRate).order_by(ExchangeRate.as_of.desc()).limit(200))]


@router.post("/exchange-rates", status_code=201)
def add_rate(body: RateIn, request: Request, user: User = Depends(require("finance:write")), db: Session = Depends(get_db)):
    if body.currency == get_settings().base_currency:
        raise HTTPException(400, "The base currency does not need a rate")
    if db.scalar(select(ExchangeRate).where(ExchangeRate.currency == body.currency, ExchangeRate.as_of == body.as_of)):
        raise HTTPException(409, "A rate for this currency and date already exists")
    db.add(ExchangeRate(**body.model_dump()))
    audit(db, user, "fx.create", "exchange_rate", body.currency, body.model_dump(mode="json"), request)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- AI agents
@router.get("/agents")
def list_agents(user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    out = []
    for a in db.scalars(select(AgentDefinition).order_by(AgentDefinition.name)):
        stats = db.execute(select(func.count(), func.coalesce(func.sum(AgentRun.cost_microusd), 0))
                           .where(AgentRun.agent_key == a.key)).one()
        out.append({"key": a.key, "name": a.name, "objective": a.objective, "data_sources": a.data_sources,
                    "permissions": a.permissions, "requires_approval": a.requires_approval,
                    "monthly_budget_cents": a.monthly_budget_cents, "max_runs_per_day": a.max_runs_per_day,
                    "enabled": a.enabled, "runs": stats[0], "total_cost_microusd": int(stats[1]),
                    "month_cost_microusd": month_spend_microusd(db, a.key)})
    return {"provider": ai_status(), "agents": out}


class AgentConfig(BaseModel):
    enabled: bool
    monthly_budget_cents: int = Field(ge=0, le=100_000_000)
    max_runs_per_day: int = Field(ge=0, le=100_000)
    requires_approval: bool = True


@router.put("/agents/{key}")
def configure_agent(key: str, body: AgentConfig, request: Request, user: User = Depends(require("agents:configure")),
                    db: Session = Depends(get_db)):
    a = db.get(AgentDefinition, key)
    if not a:
        raise HTTPException(404, "Agent not found")
    before = {"enabled": a.enabled, "monthly_budget_cents": a.monthly_budget_cents,
              "max_runs_per_day": a.max_runs_per_day, "requires_approval": a.requires_approval}
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    audit(db, user, "agent.configure", "agent", key, {"before": before, "after": body.model_dump()}, request)
    db.commit()
    return {"ok": True}


@router.get("/agent-runs")
def agent_runs(agent_key: str | None = None, status: str | None = None, limit: int = Query(100, le=500),
               user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    stmt = select(AgentRun).order_by(AgentRun.created_at.desc())
    if agent_key:
        stmt = stmt.where(AgentRun.agent_key == agent_key)
    if status:
        stmt = stmt.where(AgentRun.status == status)
    return [run_out(r) for r in db.scalars(stmt.limit(limit))]


# ---------------------------------------------------------------- governance
class StaffIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: Role
    password: str = Field(min_length=12, max_length=128)


@router.get("/users")
def list_users(user: User = Depends(require("users:manage")), db: Session = Depends(get_db)):
    return [user_out(u) for u in db.scalars(select(User).where(User.role.in_(list(STAFF_ROLES))).order_by(User.role, User.email))]


@router.post("/users", status_code=201)
def create_staff(body: StaffIn, request: Request, user: User = Depends(require("users:manage")), db: Session = Depends(get_db)):
    if body.role == Role.customer:
        raise HTTPException(400, "Customers register through the store")
    if body.role == Role.ceo and user.role != Role.ceo:
        raise HTTPException(403, "Only the CEO can create a CEO account")
    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    u = User(email=body.email.lower(), full_name=body.full_name, role=body.role, password_hash=hash_password(body.password))
    db.add(u)
    db.flush()
    audit(db, user, "user.create", "user", u.id, {"role": body.role.value}, request)
    db.commit()
    return user_out(u)


class StaffUpdate(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


@router.patch("/users/{user_id}")
def update_staff(user_id: int, body: StaffUpdate, request: Request, user: User = Depends(require("users:manage")),
                 db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.id == user.id:
        raise HTTPException(400, "You cannot change your own role or status")
    if (u.role == Role.ceo or body.role == Role.ceo) and user.role != Role.ceo:
        raise HTTPException(403, "Only the CEO can change CEO accounts")
    if body.role == Role.customer:
        raise HTTPException(400, "Cannot demote staff to customer; deactivate instead")
    before = {"role": u.role.value, "is_active": u.is_active}
    if body.role is not None:
        u.role = body.role
    if body.is_active is not None:
        u.is_active = body.is_active
    if body.is_active is False:
        u.tokens_valid_after = utcnow()  # sign out a deactivated account everywhere
    audit(db, user, "user.update", "user", u.id, {"before": before, "after": body.model_dump(mode="json", exclude_none=True)}, request)
    db.commit()
    return user_out(u)


@router.post("/users/{user_id}/reset-mfa")
def reset_user_mfa(user_id: int, request: Request, user: User = Depends(require("users:manage")),
                   db: Session = Depends(get_db)):
    """For a staff member who lost their authenticator. They must set up 2FA again on next sign-in."""
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.id == user.id:
        raise HTTPException(400, "Ask another administrator to reset your own two-factor authentication")
    if u.role == Role.ceo and user.role != Role.ceo:
        raise HTTPException(403, "Only the CEO can change CEO accounts")
    u.mfa_enabled, u.mfa_secret_enc, u.mfa_recovery_hashes, u.tokens_valid_after = False, None, [], utcnow()
    audit(db, user, "user.mfa_reset", "user", u.id, request=request)
    db.commit()
    return user_out(u)


@router.get("/audit-logs")
def audit_logs(action: str | None = None, entity_type: str | None = None, limit: int = Query(200, le=1000),
               user: User = Depends(require("audit:read")), db: Session = Depends(get_db)):
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action}%"))
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    return [{"id": a.id, "actor": a.actor_email, "action": a.action, "entity_type": a.entity_type,
             "entity_id": a.entity_id, "data": a.data, "ip": a.ip, "created_at": a.created_at.isoformat()}
            for a in db.scalars(stmt.limit(limit))]


@router.get("/permissions")
def permission_matrix(user: User = Depends(get_current_user)):
    return {p: sorted(r.value for r in roles) for p, roles in PERMISSIONS.items()}


DEFAULT_SETTINGS = {
    "approval_policy": {"publish_requires_role": ["ceo", "admin"], "campaign_activation_requires_role": ["ceo", "admin"],
                        "agent_drafts_require_human_apply": True},
    "data_retention": {"audit_log_days": 2555, "download_log_days": 730, "abandoned_order_days": 90},
    "notifications": {"new_order": True, "refund_request": True, "approval_needed": True, "ai_budget_80pct": True},
}


@router.get("/settings")
def get_system_settings(user: User = Depends(require("settings:write")), db: Session = Depends(get_db)):
    stored = {s.key: s.value for s in db.scalars(select(SystemSetting))}
    return {k: stored.get(k, v) for k, v in DEFAULT_SETTINGS.items()}


@router.put("/settings/{key}")
def put_setting(key: str, value: dict, request: Request, user: User = Depends(require("settings:write")),
                db: Session = Depends(get_db)):
    if key not in DEFAULT_SETTINGS:
        raise HTTPException(404, "Unknown setting")
    s = db.get(SystemSetting, key) or SystemSetting(key=key)
    s.value = value
    db.add(s)
    audit(db, user, "settings.update", "setting", key, value, request)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- jobs & email outbox
@router.get("/jobs")
def list_jobs(user: User = Depends(require("settings:write")), db: Session = Depends(get_db)):
    from ..jobs import JOBS

    runs = db.scalars(select(JobRun).order_by(JobRun.started_at.desc()).limit(100)).all()
    last = {}
    for r in runs:
        last.setdefault(r.job, r)
    return {
        "jobs": [{"name": n, "description": (fn.__doc__ or "").strip().split("\n")[0],
                  "last_run": _job_out(last[n]) if n in last else None} for n, fn in JOBS.items()],
        "runs": [_job_out(r) for r in runs],
    }


def _job_out(r: JobRun) -> dict:
    return {"id": r.id, "job": r.job, "status": r.status, "result": r.result, "started_at": r.started_at.isoformat(),
            "finished_at": r.finished_at.isoformat() if r.finished_at else None}


@router.post("/jobs/{name}/run")
def run_job_now(name: str, request: Request, user: User = Depends(require("settings:write")),
                db: Session = Depends(get_db)):
    from ..jobs import JOBS, run_job

    if name not in JOBS:
        raise HTTPException(404, "Unknown job")
    run = run_job(name)
    audit(db, user, "job.run", "job", name, {"status": run.status}, request)
    db.commit()
    return _job_out(run)


@router.get("/emails")
def email_outbox(kind: str | None = None, status: str | None = None, limit: int = Query(200, le=1000),
                 user: User = Depends(require("settings:write")), db: Session = Depends(get_db)):
    q = select(EmailMessage).order_by(EmailMessage.created_at.desc()).limit(limit)
    if kind:
        q = q.where(EmailMessage.kind == kind)
    if status:
        q = q.where(EmailMessage.status == status)
    return {"email_configured": get_settings().email_configured, "messages": [
        {"id": m.id, "to": m.to_email, "kind": m.kind, "subject": m.subject, "status": m.status, "error": m.error,
         "created_at": m.created_at.isoformat(), "sent_at": m.sent_at.isoformat() if m.sent_at else None,
         # reset links are secrets: never shown back in the admin UI
         "body": "(hidden: contains a single-use link)" if m.kind in ("password_reset", "newsletter_confirm") else m.body_text}
        for m in db.scalars(q)]}


# ---------------------------------------------------------------- help-centre policies (support assistant sources)
class PolicyIn(BaseModel):
    slug: str = Field(min_length=2, max_length=140, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=1, max_length=50000)
    is_published: bool = False


PLACEHOLDER = re.compile(r"\[(DRAFT TEMPLATE|NUMBER|LEGAL ENTITY|REGISTERED ADDRESS|SUPPORT EMAIL|STATEMENT)")


def _check_publishable(body: "PolicyIn") -> None:
    if body.is_published and PLACEHOLDER.search(body.body):
        raise HTTPException(422, "This page still contains template placeholders in [BRACKETS]; complete it before publishing")


def _policy_out(d: PolicyDocument) -> dict:
    return {"id": d.id, "slug": d.slug, "title": d.title, "body": d.body, "is_published": d.is_published,
            "updated_at": d.updated_at.isoformat(), "updated_by": d.updated_by}


@router.get("/policies")
def admin_policies(user: User = Depends(require("support:write")), db: Session = Depends(get_db)):
    return [_policy_out(d) for d in db.scalars(select(PolicyDocument).order_by(PolicyDocument.title))]


@router.post("/policies", status_code=201)
def create_policy(body: PolicyIn, request: Request, user: User = Depends(require("support:write")),
                  db: Session = Depends(get_db)):
    _check_publishable(body)
    if db.scalar(select(PolicyDocument).where(PolicyDocument.slug == body.slug)):
        raise HTTPException(409, "A page with this slug already exists")
    d = PolicyDocument(**body.model_dump(), updated_by=user.id)
    db.add(d)
    db.flush()
    audit(db, user, "policy.create", "policy", d.id, {"slug": d.slug, "published": d.is_published}, request)
    db.commit()
    return _policy_out(d)


@router.put("/policies/{policy_id}")
def update_policy(policy_id: int, body: PolicyIn, request: Request, user: User = Depends(require("support:write")),
                  db: Session = Depends(get_db)):
    _check_publishable(body)
    d = db.get(PolicyDocument, policy_id)
    if not d:
        raise HTTPException(404, "Page not found")
    clash = db.scalar(select(PolicyDocument).where(PolicyDocument.slug == body.slug, PolicyDocument.id != d.id))
    if clash:
        raise HTTPException(409, "A page with this slug already exists")
    for k, v in body.model_dump().items():
        setattr(d, k, v)
    d.updated_by = user.id
    audit(db, user, "policy.update", "policy", d.id, {"slug": d.slug, "published": d.is_published}, request)
    db.commit()
    return _policy_out(d)


@router.delete("/policies/{policy_id}", status_code=204)
def delete_policy(policy_id: int, request: Request, user: User = Depends(require("support:write")),
                  db: Session = Depends(get_db)):
    d = db.get(PolicyDocument, policy_id)
    if not d:
        raise HTTPException(404, "Page not found")
    audit(db, user, "policy.delete", "policy", d.id, {"slug": d.slug}, request)
    db.delete(d)
    db.commit()


# ---------------------------------------------------------------- coupons
class CouponIn(BaseModel):
    code: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    description: str = Field(default="", max_length=300)
    percent_off: int | None = Field(default=None, ge=1, le=100)
    amount_off_cents: int | None = Field(default=None, ge=1)
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")
    min_subtotal_cents: int = Field(default=0, ge=0)
    max_redemptions: int | None = Field(default=None, ge=1)
    starts_at: datetime | None = None
    expires_at: datetime | None = None
    is_active: bool = True


def _coupon_out(c: Coupon) -> dict:
    return {"id": c.id, "code": c.code, "description": c.description, "percent_off": c.percent_off,
            "amount_off_cents": c.amount_off_cents, "currency": c.currency, "min_subtotal_cents": c.min_subtotal_cents,
            "max_redemptions": c.max_redemptions, "redeemed_count": c.redeemed_count,
            "starts_at": c.starts_at.isoformat() if c.starts_at else None,
            "expires_at": c.expires_at.isoformat() if c.expires_at else None, "is_active": c.is_active}


def _validate_coupon(body: CouponIn) -> None:
    if (body.percent_off is None) == (body.amount_off_cents is None):
        raise HTTPException(400, "Set either a percentage or a fixed amount off")
    if body.amount_off_cents is not None and not body.currency:
        raise HTTPException(400, "A fixed amount off needs a currency")
    if body.starts_at and body.expires_at and body.expires_at <= body.starts_at:
        raise HTTPException(400, "The end date must be after the start date")


@router.get("/coupons")
def list_coupons(user: User = Depends(require("marketing:write")), db: Session = Depends(get_db)):
    return [_coupon_out(c) for c in db.scalars(select(Coupon).order_by(Coupon.created_at.desc()))]


@router.post("/coupons", status_code=201)
def create_coupon(body: CouponIn, request: Request, user: User = Depends(require("marketing:approve")),
                  db: Session = Depends(get_db)):
    """Creating a discount changes what customers pay, so it needs CEO/admin approval rights."""
    _validate_coupon(body)
    code = body.code.upper()
    if db.scalar(select(Coupon).where(func.upper(Coupon.code) == code)):
        raise HTTPException(409, "This code already exists")
    c = Coupon(**{**body.model_dump(), "code": code}, created_by=user.id)
    db.add(c)
    db.flush()
    audit(db, user, "coupon.create", "coupon", c.id, body.model_dump(mode="json"), request)
    db.commit()
    return _coupon_out(c)


@router.put("/coupons/{coupon_id}")
def update_coupon(coupon_id: int, body: CouponIn, request: Request, user: User = Depends(require("marketing:approve")),
                  db: Session = Depends(get_db)):
    _validate_coupon(body)
    c = db.get(Coupon, coupon_id)
    if not c:
        raise HTTPException(404, "Coupon not found")
    if body.code.upper() != c.code:
        raise HTTPException(400, "A code cannot be renamed; create a new one")
    before = _coupon_out(c)
    for k, v in body.model_dump().items():
        if k != "code":
            setattr(c, k, v)
    audit(db, user, "coupon.update", "coupon", c.id, {"before": before}, request)
    db.commit()
    return _coupon_out(c)
