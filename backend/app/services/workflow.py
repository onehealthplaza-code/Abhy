"""Product lifecycle state machine.

IDEA → RESEARCH → VALIDATION → OUTLINE → PRODUCTION → DESIGN → QUALITY CONTROL → APPROVAL → PUBLISHED
(SALES and PERFORMANCE ANALYSIS happen on published products via orders/analytics.)

Rules
- Forward moves go one stage at a time and must pass that stage's gate.
- Backward moves (rework) to any earlier stage are allowed before publication.
- Only roles with `products:approve` may publish; publishing requires the QC checklist,
  a deliverable file, an active price and every linked asset approved for copyright/licensing.
- Published products may be archived; archived products may be reopened into production.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Asset, Product, ProductFile, ProductVersion, Stage, User, WorkflowEvent, utcnow
from ..security import has_permission

PIPELINE = [
    Stage.idea,
    Stage.research,
    Stage.validation,
    Stage.outline,
    Stage.production,
    Stage.design,
    Stage.quality_control,
    Stage.approval,
    Stage.published,
]
QC_CHECKLIST = ("factual_accuracy", "originality", "copyright_cleared", "files_verified", "proofread")


class WorkflowError(Exception):
    def __init__(self, message: str, problems: list[str] | None = None):
        super().__init__(message)
        self.problems = problems or []


@dataclass
class GateResult:
    ok: bool
    problems: list[str]


def _deliverables(db: Session, product: Product) -> list[ProductFile]:
    return list(
        db.scalars(select(ProductFile).where(ProductFile.product_id == product.id, ProductFile.kind == "deliverable"))
    )


def gate(db: Session, product: Product, target: Stage, checklist: dict | None = None) -> GateResult:
    p: list[str] = []
    if target == Stage.validation and not product.market_research.strip():
        p.append("Market research notes are required before validation")
    if target == Stage.outline:
        if not product.target_market.strip():
            p.append("Target market is required")
        if not product.customer_persona.strip():
            p.append("Customer persona is required")
    if target == Stage.production and not product.outline.strip():
        p.append("An outline is required before production")
    if target == Stage.design and not (product.content.strip() or _deliverables(db, product)):
        p.append("Content or a deliverable file is required before design")
    if target == Stage.quality_control:
        if not product.description.strip():
            p.append("A customer-facing description is required")
        if not (product.cover_url or product.cover_color):
            p.append("A cover design is required")
    if target == Stage.approval:
        checklist = checklist or {}
        missing = [k for k in QC_CHECKLIST if not checklist.get(k)]
        if missing:
            p.append("Quality-control checklist incomplete: " + ", ".join(missing))
        if not _deliverables(db, product):
            p.append("At least one downloadable deliverable file is required")
        if not any(po.is_active for po in product.price_options):
            p.append("At least one active price option is required")
    if target == Stage.published:
        unapproved = db.scalars(
            select(Asset).where(Asset.product_id == product.id, Asset.review_status != "approved")
        ).all()
        if unapproved:
            p.append(
                "Linked assets must be reviewed and approved for licensing first: "
                + ", ".join(a.title for a in unapproved)
            )
        if not _deliverables(db, product):
            p.append("At least one downloadable deliverable file is required")
        if not any(po.is_active for po in product.price_options):
            p.append("At least one active price option is required")
    return GateResult(ok=not p, problems=p)


def allowed_targets(product: Product) -> list[Stage]:
    if product.stage == Stage.published:
        return [Stage.archived]
    if product.stage == Stage.archived:
        return [Stage.production]
    i = PIPELINE.index(product.stage)
    targets = PIPELINE[:i]
    if i + 1 < len(PIPELINE):
        targets.append(PIPELINE[i + 1])
    return targets


def snapshot(product: Product) -> dict:
    fields = [
        "title", "subtitle", "description", "workspace", "target_market", "customer_persona",
        "market_research", "production_brief", "outline", "content", "benefits", "contents_list",
        "faq", "cover_url", "cover_color", "language", "formats", "license_summary", "tags",
    ]
    data = {}
    for f in fields:
        v = getattr(product, f)
        data[f] = v.value if hasattr(v, "value") else v
    data["prices"] = [
        {"name": po.name, "license_type": po.license_type, "price_cents": po.price_cents, "currency": po.currency}
        for po in product.price_options
    ]
    return data


def save_version(db: Session, product: Product, actor: User | None, note: str) -> ProductVersion:
    v = ProductVersion(
        product_id=product.id,
        version=product.version,
        snapshot=snapshot(product),
        note=note[:500],
        created_by=actor.id if actor else None,
    )
    db.add(v)
    return v


def transition(
    db: Session, product: Product, target: Stage, actor: User, note: str = "", checklist: dict | None = None
) -> WorkflowEvent:
    if target not in allowed_targets(product):
        raise WorkflowError(f"Cannot move from {product.stage.value} to {target.value}")
    if target == Stage.published and not has_permission(actor, "products:approve"):
        raise WorkflowError("Only the CEO or an administrator can approve and publish products")
    if target == Stage.archived:
        needs_gate = False
    elif product.stage == Stage.archived:
        needs_gate = True
    else:
        needs_gate = PIPELINE.index(target) > PIPELINE.index(product.stage)
    if needs_gate:
        result = gate(db, product, target, checklist)
        if not result.ok:
            raise WorkflowError("Stage requirements not met", result.problems)

    event = WorkflowEvent(
        product_id=product.id,
        from_stage=product.stage.value,
        to_stage=target.value,
        actor_id=actor.id,
        note=note,
        checklist=checklist or {},
    )
    previous = product.stage
    product.stage = target
    if target == Stage.published:
        if product.published_at is not None:  # republishing after rework → new version
            product.version += 1
        product.published_at = product.published_at or utcnow()
        save_version(db, product, actor, f"Published v{product.version}. {note}".strip())
    if previous == Stage.archived and target == Stage.production:
        save_version(db, product, actor, "Reopened for update")
    db.add(event)
    return event
