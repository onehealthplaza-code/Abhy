"""Business metrics computed only from recorded transactions.

- Revenue counts orders that were actually paid (status paid or later refunded), by paid_at date.
- Amounts in other currencies are converted with the most recent ExchangeRate on or before the
  transaction date; transactions without a rate are reported as `unconverted`, never guessed.
- Every response states whether it includes sample (demonstration) records.
- Forecast expenses are kept apart from actual expenses.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    AgentDefinition, AgentRun, Campaign, Category, Entitlement, ExchangeRate, Expense, Opportunity, Order,
    OrderItem, OrderStatus, Product, Role, Stage, Subscription, User, utcnow,
)

REVENUE_STATUSES = (OrderStatus.paid, OrderStatus.refunded)
DEV_STAGES = [s for s in Stage if s not in (Stage.published, Stage.archived, Stage.approval)]


class Converter:
    def __init__(self, db: Session):
        self.base = get_settings().base_currency
        self.rates: dict[str, list[tuple[date, float]]] = defaultdict(list)
        for r in db.scalars(select(ExchangeRate).order_by(ExchangeRate.as_of)):
            self.rates[r.currency].append((r.as_of, r.rate_to_base))
        self.unconverted: dict[str, int] = defaultdict(int)

    def __call__(self, cents: int, currency: str, on: date, track: bool = True) -> int:
        if currency == self.base:
            return cents
        rate = None
        for as_of, r in self.rates.get(currency, []):
            if as_of <= on:
                rate = r
        if rate is None:
            if track:
                self.unconverted[currency] += cents
            return 0
        return round(cents * rate)


def _bounds(start: date, end: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(start, time.min, tzinfo=timezone.utc),
        datetime.combine(end + timedelta(days=1), time.min, tzinfo=timezone.utc),
    )


def _paid_orders(db: Session, start: date, end: date, include_sample: bool, country: str | None = None):
    lo, hi = _bounds(start, end)
    q = select(Order).where(Order.status.in_(REVENUE_STATUSES), Order.paid_at >= lo, Order.paid_at < hi)
    if not include_sample:
        q = q.where(Order.is_sample.is_(False))
    if country:
        q = q.where(Order.country == country)
    return list(db.scalars(q))


def _expenses(db: Session, start: date, end: date, include_sample: bool, forecast: bool = False):
    q = select(Expense).where(Expense.incurred_on >= start, Expense.incurred_on <= end, Expense.is_forecast.is_(forecast))
    if not include_sample:
        q = q.where(Expense.is_sample.is_(False))
    return list(db.scalars(q))


def _sample_present(db: Session) -> bool:
    return bool(
        db.scalar(select(func.count()).select_from(Order).where(Order.is_sample.is_(True)))
        or db.scalar(select(func.count()).select_from(Expense).where(Expense.is_sample.is_(True)))
    )


def finance_summary(db: Session, start: date, end: date, include_sample: bool = True,
                    category_id: int | None = None, country: str | None = None) -> dict:
    conv = Converter(db)
    orders = _paid_orders(db, start, end, include_sample, country)
    items_by_order: dict[int, list[OrderItem]] = defaultdict(list)
    product_ids: set[int] = set()
    if orders:
        for it in db.scalars(select(OrderItem).where(OrderItem.order_id.in_([o.id for o in orders]))):
            items_by_order[it.order_id].append(it)
            product_ids.add(it.product_id)
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(product_ids)))} if product_ids else {}
    categories = {c.id: c.name for c in db.scalars(select(Category))}

    gross = discounts = refunds = fees = tax_collected = 0
    by_day: dict[str, int] = defaultdict(int)
    by_country: dict[str, int] = defaultdict(int)
    by_category: dict[str, int] = defaultdict(int)
    by_product: dict[int, dict] = {}
    counted_orders = 0
    customers: set[int] = set()

    for o in orders:
        d = o.paid_at.date()
        items = items_by_order[o.id]
        if category_id is not None:
            items = [i for i in items if products.get(i.product_id) and products[i.product_id].category_id == category_id]
            if not items:
                continue
        order_total = sum(i.unit_price_cents * i.quantity for i in items)
        share = order_total / o.subtotal_cents if o.subtotal_cents else 0
        g = conv(order_total, o.currency, d)
        disc = conv(round(o.discount_cents * share), o.currency, d)
        ref = conv(round(o.refunded_cents * share), o.currency, d)
        fee = conv(round(o.fee_cents * share), o.currency, d)
        gross += g
        discounts += disc
        refunds += ref
        fees += fee
        tax_collected += conv(round((o.tax_cents or 0) * share), o.currency, d, track=False)
        counted_orders += 1
        customers.add(o.customer_id)
        by_day[d.isoformat()] += g - disc
        by_country[o.country or "Unknown"] += g - disc
        for i in items:
            line = conv(i.unit_price_cents * i.quantity, o.currency, d, track=False)
            line_net = line - (round(line * (disc + ref + fee) / g) if g else 0)
            p = products.get(i.product_id)
            cat = categories.get(p.category_id, "Uncategorised") if p else "Unknown"
            by_category[cat] += line
            row = by_product.setdefault(i.product_id, {
                "product_id": i.product_id, "title": p.title if p else i.title, "units": 0,
                "gross_cents": 0, "net_cents": 0,
            })
            row["units"] += i.quantity
            row["gross_cents"] += line
            row["net_cents"] += line_net

    actual_exp = _expenses(db, start, end, include_sample)
    forecast_exp = _expenses(db, start, end, include_sample, forecast=True)
    exp_by_cat: dict[str, int] = defaultdict(int)
    exp_by_product: dict[int, int] = defaultdict(int)
    for e in actual_exp:
        amt = conv(e.amount_cents, e.currency, e.incurred_on)
        exp_by_cat[e.category] += amt
        if e.product_id:
            exp_by_product[e.product_id] += amt

    lo, hi = _bounds(start, end)
    ai_runs = db.execute(
        select(AgentRun.product_id, func.sum(AgentRun.cost_microusd)).where(
            AgentRun.created_at >= lo, AgentRun.created_at < hi
        ).group_by(AgentRun.product_id)
    ).all()
    ai_by_product = {pid: int(c or 0) // 10_000 for pid, c in ai_runs}  # micro-USD → cents
    ai_tracked_cents = sum(ai_by_product.values())

    for pid, row in by_product.items():
        cost = exp_by_product.get(pid, 0) + ai_by_product.get(pid, 0)
        row["attributed_cost_cents"] = cost
        row["profit_cents"] = row["net_cents"] - cost

    net_sales = gross - discounts - refunds
    net_revenue = net_sales - fees
    cogs = exp_by_cat.get("production", 0) + exp_by_cat.get("ai_api", 0) + ai_tracked_cents
    gross_profit = net_revenue - cogs
    opex = exp_by_cat.get("marketing", 0) + exp_by_cat.get("operating", 0)
    operating_profit = gross_profit - opex

    new_customers_q = select(func.count()).select_from(User).where(
        User.role == Role.customer, User.created_at >= lo, User.created_at < hi
    )
    total_customers_q = select(func.count()).select_from(User).where(User.role == Role.customer)
    if not include_sample:
        new_customers_q = new_customers_q.where(User.is_sample.is_(False))
        total_customers_q = total_customers_q.where(User.is_sample.is_(False))
    orders_created_q = select(func.count()).select_from(Order).where(Order.created_at >= lo, Order.created_at < hi)
    if not include_sample:
        orders_created_q = orders_created_q.where(Order.is_sample.is_(False))
    checkouts = db.scalar(orders_created_q) or 0
    new_customers = db.scalar(new_customers_q) or 0
    marketing_spend = exp_by_cat.get("marketing", 0)

    days = []
    cur = start
    while cur <= end:
        days.append({"date": cur.isoformat(), "net_sales_cents": by_day.get(cur.isoformat(), 0)})
        cur += timedelta(days=1)

    return {
        "currency": conv.base,
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "includes_sample_data": include_sample and _sample_present(db),
        "unconverted_cents_by_currency": dict(conv.unconverted),
        "gross_sales_cents": gross,
        "discounts_cents": discounts,
        "refunds_cents": refunds,
        "net_sales_cents": net_sales,
        "payment_fees_cents": fees,
        "net_revenue_cents": net_revenue,
        "recognized_revenue_cents": net_revenue,  # digital goods delivered at purchase: recognised on payment
        "cost_of_sales_cents": cogs,
        "gross_profit_cents": gross_profit,
        "gross_margin_pct": round(gross_profit / net_revenue * 100, 1) if net_revenue else None,
        "operating_expenses_cents": opex,
        "operating_profit_cents": operating_profit,
        "expenses_by_category_cents": dict(exp_by_cat),
        "ai_usage_tracked_cents": ai_tracked_cents,
        "forecast_expenses_cents": sum(conv(e.amount_cents, e.currency, e.incurred_on) for e in forecast_exp),
        "orders": counted_orders,
        "paying_customers": len(customers),
        "average_order_value_cents": round((gross - discounts) / counted_orders) if counted_orders else None,
        "checkout_conversion_pct": round(counted_orders / checkouts * 100, 1) if checkouts else None,
        "new_customers": new_customers,
        "total_customers": db.scalar(total_customers_q) or 0,
        "customer_acquisition_cost_cents": round(marketing_spend / new_customers) if new_customers else None,
        "return_on_marketing_pct": round((net_revenue - marketing_spend) / marketing_spend * 100, 1) if marketing_spend else None,
        "subscription": subscription_metrics(db, conv, include_sample),
        "tax_collected_cents": tax_collected,
        "cash_flow_cents": {"inflow": net_revenue, "outflow": sum(exp_by_cat.values()), "net": net_revenue - sum(exp_by_cat.values())},
        "daily": days,
        "by_country": sorted(({"country": k, "net_sales_cents": v} for k, v in by_country.items()), key=lambda r: -r["net_sales_cents"]),
        "by_category": sorted(({"category": k, "gross_cents": v} for k, v in by_category.items()), key=lambda r: -r["gross_cents"]),
        "by_product": sorted(by_product.values(), key=lambda r: -r["profit_cents"]),
    }


def subscription_metrics(db: Session, conv: "Converter", include_sample: bool = True) -> dict:
    """MRR/ARR from subscriptions Stripe currently reports as active/trialing/past_due (pre-tax).
    Subscriptions set to cancel at period end still count until they end; they are listed separately."""
    q = select(Subscription).where(Subscription.status.in_(("active", "trialing", "past_due")))
    if not include_sample:
        q = q.where(Subscription.is_sample.is_(False))
    today = utcnow().date()
    mrr = cancelling = 0
    active = past_due = 0
    for s in db.scalars(q):
        monthly = s.amount_cents if s.interval == "month" else round(s.amount_cents / 12)
        monthly = conv(monthly, s.currency, today)
        mrr += monthly
        active += 1
        past_due += s.status == "past_due"
        if s.cancel_at_period_end:
            cancelling += monthly
    return {"mrr_cents": mrr, "arr_cents": mrr * 12, "active_subscriptions": active, "past_due": past_due,
            "mrr_cancelling_cents": cancelling,
            "note": "Computed from subscriptions reported active by Stripe webhooks; annual plans count as 1/12 per month."}


def customer_lifetime_values(db: Session, include_sample: bool = True) -> dict[int, int]:
    conv = Converter(db)
    q = select(Order).where(Order.status.in_(REVENUE_STATUSES))
    if not include_sample:
        q = q.where(Order.is_sample.is_(False))
    ltv: dict[int, int] = defaultdict(int)
    for o in db.scalars(q):
        ltv[o.customer_id] += conv(o.total_cents - o.refunded_cents, o.currency, o.paid_at.date())
    return dict(ltv)


def pipeline_counts(db: Session) -> dict:
    rows = dict(db.execute(select(Product.stage, func.count()).group_by(Product.stage)).all())
    return {
        "published": rows.get(Stage.published, 0),
        "in_development": sum(rows.get(s, 0) for s in DEV_STAGES),
        "awaiting_approval": rows.get(Stage.approval, 0),
        "archived": rows.get(Stage.archived, 0),
        "by_stage": {s.value: rows.get(s, 0) for s in Stage},
    }


def campaign_performance(db: Session, start: date, end: date, include_sample: bool = True) -> list[dict]:
    conv = Converter(db)
    orders = _paid_orders(db, start, end, include_sample)
    rev: dict[str, int] = defaultdict(int)
    cnt: dict[str, int] = defaultdict(int)
    for o in orders:
        if o.campaign_code:
            rev[o.campaign_code] += conv(o.total_cents - o.refunded_cents, o.currency, o.paid_at.date())
            cnt[o.campaign_code] += 1
    spend: dict[str, int] = defaultdict(int)
    for e in _expenses(db, start, end, include_sample):
        if e.campaign_code:
            spend[e.campaign_code] += conv(e.amount_cents, e.currency, e.incurred_on)
    q = select(Campaign)
    if not include_sample:
        q = q.where(Campaign.is_sample.is_(False))
    out = []
    for c in db.scalars(q):
        s, r = spend.get(c.code, 0), rev.get(c.code, 0)
        out.append({
            "id": c.id, "code": c.code, "name": c.name, "channel": c.channel, "status": c.status,
            "budget_cents": c.budget_cents, "spend_cents": s, "attributed_revenue_cents": r, "orders": cnt.get(c.code, 0),
            "roi_pct": round((r - s) / s * 100, 1) if s else None, "is_sample": c.is_sample,
        })
    return sorted(out, key=lambda x: -(x["roi_pct"] if x["roi_pct"] is not None else -1e9))


def ai_costs(db: Session, start: date, end: date) -> dict:
    lo, hi = _bounds(start, end)
    by_agent = db.execute(
        select(AgentRun.agent_key, func.count(), func.coalesce(func.sum(AgentRun.cost_microusd), 0),
               func.coalesce(func.sum(AgentRun.tokens_in + AgentRun.tokens_out), 0))
        .where(AgentRun.created_at >= lo, AgentRun.created_at < hi).group_by(AgentRun.agent_key)
    ).all()
    budgets = {a.key: a.monthly_budget_cents for a in db.scalars(select(AgentDefinition))}
    return {
        "by_agent": [
            {"agent": k, "runs": n, "cost_microusd": int(c), "tokens": int(t), "monthly_budget_cents": budgets.get(k)}
            for k, n, c, t in by_agent
        ],
        "total_microusd": sum(int(c) for _, _, c, _ in by_agent),
    }


def alerts(db: Session, summary: dict) -> list[dict]:
    from .ai.provider import ai_status

    out = []
    s = get_settings()
    if not s.payments_configured:
        out.append({"level": "critical", "message": "Payments are not configured: the store cannot accept orders."})
    if not ai_status()["configured"]:
        out.append({"level": "warning", "message": "No AI provider configured: AI production and agents are unavailable."})
    pc = pipeline_counts(db)
    if pc["awaiting_approval"]:
        out.append({"level": "action", "message": f"{pc['awaiting_approval']} product(s) awaiting your approval."})
    stale = db.scalar(select(func.count()).select_from(Order).where(
        Order.status == OrderStatus.pending, Order.created_at < utcnow() - timedelta(hours=24)))
    if stale:
        out.append({"level": "info", "message": f"{stale} checkout(s) abandoned for over 24h (recovery campaigns not yet enabled)."})
    if summary["gross_sales_cents"] and summary["refunds_cents"] / summary["gross_sales_cents"] > 0.05:
        out.append({"level": "warning", "message": "Refunds exceed 5% of gross sales in this period."})
    for a in db.scalars(select(AgentDefinition)):
        start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        spent = db.scalar(select(func.coalesce(func.sum(AgentRun.cost_microusd), 0)).where(
            AgentRun.agent_key == a.key, AgentRun.created_at >= start)) or 0
        if a.monthly_budget_cents and spent >= a.monthly_budget_cents * 10_000 * 0.8:
            out.append({"level": "warning", "message": f"{a.name} has used over 80% of its monthly AI budget."})
    if summary["includes_sample_data"]:
        out.append({"level": "info", "message": "Figures include SAMPLE demonstration data. Toggle it off to see actual results only."})
    return out


def top_opportunities(db: Session, limit: int = 5) -> list[Opportunity]:
    return list(db.scalars(select(Opportunity).where(Opportunity.status == "open").order_by(Opportunity.score.desc()).limit(limit)))


def entitlement_count(db: Session, customer_id: int) -> int:
    return db.scalar(select(func.count()).select_from(Entitlement).where(
        Entitlement.customer_id == customer_id, Entitlement.revoked_at.is_(None))) or 0
