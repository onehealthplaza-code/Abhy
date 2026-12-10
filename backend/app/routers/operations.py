"""Brand & catalog, content studio assets, market intelligence, marketing campaigns and calendar."""
from __future__ import annotations

import calendar as cal
from datetime import date, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..models import Asset, Brand, CalendarEvent, Campaign, Category, Opportunity, Product, Stage, User, Workspace
from ..security import require
from ..serializers import asset_out, brand_out, category_out, opportunity_out
from ..services import metrics
from ..services.scoring import FACTORS, confidence, score, validate_factors
from ..services.storage import StorageError, get_storage, mime_for
from .factory import _unique_slug, slugify

router = APIRouter(prefix="/api/admin", tags=["operations"])


# ---------------------------------------------------------------- brands & categories
class BrandIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    logo_url: str | None = Field(default=None, max_length=500)
    colors: list[str] = Field(default_factory=list, max_length=8)
    typography: str = Field(default="", max_length=200)
    guidelines: str = Field(default="", max_length=20000)
    target_audience: str = Field(default="", max_length=5000)
    positioning: str = Field(default="", max_length=5000)


@router.get("/brands")
def list_brands(user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    out = []
    for b in db.scalars(select(Brand).order_by(Brand.name)):
        d = brand_out(b)
        d["product_count"] = len(list(db.scalars(select(Product.id).where(Product.brand_id == b.id))))
        out.append(d)
    return out


@router.post("/brands", status_code=201)
def create_brand(body: BrandIn, request: Request, user: User = Depends(require("catalog:write")), db: Session = Depends(get_db)):
    if db.scalar(select(Brand).where(Brand.name == body.name)):
        raise HTTPException(409, "A brand with this name exists")
    b = Brand(**body.model_dump(), slug=slugify(body.name))
    db.add(b)
    db.flush()
    audit(db, user, "brand.create", "brand", b.id, {"name": b.name}, request)
    db.commit()
    return brand_out(b)


@router.put("/brands/{brand_id}")
def update_brand(brand_id: int, body: BrandIn, request: Request, user: User = Depends(require("catalog:write")),
                 db: Session = Depends(get_db)):
    b = db.get(Brand, brand_id)
    if not b:
        raise HTTPException(404, "Brand not found")
    for k, v in body.model_dump().items():
        setattr(b, k, v)
    audit(db, user, "brand.update", "brand", b.id, request=request)
    db.commit()
    return brand_out(b)


class CategoryIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    parent_id: int | None = None
    description: str = Field(default="", max_length=2000)
    sort_order: int = 0


@router.get("/categories")
def list_categories(user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    return [category_out(c) for c in db.scalars(select(Category).order_by(Category.sort_order, Category.name))]


@router.post("/categories", status_code=201)
def create_category(body: CategoryIn, request: Request, user: User = Depends(require("catalog:write")),
                    db: Session = Depends(get_db)):
    if body.parent_id and not db.get(Category, body.parent_id):
        raise HTTPException(400, "Unknown parent category")
    slug = slugify(body.name)
    if db.scalar(select(Category).where(Category.slug == slug)):
        raise HTTPException(409, "A category with this name exists")
    c = Category(**body.model_dump(), slug=slug)
    db.add(c)
    db.flush()
    audit(db, user, "category.create", "category", c.id, {"name": c.name}, request)
    db.commit()
    return category_out(c)


# ---------------------------------------------------------------- content studio asset library
@router.get("/assets")
def list_assets(product_id: int | None = None, review_status: str | None = None, kind: str | None = None,
                user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    stmt = select(Asset).order_by(Asset.updated_at.desc())
    if product_id:
        stmt = stmt.where(Asset.product_id == product_id)
    if review_status:
        stmt = stmt.where(Asset.review_status == review_status)
    if kind:
        stmt = stmt.where(Asset.kind == kind)
    return [asset_out(a) for a in db.scalars(stmt)]


@router.post("/assets", status_code=201)
def create_asset(
    request: Request,
    title: str = Form(..., min_length=2, max_length=200),
    kind: str = Form(..., pattern="^(text|image|infographic|slide|video_script|ad_copy|email|social|seo|translation|other)$"),
    body: str = Form("", max_length=200000),
    owner: str = Form("NEXORA AI", max_length=200),
    license: str = Form("Proprietary - all rights reserved", max_length=200),
    source: str = Form("human", pattern="^(human|ai|licensed_stock)$"),
    source_reference: str = Form("", max_length=2000),
    product_id: int | None = Form(None),
    file: UploadFile | None = File(None),
    user: User = Depends(require("assets:write")),
    db: Session = Depends(get_db),
):
    if product_id and not db.get(Product, product_id):
        raise HTTPException(400, "Unknown product")
    if source == "licensed_stock" and not source_reference.strip():
        raise HTTPException(400, "Licensed stock assets must record the licence source and reference")
    a = Asset(title=title, kind=kind, body=body, owner=owner, license=license, source=source,
              source_reference=source_reference, product_id=product_id, created_by=user.id)
    if file is not None and file.filename:
        try:
            a.mime_type = mime_for(file.filename)
            a.storage_key, _, _ = get_storage().put("assets", file.filename, file.file,
                                                    get_settings().max_upload_mb * 1024 * 1024)
        except StorageError as exc:
            raise HTTPException(400, str(exc))
    db.add(a)
    db.flush()
    audit(db, user, "asset.create", "asset", a.id, {"title": title, "source": source}, request)
    db.commit()
    return asset_out(a)


class AssetUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=200000)
    license: str | None = Field(default=None, max_length=200)
    source_reference: str | None = Field(default=None, max_length=2000)
    product_id: int | None = None


@router.patch("/assets/{asset_id}")
def update_asset(asset_id: int, body: AssetUpdate, request: Request, user: User = Depends(require("assets:write")),
                 db: Session = Depends(get_db)):
    a = db.get(Asset, asset_id)
    if not a:
        raise HTTPException(404, "Asset not found")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(a, k, v)
    if {"body", "license", "title"} & set(changes):
        a.version += 1
        a.review_status = "unreviewed"  # any substantive change requires re-review
    audit(db, user, "asset.update", "asset", a.id, {"fields": sorted(changes)}, request)
    db.commit()
    return asset_out(a)


class ReviewDecision(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    notes: str = Field(default="", max_length=5000)
    factual_accuracy_checked: bool = False
    originality_checked: bool = False
    license_verified: bool = False


@router.post("/assets/{asset_id}/review")
def review_asset(asset_id: int, body: ReviewDecision, request: Request, user: User = Depends(require("assets:review")),
                 db: Session = Depends(get_db)):
    a = db.get(Asset, asset_id)
    if not a:
        raise HTTPException(404, "Asset not found")
    if body.decision == "approved" and not (body.factual_accuracy_checked and body.originality_checked and body.license_verified):
        raise HTTPException(422, "Approval requires confirming factual accuracy, originality and licensing")
    a.review_status, a.review_notes = body.decision, body.notes
    audit(db, user, f"asset.{body.decision}", "asset", a.id, body.model_dump(), request)
    db.commit()
    return asset_out(a)


@router.get("/assets/{asset_id}/file")
def asset_file(asset_id: int, user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    a = db.get(Asset, asset_id)
    if not a or not a.storage_key:
        raise HTTPException(404, "No file")
    try:
        return FileResponse(get_storage().path_for(a.storage_key), media_type=a.mime_type)
    except StorageError:
        raise HTTPException(404, "No file")


# ---------------------------------------------------------------- market intelligence
class SourceIn(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    url: HttpUrl
    published_at: date | None = None
    note: str = Field(default="", max_length=2000)


class OpportunityIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    summary: str = Field(default="", max_length=10000)
    workspace: Workspace | None = None
    segment: str = Field(default="", max_length=200)
    factors: dict
    evidence_type: str = Field(default="hypothesis", pattern="^(verified|hypothesis)$")
    sources: list[SourceIn] = Field(default_factory=list, max_length=30)


def _apply_opportunity(o: Opportunity, body: OpportunityIn) -> list:
    try:
        factors = validate_factors(body.factors)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc))
    if body.evidence_type == "verified" and not body.sources:
        raise HTTPException(422, "Verified opportunities must cite at least one source")
    o.title, o.summary, o.segment = body.title, body.summary, body.segment
    o.workspace = body.workspace.value if body.workspace else None
    o.factors = factors
    o.evidence_type = body.evidence_type
    o.sources = [{"title": s.title, "url": str(s.url), "published_at": s.published_at.isoformat() if s.published_at else None,
                  "accessed_at": date.today().isoformat(), "note": s.note} for s in body.sources]
    o.score, breakdown = score(factors)
    o.confidence = confidence(o.evidence_type, o.sources)
    return breakdown


@router.get("/opportunities")
def list_opportunities(status: str | None = None, evidence_type: str | None = None,
                       user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    stmt = select(Opportunity).order_by(Opportunity.score.desc())
    if status:
        stmt = stmt.where(Opportunity.status == status)
    if evidence_type:
        stmt = stmt.where(Opportunity.evidence_type == evidence_type)
    return {"factors": FACTORS, "items": [opportunity_out(o, score(o.factors)[1]) for o in db.scalars(stmt)]}


@router.post("/opportunities", status_code=201)
def create_opportunity(body: OpportunityIn, request: Request, user: User = Depends(require("intel:write")),
                       db: Session = Depends(get_db)):
    o = Opportunity(created_by=user.id)
    breakdown = _apply_opportunity(o, body)
    db.add(o)
    db.flush()
    audit(db, user, "opportunity.create", "opportunity", o.id, {"score": o.score}, request)
    db.commit()
    return opportunity_out(o, breakdown)


@router.put("/opportunities/{opp_id}")
def update_opportunity(opp_id: int, body: OpportunityIn, request: Request, user: User = Depends(require("intel:write")),
                       db: Session = Depends(get_db)):
    o = db.get(Opportunity, opp_id)
    if not o:
        raise HTTPException(404, "Opportunity not found")
    breakdown = _apply_opportunity(o, body)
    audit(db, user, "opportunity.update", "opportunity", o.id, {"score": o.score}, request)
    db.commit()
    return opportunity_out(o, breakdown)


@router.post("/opportunities/{opp_id}/reject")
def reject_opportunity(opp_id: int, user: User = Depends(require("intel:write")), db: Session = Depends(get_db)):
    o = db.get(Opportunity, opp_id)
    if not o:
        raise HTTPException(404, "Opportunity not found")
    o.status = "rejected"
    db.commit()
    return opportunity_out(o)


@router.post("/opportunities/{opp_id}/convert", status_code=201)
def convert_opportunity(opp_id: int, request: Request, user: User = Depends(require("products:write")),
                        db: Session = Depends(get_db)):
    o = db.get(Opportunity, opp_id)
    if not o or o.status != "open":
        raise HTTPException(409, "Only open opportunities can be converted")
    research = f"Opportunity score {o.score}/100 ({o.evidence_type}, {o.confidence} confidence).\n\n{o.summary}\n\nSources:\n" + "\n".join(
        f"- {s['title']} ({s.get('published_at') or 'undated'}): {s['url']}" for s in o.sources)
    p = Product(title=o.title, slug=_unique_slug(db, slugify(o.title)), workspace=Workspace(o.workspace or "books"),
                target_market=o.segment, market_research=research, stage=Stage.research, created_by=user.id)
    db.add(p)
    db.flush()
    o.status, o.product_id = "accepted", p.id
    audit(db, user, "opportunity.convert", "opportunity", o.id, {"product_id": p.id}, request)
    db.commit()
    return {"product_id": p.id}


# ---------------------------------------------------------------- marketing
class CampaignIn(BaseModel):
    code: str = Field(min_length=2, max_length=60, pattern="^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=200)
    channel: str = Field(pattern="^(email|seo|social|ads|affiliate|referral|content)$")
    product_id: int | None = None
    budget_cents: int = Field(default=0, ge=0)
    starts_on: date | None = None
    ends_on: date | None = None


@router.get("/campaigns")
def list_campaigns(days: int = Query(90, ge=1, le=730), include_sample: bool = True,
                   user: User = Depends(require("customers:read")), db: Session = Depends(get_db)):
    end = date.today()
    return metrics.campaign_performance(db, end - timedelta(days=days - 1), end, include_sample)


@router.post("/campaigns", status_code=201)
def create_campaign(body: CampaignIn, request: Request, user: User = Depends(require("marketing:write")),
                    db: Session = Depends(get_db)):
    if db.scalar(select(Campaign).where(Campaign.code == body.code)):
        raise HTTPException(409, "Campaign code already in use")
    c = Campaign(**body.model_dump(), status="draft")
    db.add(c)
    db.flush()
    audit(db, user, "campaign.create", "campaign", c.id, {"code": c.code}, request)
    db.commit()
    return {"id": c.id, "code": c.code, "status": c.status}


@router.post("/campaigns/{campaign_id}/status")
def campaign_status(campaign_id: int, request: Request,
                    status: str = Query(..., pattern="^(awaiting_approval|active|ended)$"), user: User = Depends(require("marketing:write")), db: Session = Depends(get_db)):
    c = db.get(Campaign, campaign_id)
    if not c:
        raise HTTPException(404, "Campaign not found")
    if status == "active" and user.role.value not in ("ceo", "admin"):
        raise HTTPException(403, "Activating a campaign requires CEO or administrator approval")
    c.status = status
    audit(db, user, f"campaign.{status}", "campaign", c.id, request=request)
    db.commit()
    return {"id": c.id, "status": c.status}


# ---------------------------------------------------------------- operational calendar
class EventIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    kind: str = Field(pattern="^(research|production|review|launch|campaign|promotion|content|update)$")
    starts_on: date
    ends_on: date | None = None
    recurrence: str = Field(default="none", pattern="^(none|weekly|monthly)$")
    product_id: int | None = None
    notes: str = Field(default="", max_length=5000)


def _occurrences(e: CalendarEvent, start: date, end: date):
    d = e.starts_on
    i = 0
    while d <= end and i < 1000:
        if d >= start:
            yield d
        if e.recurrence == "weekly":
            d = d + timedelta(days=7)
        elif e.recurrence == "monthly":
            i += 1
            m = e.starts_on.month - 1 + i
            y, m = e.starts_on.year + m // 12, m % 12 + 1
            d = date(y, m, min(e.starts_on.day, cal.monthrange(y, m)[1]))
            continue
        else:
            break
        i += 1


@router.get("/calendar")
def calendar_view(start: date, end: date, user: User = Depends(require("products:read")), db: Session = Depends(get_db)):
    if (end - start).days > 400 or end < start:
        raise HTTPException(400, "Choose a range of up to 400 days")
    out = []
    for e in db.scalars(select(CalendarEvent).where(CalendarEvent.starts_on <= end)):
        for d in _occurrences(e, start, end):
            out.append({"id": e.id, "title": e.title, "kind": e.kind, "date": d.isoformat(), "recurrence": e.recurrence,
                        "product_id": e.product_id, "notes": e.notes,
                        "ends_on": e.ends_on.isoformat() if e.ends_on and e.recurrence == "none" else None})
    return sorted(out, key=lambda x: x["date"])


@router.post("/calendar", status_code=201)
def create_event(body: EventIn, request: Request, user: User = Depends(require("calendar:write")), db: Session = Depends(get_db)):
    if body.ends_on and body.ends_on < body.starts_on:
        raise HTTPException(400, "End date must be on or after the start date")
    e = CalendarEvent(**body.model_dump(), created_by=user.id)
    db.add(e)
    db.flush()
    audit(db, user, "calendar.create", "calendar_event", e.id, request=request)
    db.commit()
    return {"id": e.id}


@router.delete("/calendar/{event_id}", status_code=204)
def delete_event(event_id: int, request: Request, user: User = Depends(require("calendar:write")), db: Session = Depends(get_db)):
    e = db.get(CalendarEvent, event_id)
    if not e:
        raise HTTPException(404, "Event not found")
    audit(db, user, "calendar.delete", "calendar_event", e.id, request=request)
    db.delete(e)
    db.commit()

