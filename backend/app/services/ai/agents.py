"""AI agent registry and orchestrator.

Guarantees
- Each agent has an objective, authorised data sources, permissions, an output schema,
  a monthly budget and a daily run limit; every run is logged with tokens, cost and errors.
- Agents only produce *drafts*. Output that changes a product is held as `awaiting_approval`
  until a human with `products:write` applies it.
- Applying a draft is guarded by the product's lock_version captured when the run started, so an
  agent can never overwrite a newer human (or agent) edit: a stale draft is rejected with 409.
- No agent holds a financial write permission; there is no code path from an agent to orders,
  refunds, prices or payouts.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models import AgentDefinition, AgentRun, Product, Stage, User, utcnow
from ..workflow import save_version
from .provider import AINotConfigured, AIProviderError, get_provider

AGENTS: list[dict] = [
    {
        "key": "market_research", "name": "Market Research Agent",
        "objective": "Propose digital-product opportunities with factor scores. Output is always a hypothesis until a person attaches dated sources.",
        "data_sources": ["opportunities", "products (published)", "user-supplied research notes"],
        "permissions": ["read:opportunities", "draft:opportunity"], "requires_approval": True,
    },
    {
        "key": "competitor_intel", "name": "Competitor Intelligence Agent",
        "objective": "Summarise competitor positioning and pricing from sources supplied by staff.",
        "data_sources": ["user-supplied competitor notes"], "permissions": ["read:opportunities"], "requires_approval": True,
    },
    {
        "key": "product_strategy", "name": "Product Strategy Agent",
        "objective": "Recommend which validated opportunities to build next, citing their scores.",
        "data_sources": ["opportunities", "sales aggregates"], "permissions": ["read:opportunities", "read:analytics"], "requires_approval": True,
    },
    {
        "key": "product_creation", "name": "Product Creation Agent",
        "objective": "Draft outlines and long-form content from an approved production brief.",
        "data_sources": ["product brief", "product research", "brand guidelines"],
        "permissions": ["read:products", "draft:product_content"], "requires_approval": True,
    },
    {
        "key": "editorial", "name": "Editorial Agent",
        "objective": "Review drafts for clarity, factual risk, originality concerns and style; list issues, never silently rewrite.",
        "data_sources": ["product content"], "permissions": ["read:products"], "requires_approval": False,
    },
    {
        "key": "design", "name": "Design Agent",
        "objective": "Produce cover and layout briefs consistent with brand guidelines.",
        "data_sources": ["brand guidelines", "product summary"], "permissions": ["read:products", "draft:asset"], "requires_approval": True,
    },
    {
        "key": "brand", "name": "Brand Agent",
        "objective": "Check copy against brand voice and positioning.",
        "data_sources": ["brand guidelines"], "permissions": ["read:brands"], "requires_approval": False,
    },
    {
        "key": "seo", "name": "SEO Agent",
        "objective": "Write customer-facing descriptions, benefits and search keywords.",
        "data_sources": ["product content", "product research"], "permissions": ["read:products", "draft:product_listing"], "requires_approval": True,
    },
    {
        "key": "marketing", "name": "Marketing Agent",
        "objective": "Draft launch emails, social posts and ad copy for human approval before any external publishing.",
        "data_sources": ["product listing", "brand guidelines"], "permissions": ["read:products", "draft:campaign_copy"], "requires_approval": True,
    },
    {
        "key": "customer_support", "name": "Customer Support Agent",
        "objective": "Answer customer questions using only published product listings and published help-centre policies. "
                     "Cannot take actions (no refunds, no account changes); refers those to a support ticket.",
        "data_sources": ["published product listings", "published policies"], "permissions": ["read:products (published)", "read:policies (published)"],
        "requires_approval": False,
    },
    {
        "key": "financial_analyst", "name": "Financial Analyst Agent",
        "objective": "Explain financial aggregates. Read-only: cannot create, modify or refund transactions.",
        "data_sources": ["finance aggregates"], "permissions": ["read:analytics"], "requires_approval": False,
    },
    {
        "key": "executive_assistant", "name": "Executive Assistant Agent",
        "objective": "Answer executive questions from live company data; states when data is sample or missing.",
        "data_sources": ["all aggregates"], "permissions": ["read:analytics"], "requires_approval": False,
    },
]

SYSTEM_BASE = (
    "You work for NEXORA AI, a company that creates original digital products. Write original material only; "
    "do not reproduce copyrighted text. Never invent statistics, sources, quotes or customer data; when a fact "
    "would need a source, write [SOURCE NEEDED]. Respond only in the requested JSON format."
)

DRAFTABLE_STAGES = {
    Stage.idea, Stage.research, Stage.validation, Stage.outline, Stage.production, Stage.design, Stage.quality_control,
}


@dataclass
class Task:
    key: str
    agent: str
    label: str
    schema: dict
    build: Callable[[Product, dict], str]
    apply: Callable[[Product, dict], list[str]] | None  # returns names of changed fields


def _product_context(p: Product) -> str:
    return (
        f"Title: {p.title}\nSubtitle: {p.subtitle}\nType: {p.workspace.value}\nTarget market: {p.target_market}\n"
        f"Customer persona: {p.customer_persona}\nResearch notes: {p.market_research[:4000]}\n"
        f"Production brief: {p.production_brief[:4000]}\n"
        + (f"Brand: {p.brand.name}. Positioning: {p.brand.positioning}\nGuidelines: {p.brand.guidelines[:1500]}\n" if p.brand else "")
    )


def _apply_outline(p: Product, out: dict) -> list[str]:
    p.outline = out["outline"]
    return ["outline"]


def _apply_draft(p: Product, out: dict) -> list[str]:
    p.content = out["content"]
    return ["content"]


def _apply_listing(p: Product, out: dict) -> list[str]:
    p.description = out["description"]
    p.benefits = [str(b) for b in out.get("benefits", [])][:10]
    p.tags = sorted(set(p.tags or []) | {str(k).lower() for k in out.get("keywords", [])[:10]})
    return ["description", "benefits", "tags"]


TASKS: dict[str, Task] = {
    "product_outline": Task(
        "product_outline", "product_creation", "Draft outline",
        {"type": "object", "properties": {"outline": {"type": "string"}}, "required": ["outline"]},
        lambda p, x: _product_context(p) + "\nWrite a detailed, numbered outline for this product in Markdown.",
        _apply_outline,
    ),
    "product_draft": Task(
        "product_draft", "product_creation", "Draft content from outline",
        {"type": "object", "properties": {"content": {"type": "string"}}, "required": ["content"]},
        lambda p, x: _product_context(p) + f"\nOutline:\n{p.outline[:8000]}\n\nWrite the full first draft in Markdown"
        + (f", focusing on section: {x['section']}" if x.get("section") else "") + ".",
        _apply_draft,
    ),
    "product_listing": Task(
        "product_listing", "seo", "Write store listing",
        {
            "type": "object",
            "properties": {
                "description": {"type": "string"},
                "benefits": {"type": "array", "items": {"type": "string"}},
                "keywords": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["description", "benefits", "keywords"],
        },
        lambda p, x: _product_context(p) + f"\nOutline:\n{p.outline[:3000]}\n\nWrite an honest store description "
        "(no unverifiable claims), 4-6 customer benefits and 8 search keywords.",
        _apply_listing,
    ),
    "editorial_review": Task(
        "editorial_review", "editorial", "Editorial review",
        {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "issues": {"type": "array", "items": {"type": "object", "properties": {
                    "severity": {"type": "string"}, "location": {"type": "string"}, "issue": {"type": "string"},
                    "suggestion": {"type": "string"}}}},
            },
            "required": ["summary", "issues"],
        },
        lambda p, x: _product_context(p) + f"\nDraft:\n{p.content[:20000]}\n\nReview for factual claims needing "
        "sources, originality risk, clarity, structure and typos.",
        None,
    ),
    "marketing_copy": Task(
        "marketing_copy", "marketing", "Draft launch copy",
        {
            "type": "object",
            "properties": {
                "headline": {"type": "string"}, "email_subject": {"type": "string"}, "email_body": {"type": "string"},
                "social_posts": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["headline", "email_subject", "email_body", "social_posts"],
        },
        lambda p, x: _product_context(p) + f"\nListing: {p.description[:2000]}\n\nDraft launch marketing copy. "
        "No fake scarcity, testimonials or statistics.",
        None,
    ),
}


class AgentError(Exception):
    def __init__(self, message: str, status: int = 400, run: AgentRun | None = None):
        super().__init__(message)
        self.status = status
        self.run = run


def ensure_agents(db: Session) -> None:
    existing = {a.key for a in db.scalars(select(AgentDefinition))}
    for a in AGENTS:
        if a["key"] not in existing:
            db.add(AgentDefinition(**a, output_schema={}))
    db.commit()


def month_spend_microusd(db: Session, agent_key: str) -> int:
    start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return int(
        db.scalar(
            select(func.coalesce(func.sum(AgentRun.cost_microusd), 0)).where(
                AgentRun.agent_key == agent_key, AgentRun.created_at >= start
            )
        )
    )


def run_agent_prompt(db: Session, agent_key: str, task: str, system_extra: str, prompt: str, schema: dict,
                     actor_id: int | None, product_id: int | None = None, input: dict | None = None,
                     ok_status: str = "completed") -> AgentRun:
    """Run one guarded model call for an agent: enabled check, daily run limit, monthly budget, schema check,
    and a logged AgentRun with tokens/cost/duration. Never raises for model problems: read run.status."""
    agent = db.get(AgentDefinition, agent_key)
    run = AgentRun(agent_key=agent_key, product_id=product_id, task=task, created_by=actor_id, input=input or {},
                   status="failed")
    if agent is None or not agent.enabled:
        run.status, run.error = "blocked", f"Agent {agent_key} is disabled"
        if agent is not None:
            db.add(run)
            db.commit()
        return run
    since = utcnow() - timedelta(days=1)
    runs_today = db.scalar(
        select(func.count()).select_from(AgentRun).where(AgentRun.agent_key == agent.key, AgentRun.created_at >= since)
    )
    db.add(run)
    if runs_today >= agent.max_runs_per_day:
        run.status, run.error = "blocked", "Daily run limit reached"
    elif month_spend_microusd(db, agent.key) >= agent.monthly_budget_cents * 10_000:
        run.status, run.error = "blocked", "Monthly AI budget for this agent is exhausted"
    else:
        started = time.monotonic()
        try:
            result = get_provider().complete(
                SYSTEM_BASE + f"\nRole: {agent.name}. Objective: {agent.objective}" + (f"\n{system_extra}" if system_extra else ""),
                prompt, schema)
            missing = [k for k in schema.get("required", []) if k not in (result.data or {})]
            if missing:
                raise AIProviderError("Structured output missing fields: " + ", ".join(missing))
            run.output = result.data or {}
            run.provider, run.model = result.provider, result.model
            run.tokens_in, run.tokens_out, run.cost_microusd = result.tokens_in, result.tokens_out, result.cost_microusd
            run.status = ok_status
        except AINotConfigured as exc:
            run.status, run.error = "blocked", str(exc)
        except AIProviderError as exc:
            run.status, run.error = "failed", str(exc)
        run.duration_ms = int((time.monotonic() - started) * 1000)
    db.commit()
    return run


def run_task(db: Session, task_key: str, product: Product, actor: User, extra: dict | None = None) -> AgentRun:
    extra = extra or {}
    task = TASKS.get(task_key)
    if task is None:
        raise AgentError(f"Unknown task {task_key}", 404)
    agent = db.get(AgentDefinition, task.agent)
    if agent is None or not agent.enabled:
        raise AgentError(f"Agent {task.agent} is disabled", 409)
    if task.apply and product.stage not in DRAFTABLE_STAGES:
        raise AgentError("Agents cannot draft into a published or archived product; reopen it first", 409)
    run = run_agent_prompt(db, task.agent, task_key, "", task.build(product, extra), task.schema, actor.id,
                           product.id, {"lock_version": product.lock_version, **extra},
                           ok_status="awaiting_approval" if task.apply else "completed")
    if run.status in ("blocked", "failed"):
        raise AgentError(run.error, 503 if run.status == "blocked" else 502, run)
    return run


def apply_run(db: Session, run: AgentRun, actor: User) -> list[str]:
    if run.status != "awaiting_approval":
        raise AgentError(f"Run is {run.status}, not awaiting approval", 409)
    task = TASKS[run.task]
    product = db.get(Product, run.product_id)
    if product is None or task.apply is None:
        raise AgentError("Nothing to apply", 409)
    if product.lock_version != run.input.get("lock_version"):
        raise AgentError("The product changed after this draft was generated. Re-run the agent on the current version.", 409)
    if product.stage not in DRAFTABLE_STAGES:
        raise AgentError("Product is no longer in an editable stage", 409)
    save_version(db, product, actor, f"Before applying AI draft (run #{run.id})")
    changed = task.apply(product, run.output)
    run.status = "applied"
    run.reviewed_by = actor.id
    return changed
