"""AI Product Factory: product records, workflow, files, pricing, versions and agent drafting."""
from __future__ import annotations

import re
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.exc import StaleDataError

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..models import (
    AgentRun, Brand, Category, PriceOption, Product, ProductFile, ProductRelation, ProductVersion, Stage, Subscription, User,
    WorkflowEvent, Workspace,
)
from ..security import require
from ..serializers import file_out, price_out, product_admin, run_out
from ..services.ai.agents import TASKS, AgentError, apply_run, run_task
from ..services.storage import StorageError, get_storage, mime_for
from ..services.workflow import PIPELINE, QC_CHECKLIST, WorkflowError, allowed_targets, gate, transition

router = APIRouter(prefix="/api/admin/products", tags=["factory"])


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:180] or "product"


def _unique_slug(db: Session, base: str, exclude_id: int | None = None) -> str:
    slug, n = base, 2
    while True:
        existing = db.scalar(select(Product.id).where(Product.slug == slug))
        if existing is None or existing == exclude_id:
            return slug
        slug = f"{base}-{n}"
        n += 1


def _get(db: Session, product_id: int) -> Product:
    p = db.scalar(select(Product).where(Product.id == product_id)
                  .options(selectinload(Product.price_options), selectinload(Product.files)))
    if not p:
        raise HTTPException(404, "Product not found")
    return p


class FaqItem(BaseModel):
    q: str = Field(max_length=300)
    a: str = Field(max_length=3000)


class ProductIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    workspace: Workspace
    subtitle: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=20000)
    brand_id: int | None = None
    category_id: int | None = None
    tags: list[str] = Field(default_factory=list, max_length=30)
    target_market: str = Field(default="", max_length=5000)
    customer_persona: str = Field(default="", max_length=5000)
    market_research: str = Field(default="", max_length=50000)
    production_brief: str = Field(default="", max_length=50000)
    outline: str = Field(default="", max_length=100000)
    content: str = Field(default="", max_length=2_000_000)
    benefits: list[str] = Field(default_factory=list, max_length=20)
    contents_list: list[str] = Field(default_factory=list, max_length=100)
    faq: list[FaqItem] = Field(default_factory=list, max_length=30)
    cover_url: str | None = Field(default=None, max_length=500)
    cover_color: str = Field(default="#1d4ed8", pattern=r"^#[0-9a-fA-F]{6}$")
    language: str = Field(default="en", max_length=10)
    formats: list[str] = Field(default_factory=list, max_length=10)
    license_summary: str = Field(default="", max_length=5000)
    is_featured: bool = False
    production_cost_cents: int = Field(default=0, ge=0)


class ProductPatch(BaseModel):
    lock_version: int  # required: prevents overwriting someone else's newer edit
    title: str | None = Field(default=None, min_length=3, max_length=200)
    workspace: Workspace | None = None
    subtitle: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=20000)
    brand_id: int | None = None
    category_id: int | None = None
    tags: list[str] | None = Field(default=None, max_length=30)
    target_market: str | None = Field(default=None, max_length=5000)
    customer_persona: str | None = Field(default=None, max_length=5000)
    market_research: str | None = Field(default=None, max_length=50000)
    production_brief: str | None = Field(default=None, max_length=50000)
    outline: str | None = Field(default=None, max_length=100000)
    content: str | None = Field(default=None, max_length=2_000_000)
    benefits: list[str] | None = Field(default=None, max_length=20)
    contents_list: list[str] | None = Field(default=None, max_length=100)
    faq: list[FaqItem] | None = Field(default=None, max_length=30)
    cover_url: str | None = Field(default=None, max_length=500)
    cover_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    language: str | None = Field(default=None, max_length=10)
    formats: list[str] | None = Field(default=None, max_length=10)
    license_summary: str | None = Field(default=None, max_length=5000)
    is_featured: bool | None = None
    production_cost_cents: int | None = Field(default=None, ge=0)


def _check_refs(db: Session, brand_id: int | None, category_id: int | None) -> None:
    if brand_id is not None and not db.get(Brand, brand_id):
        raise HTTPException(400, "Unknown brand")
    if category_id is not None and not db.get(Category, category_id):
        raise HTTPException(400, "Unknown category")


@router.get("")
def list_products(
    stage: Stage | None = None, workspace: Workspace | None = None, q: str | None = Query(None, max_length=100),
    user: User = Depends(require("products:read")), db: Session = Depends(get_db),
):
    stmt = select(Product).options(selectinload(Product.price_options), selectinload(Product.category),
                                   selectinload(Product.brand)).order_by(Product.updated_at.desc())
    if stage:
        stmt = stmt.where(Product.stage == stage)
    if workspace:
        stmt = stmt.where(Product.workspace == workspace)
    if q:
        stmt = stmt.where(or_(Product.title.ilike(f"%{q}%"), cast(Product.tags, String).ilike(f"%{q}%")))
    out = []
    for p in db.scalars(stmt):
        out.append({"id": p.id, "slug": p.slug, "title": p.title, "workspace": p.workspace.value, "stage": p.stage.value,
                    "category": p.category.name if p.category else None, "brand": p.brand.name if p.brand else None,
                    "version": p.version, "updated_at": p.updated_at.isoformat(), "is_sample": p.is_sample,
                    "cover_color": p.cover_color, "price_count": len(p.price_options)})
    return {"items": out, "stages": [s.value for s in PIPELINE] + ["archived"], "workspaces": [w.value for w in Workspace]}


@router.post("", status_code=201)
def create_product(body: ProductIn, request: Request, user: User = Depends(require("products:write")),
                   db: Session = Depends(get_db)):
    _check_refs(db, body.brand_id, body.category_id)
    data = body.model_dump()
    data["faq"] = [f.model_dump() for f in body.faq]
    p = Product(**data, slug=_unique_slug(db, slugify(body.title)), created_by=user.id, stage=Stage.idea)
    db.add(p)
    db.flush()
    db.add(WorkflowEvent(product_id=p.id, from_stage=None, to_stage=Stage.idea.value, actor_id=user.id, note="Created"))
    audit(db, user, "product.create", "product", p.id, {"title": p.title}, request)
    db.commit()
    return product_admin(_get(db, p.id))


@router.get("/{product_id}")
def get_product(product_id: int, user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    p = _get(db, product_id)
    data = product_admin(p)
    data["allowed_transitions"] = [s.value for s in allowed_targets(p)]
    forward = [t for t in allowed_targets(p) if t in PIPELINE and p.stage in PIPELINE
               and PIPELINE.index(t) > PIPELINE.index(p.stage)]
    data["next_stage_check"] = (
        {"stage": forward[0].value, **gate(db, p, forward[0]).__dict__} if forward else None
    )
    data["qc_checklist_items"] = list(QC_CHECKLIST)
    return data


@router.patch("/{product_id}")
def update_product(product_id: int, body: ProductPatch, request: Request,
                   user: User = Depends(require("products:write")), db: Session = Depends(get_db)):
    p = _get(db, product_id)
    if p.lock_version != body.lock_version:
        raise HTTPException(409, "This product was changed by someone else. Reload to see the latest version.")
    if p.stage == Stage.published:
        raise HTTPException(409, "Published products are read-only. Archive and reopen it to publish a new version.")
    changes = body.model_dump(exclude_unset=True, exclude={"lock_version"})
    _check_refs(db, changes.get("brand_id"), changes.get("category_id"))
    if "faq" in changes and changes["faq"] is not None:
        changes["faq"] = [dict(f) for f in changes["faq"]]
    for k, v in changes.items():
        if v is None and k not in ("brand_id", "category_id", "cover_url"):
            continue
        setattr(p, k, v)
    if "title" in changes and p.published_at is None:
        p.slug = _unique_slug(db, slugify(p.title), exclude_id=p.id)
    audit(db, user, "product.update", "product", p.id, {"fields": sorted(changes)}, request)
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(409, "This product was changed concurrently. Reload and retry.")
    return product_admin(_get(db, p.id))


@router.delete("/{product_id}", status_code=204)
def delete_product(product_id: int, request: Request, user: User = Depends(require("products:approve")),
                   db: Session = Depends(get_db)):
    p = _get(db, product_id)
    if p.published_at is not None:
        raise HTTPException(409, "Products that were ever published cannot be deleted; archive them instead")
    storage = get_storage()
    for f in p.files:
        storage.delete(f.storage_key)
    audit(db, user, "product.delete", "product", p.id, {"title": p.title}, request)
    db.delete(p)
    db.commit()


class TransitionIn(BaseModel):
    to_stage: Stage
    note: str = Field(default="", max_length=2000)
    checklist: dict[str, bool] = Field(default_factory=dict)


@router.post("/{product_id}/transition")
def move_stage(product_id: int, body: TransitionIn, request: Request,
               user: User = Depends(require("products:write")), db: Session = Depends(get_db)):
    p = _get(db, product_id)
    try:
        ev = transition(db, p, body.to_stage, user, body.note, body.checklist)
    except WorkflowError as exc:
        raise HTTPException(422, {"message": str(exc), "problems": exc.problems})
    audit(db, user, "product.transition", "product", p.id, {"from": ev.from_stage, "to": ev.to_stage}, request)
    db.commit()
    return get_product(product_id, user, db)


@router.get("/{product_id}/history")
def history(product_id: int, user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    _get(db, product_id)
    events = db.scalars(select(WorkflowEvent).where(WorkflowEvent.product_id == product_id).order_by(WorkflowEvent.created_at.desc()))
    versions = db.scalars(select(ProductVersion).where(ProductVersion.product_id == product_id).order_by(ProductVersion.created_at.desc()))
    names = {u.id: u.full_name or u.email for u in db.scalars(select(User).where(User.role != "customer"))}
    return {
        "events": [{"id": e.id, "from": e.from_stage, "to": e.to_stage, "note": e.note, "checklist": e.checklist,
                    "actor": names.get(e.actor_id), "created_at": e.created_at.isoformat()} for e in events],
        "versions": [{"id": v.id, "version": v.version, "note": v.note, "actor": names.get(v.created_by),
                      "created_at": v.created_at.isoformat(), "snapshot": v.snapshot} for v in versions],
    }


@router.post("/{product_id}/versions/{version_id}/restore")
def restore_version(product_id: int, version_id: int, request: Request,
                    user: User = Depends(require("products:write")), db: Session = Depends(get_db)):
    p = _get(db, product_id)
    if p.stage == Stage.published:
        raise HTTPException(409, "Archive and reopen the product before restoring an older version")
    v = db.get(ProductVersion, version_id)
    if not v or v.product_id != p.id:
        raise HTTPException(404, "Version not found")
    for k, val in v.snapshot.items():
        if k in ("prices", "workspace"):
            continue
        setattr(p, k, val)
    audit(db, user, "product.restore_version", "product", p.id, {"version_id": v.id}, request)
    db.commit()
    return product_admin(_get(db, p.id))


# ---------------------------------------------------------------- files
@router.post("/{product_id}/files", status_code=201)
def upload_file(product_id: int, request: Request, kind: str = Form(..., pattern="^(preview|deliverable)$"),
                file: UploadFile = File(...), user: User = Depends(require("products:write")),
                db: Session = Depends(get_db)):
    p = _get(db, product_id)
    try:
        mime = mime_for(file.filename or "")
        key, size, digest = get_storage().put(f"products/{p.id}/{kind}", file.filename or "file", file.file,
                                              get_settings().max_upload_mb * 1024 * 1024)
    except StorageError as exc:
        raise HTTPException(400, str(exc))
    f = ProductFile(product_id=p.id, kind=kind, filename=(file.filename or "file")[:255], storage_key=key,
                    mime_type=mime, size_bytes=size, sha256=digest, product_version=p.version, uploaded_by=user.id)
    db.add(f)
    db.flush()
    audit(db, user, "product.file_upload", "product", p.id, {"file_id": f.id, "kind": kind, "sha256": digest}, request)
    db.commit()
    return file_out(f)


@router.delete("/{product_id}/files/{file_id}", status_code=204)
def delete_file(product_id: int, file_id: int, request: Request, user: User = Depends(require("products:write")),
                db: Session = Depends(get_db)):
    p = _get(db, product_id)
    f = db.get(ProductFile, file_id)
    if not f or f.product_id != p.id:
        raise HTTPException(404, "File not found")
    if p.stage == Stage.published and f.kind == "deliverable":
        raise HTTPException(409, "Cannot remove deliverables from a published product; customers rely on them")
    get_storage().delete(f.storage_key)
    audit(db, user, "product.file_delete", "product", p.id, {"file_id": f.id}, request)
    db.delete(f)
    db.commit()


# ---------------------------------------------------------------- pricing
class PriceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    license_type: str = Field(default="personal", pattern="^(personal|commercial|team|enterprise|extended)$")
    price_cents: int = Field(ge=0, le=10_000_000)
    promo_price_cents: int | None = Field(default=None, ge=0)
    promo_ends_at: datetime | None = None
    currency: str = Field(default="USD", pattern="^[A-Z]{3}$")
    billing_interval: str | None = Field(default=None, pattern="^(month|year)$")  # None = one-time purchase
    is_active: bool = True


@router.post("/{product_id}/prices", status_code=201)
def add_price(product_id: int, body: PriceIn, request: Request, user: User = Depends(require("products:write")),
              db: Session = Depends(get_db)):
    p = _get(db, product_id)
    if body.promo_price_cents is not None and body.promo_price_cents >= body.price_cents:
        raise HTTPException(400, "Promotional price must be lower than the regular price")
    po = PriceOption(product_id=p.id, **body.model_dump())
    db.add(po)
    db.flush()
    audit(db, user, "price.create", "product", p.id, {"price_option_id": po.id, "price_cents": po.price_cents}, request)
    db.commit()
    return price_out(po)


@router.put("/{product_id}/prices/{price_id}")
def update_price(product_id: int, price_id: int, body: PriceIn, request: Request,
                 user: User = Depends(require("products:write")), db: Session = Depends(get_db)):
    po = db.get(PriceOption, price_id)
    if not po or po.product_id != product_id:
        raise HTTPException(404, "Price option not found")
    if body.promo_price_cents is not None and body.promo_price_cents >= body.price_cents:
        raise HTTPException(400, "Promotional price must be lower than the regular price")
    if body.billing_interval != po.billing_interval and db.scalar(
            select(Subscription.id).where(Subscription.price_option_id == po.id).limit(1)):
        raise HTTPException(409, "Customers already subscribe to this package; create a new package instead of changing its billing period")
    before = price_out(po)
    for k, v in body.model_dump().items():
        setattr(po, k, v)
    audit(db, user, "price.update", "product", product_id, {"price_option_id": po.id, "before": before}, request)
    db.commit()
    return price_out(po)


# ---------------------------------------------------------------- relations (related / upsell / cross-sell / bundle)
class RelationIn(BaseModel):
    related_id: int
    kind: str = Field(default="related", pattern="^(related|upsell|cross_sell|bundle_item)$")


@router.post("/{product_id}/relations", status_code=201)
def add_relation(product_id: int, body: RelationIn, user: User = Depends(require("catalog:write")),
                 db: Session = Depends(get_db)):
    _get(db, product_id)
    if body.related_id == product_id or not db.get(Product, body.related_id):
        raise HTTPException(400, "Invalid related product")
    if not db.scalar(select(ProductRelation).where(ProductRelation.product_id == product_id,
                                                  ProductRelation.related_id == body.related_id,
                                                  ProductRelation.kind == body.kind)):
        db.add(ProductRelation(product_id=product_id, related_id=body.related_id, kind=body.kind))
        db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- AI agents on a product
@router.get("/{product_id}/ai")
def ai_runs(product_id: int, user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    _get(db, product_id)
    runs = db.scalars(select(AgentRun).where(AgentRun.product_id == product_id).order_by(AgentRun.created_at.desc()).limit(50))
    return {"tasks": [{"key": t.key, "label": t.label, "agent": t.agent, "applies_changes": t.apply is not None}
                      for t in TASKS.values()],
            "runs": [run_out(r) for r in runs]}


class RunIn(BaseModel):
    task: str = Field(max_length=60)
    section: str | None = Field(default=None, max_length=300)


@router.post("/{product_id}/ai/run", status_code=201)
def ai_run(product_id: int, body: RunIn, user: User = Depends(require("agents:run")), db: Session = Depends(get_db)):
    p = _get(db, product_id)
    try:
        run = run_task(db, body.task, p, user, {"section": body.section} if body.section else {})
    except AgentError as exc:
        raise HTTPException(exc.status, {"message": str(exc), "run_id": exc.run.id if exc.run else None})
    return run_out(run)


@router.post("/{product_id}/ai/runs/{run_id}/apply")
def ai_apply(product_id: int, run_id: int, request: Request, user: User = Depends(require("products:write")),
             db: Session = Depends(get_db)):
    run = db.get(AgentRun, run_id)
    if not run or run.product_id != product_id:
        raise HTTPException(404, "Run not found")
    try:
        changed = apply_run(db, run, user)
    except AgentError as exc:
        raise HTTPException(exc.status, str(exc))
    audit(db, user, "agent.apply", "product", product_id, {"run_id": run.id, "fields": changed}, request)
    db.commit()
    return {"applied_fields": changed, "product": product_admin(_get(db, product_id))}


@router.post("/{product_id}/ai/runs/{run_id}/discard")
def ai_discard(product_id: int, run_id: int, user: User = Depends(require("products:write")),
               db: Session = Depends(get_db)):
    run = db.get(AgentRun, run_id)
    if not run or run.product_id != product_id or run.status != "awaiting_approval":
        raise HTTPException(404, "No pending draft with that id")
    run.status, run.reviewed_by = "discarded", user.id
    db.commit()
    return run_out(run)
