from __future__ import annotations

from .models import (
    AgentRun, Asset, Brand, Category, Opportunity, Order, PriceOption, Product, ProductFile, SupportTicket, User,
    utcnow,
)


def user_out(u: User) -> dict:
    return {
        "id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role.value, "is_active": u.is_active,
        "country": u.country, "created_at": u.created_at.isoformat(), "is_sample": u.is_sample,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "mfa_enabled": bool(u.mfa_enabled),
        "mfa_recovery_codes_left": len(u.mfa_recovery_hashes or []) if u.mfa_enabled else 0,
    }


def price_out(po: PriceOption) -> dict:
    now = utcnow()
    return {
        "id": po.id, "name": po.name, "description": po.description, "license_type": po.license_type,
        "price_cents": po.price_cents, "promo_price_cents": po.promo_price_cents,
        "promo_ends_at": po.promo_ends_at.isoformat() if po.promo_ends_at else None,
        "effective_price_cents": po.effective_price_cents(now), "currency": po.currency,
        "billing_interval": po.billing_interval, "is_active": po.is_active,
    }


def file_out(f: ProductFile) -> dict:
    return {
        "id": f.id, "kind": f.kind, "filename": f.filename, "mime_type": f.mime_type, "size_bytes": f.size_bytes,
        "sha256": f.sha256, "product_version": f.product_version, "created_at": f.created_at.isoformat(),
    }


def brand_out(b: Brand | None) -> dict | None:
    if b is None:
        return None
    return {
        "id": b.id, "name": b.name, "slug": b.slug, "logo_url": b.logo_url, "colors": b.colors,
        "typography": b.typography, "guidelines": b.guidelines, "target_audience": b.target_audience,
        "positioning": b.positioning, "is_sample": b.is_sample,
    }


def category_out(c: Category | None) -> dict | None:
    if c is None:
        return None
    return {"id": c.id, "name": c.name, "slug": c.slug, "parent_id": c.parent_id, "description": c.description}


def product_card(p: Product) -> dict:
    active = [po for po in p.price_options if po.is_active]
    cheapest = min(active, key=lambda po: po.effective_price_cents()) if active else None
    return {
        "id": p.id, "slug": p.slug, "title": p.title, "subtitle": p.subtitle, "workspace": p.workspace.value,
        "cover_url": p.cover_url, "cover_color": p.cover_color, "formats": p.formats, "language": p.language,
        "category": category_out(p.category), "brand": {"name": p.brand.name, "slug": p.brand.slug} if p.brand else None,
        "from_price": price_out(cheapest) if cheapest else None, "is_featured": p.is_featured,
        "published_at": p.published_at.isoformat() if p.published_at else None, "tags": p.tags, "is_sample": p.is_sample,
    }


def product_public(p: Product) -> dict:
    data = product_card(p)
    data.update(
        description=p.description, benefits=p.benefits, contents_list=p.contents_list, faq=p.faq,
        license_summary=p.license_summary, version=p.version,
        price_options=[price_out(po) for po in p.price_options if po.is_active],
        previews=[file_out(f) for f in p.files if f.kind == "preview"],
        deliverable_formats=sorted({f.filename.rsplit(".", 1)[-1].upper() for f in p.files if f.kind == "deliverable"}),
    )
    return data


def product_admin(p: Product) -> dict:
    data = product_public(p)
    data.update(
        stage=p.stage.value, target_market=p.target_market, customer_persona=p.customer_persona,
        market_research=p.market_research, production_brief=p.production_brief, outline=p.outline, content=p.content,
        brand_id=p.brand_id, category_id=p.category_id, is_subscription=p.is_subscription,
        production_cost_cents=p.production_cost_cents, lock_version=p.lock_version,
        price_options=[price_out(po) for po in p.price_options],
        files=[file_out(f) for f in p.files], created_at=p.created_at.isoformat(), updated_at=p.updated_at.isoformat(),
    )
    return data


def asset_out(a: Asset) -> dict:
    return {
        "id": a.id, "title": a.title, "kind": a.kind, "body": a.body, "has_file": bool(a.storage_key),
        "mime_type": a.mime_type, "owner": a.owner, "license": a.license, "source": a.source,
        "source_reference": a.source_reference, "product_id": a.product_id, "version": a.version,
        "review_status": a.review_status, "review_notes": a.review_notes,
        "created_at": a.created_at.isoformat(), "updated_at": a.updated_at.isoformat(),
    }


def opportunity_out(o: Opportunity, breakdown: list | None = None) -> dict:
    return {
        "id": o.id, "title": o.title, "summary": o.summary, "workspace": o.workspace, "segment": o.segment,
        "factors": o.factors, "score": o.score, "evidence_type": o.evidence_type, "confidence": o.confidence,
        "sources": o.sources, "status": o.status, "product_id": o.product_id, "is_sample": o.is_sample,
        "created_at": o.created_at.isoformat(), "breakdown": breakdown,
    }


def order_out(o: Order, include_customer: bool = False) -> dict:
    data = {
        "id": o.id, "number": o.number, "status": o.status.value, "currency": o.currency,
        "subtotal_cents": o.subtotal_cents, "discount_cents": o.discount_cents, "total_cents": o.total_cents,
        "refunded_cents": o.refunded_cents, "fee_cents": o.fee_cents, "country": o.country,
        "tax_cents": o.tax_cents or 0, "kind": o.kind or "one_time", "coupon_code": o.coupon_code,
        "campaign_code": o.campaign_code, "created_at": o.created_at.isoformat(),
        "paid_at": o.paid_at.isoformat() if o.paid_at else None, "is_sample": o.is_sample,
        "items": [
            {"product_id": i.product_id, "title": i.title, "license_type": i.license_type,
             "unit_price_cents": i.unit_price_cents, "quantity": i.quantity}
            for i in o.items
        ],
    }
    if include_customer:
        data["customer"] = {"id": o.customer.id, "email": o.customer.email, "full_name": o.customer.full_name}
    return data


def ticket_out(t: SupportTicket) -> dict:
    return {
        "id": t.id, "customer_id": t.customer_id, "kind": t.kind, "subject": t.subject, "body": t.body,
        "order_id": t.order_id, "status": t.status, "resolution": t.resolution, "assigned_to": t.assigned_to,
        "created_at": t.created_at.isoformat(), "updated_at": t.updated_at.isoformat(),
    }


def run_out(r: AgentRun) -> dict:
    return {
        "id": r.id, "agent_key": r.agent_key, "product_id": r.product_id, "task": r.task, "status": r.status,
        "output": r.output, "error": r.error, "provider": r.provider, "model": r.model, "tokens_in": r.tokens_in,
        "tokens_out": r.tokens_out, "cost_microusd": r.cost_microusd, "duration_ms": r.duration_ms,
        "created_by": r.created_by, "reviewed_by": r.reviewed_by, "created_at": r.created_at.isoformat(),
    }
