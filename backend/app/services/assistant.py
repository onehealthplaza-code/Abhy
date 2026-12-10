"""Executive Assistant: answers management questions from live company data.

Answers are computed by query, not generated, so figures cannot be invented. Each answer lists
the data it used and whether sample records were included. Unsupported questions get an honest
"not supported yet" with the list of supported question types.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Product
from . import metrics


def _money(cents: int | None, cur: str) -> str:
    return "n/a" if cents is None else f"{cur} {cents / 100:,.2f}"


def _period(q: str) -> tuple[date, date, str]:
    today = date.today()
    if "last month" in q:
        first = today.replace(day=1)
        end = first - timedelta(days=1)
        return end.replace(day=1), end, "last month"
    if "this year" in q or "ytd" in q:
        return today.replace(month=1, day=1), today, "this year"
    if "this week" in q or "7 days" in q:
        return today - timedelta(days=6), today, "the last 7 days"
    if "90 days" in q or "quarter" in q:
        return today - timedelta(days=89), today, "the last 90 days"
    return today.replace(day=1), today, "this month"


INTENTS = [
    ("profit", re.compile(r"(profit|most profitable|highest net)")),
    ("countries", re.compile(r"(countr|region|where .* revenue|geograph)")),
    ("campaigns", re.compile(r"(campaign|marketing|return on|roi)")),
    ("production_cost", re.compile(r"(cost to produce|production cost|cost .* produc|ai cost|ai spend)")),
    ("next", re.compile(r"(develop next|build next|what should we (make|build|develop)|opportunit)")),
    ("revenue", re.compile(r"(revenue|sales|how much .* (sell|earn|make))")),
    ("pipeline", re.compile(r"(pipeline|in development|awaiting approval|how many products)")),
]

SUPPORTED = [
    "Which products generated the highest net profit this month?",
    "Which countries generate the most revenue?",
    "Which marketing campaigns have the best return?",
    "How much does it cost to produce each digital product?",
    "Which products should we develop next?",
    "What were our sales last month?",
    "How many products are in development?",
]


def answer(db: Session, question: str, include_sample: bool = True) -> dict:
    q = question.lower().strip()
    intent = next((name for name, rx in INTENTS if rx.search(q)), None)
    start, end, label = _period(q)
    s = metrics.finance_summary(db, start, end, include_sample)
    cur = s["currency"]
    sample_note = " Figures include SAMPLE demonstration data." if s["includes_sample_data"] else ""
    rows: list[dict] = []

    if intent == "profit":
        rows = s["by_product"][:5]
        if not rows:
            text = f"No paid sales were recorded for {label}, so no product has generated profit yet."
        else:
            lines = [f"{i+1}. {r['title']}: profit {_money(r['profit_cents'], cur)} on {r['units']} unit(s)"
                     for i, r in enumerate(rows)]
            text = f"Top products by net profit for {label} (net sales minus attributed production and AI costs):\n" + "\n".join(lines)
        sources = ["orders (paid)", "order_items", "expenses", "agent_runs"]
    elif intent == "countries":
        rows = s["by_country"][:10]
        text = (f"No paid sales recorded for {label}." if not rows else
                f"Revenue by country for {label}:\n" + "\n".join(f"- {r['country']}: {_money(r['net_sales_cents'], cur)}" for r in rows))
        sources = ["orders (paid)"]
    elif intent == "campaigns":
        rows = metrics.campaign_performance(db, start, end, include_sample)
        scored = [r for r in rows if r["roi_pct"] is not None]
        text = (f"No campaign has recorded spend for {label}, so return cannot be calculated." if not scored else
                f"Campaign return for {label} (attributed revenue vs. recorded spend):\n" + "\n".join(
                    f"- {r['name']} ({r['channel']}): ROI {r['roi_pct']}%, revenue {_money(r['attributed_revenue_cents'], cur)}, spend {_money(r['spend_cents'], cur)}"
                    for r in scored[:5]))
        sources = ["campaigns", "orders.campaign_code", "expenses.campaign_code"]
    elif intent == "production_cost":
        products = list(db.scalars(select(Product).order_by(Product.title)))
        all_time = metrics.finance_summary(db, date(2000, 1, 1), date.today(), include_sample)
        ai = {r["product_id"]: r for r in all_time["by_product"]}
        rows = [{"title": p.title, "planned_cost_cents": p.production_cost_cents,
                 "recorded_cost_cents": ai.get(p.id, {}).get("attributed_cost_cents")} for p in products]
        text = "Production cost per product (planned budget; recorded costs from expenses and tracked AI usage where sales exist):\n" + "\n".join(
            f"- {r['title']}: planned {_money(r['planned_cost_cents'], cur)}"
            + (f", recorded {_money(r['recorded_cost_cents'], cur)}" if r["recorded_cost_cents"] is not None else "")
            for r in rows[:15])
        sources = ["products.production_cost_cents", "expenses", "agent_runs"]
    elif intent == "next":
        opps = metrics.top_opportunities(db)
        rows = [{"title": o.title, "score": o.score, "evidence": o.evidence_type, "confidence": o.confidence} for o in opps]
        text = ("No open opportunities have been recorded in Market Intelligence yet." if not rows else
                "Highest-scoring open opportunities (explainable score 0-100):\n" + "\n".join(
                    f"- {r['title']}: {r['score']} ({r['evidence']}, {r['confidence']} confidence)" for r in rows)
                + "\nHypotheses should be validated with dated sources before production.")
        sources = ["opportunities"]
    elif intent == "revenue":
        text = (f"For {label}: gross sales {_money(s['gross_sales_cents'], cur)}, net revenue {_money(s['net_revenue_cents'], cur)}, "
                f"{s['orders']} paid order(s), average order value {_money(s['average_order_value_cents'], cur)}.")
        sources = ["orders (paid)"]
    elif intent == "pipeline":
        pc = metrics.pipeline_counts(db)
        text = (f"{pc['published']} published, {pc['in_development']} in development, "
                f"{pc['awaiting_approval']} awaiting approval, {pc['archived']} archived.")
        rows = [pc["by_stage"]]
        sources = ["products"]
        sample_note = ""
    else:
        return {"supported": False, "answer": "I can't answer that from company data yet. Supported questions include:",
                "examples": SUPPORTED, "rows": [], "sources": []}
    return {"supported": True, "intent": intent, "period": {"start": start.isoformat(), "end": end.isoformat()},
            "answer": text + sample_note, "rows": rows, "sources": sources,
            "includes_sample_data": s["includes_sample_data"], "method": "computed from database queries"}
