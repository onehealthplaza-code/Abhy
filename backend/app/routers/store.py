"""Public marketplace API: catalog browsing, product pages, previews, newsletter, reviews."""
from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..db import get_db
from ..models import (
    Category, Entitlement, NewsletterSubscriber, Order, PolicyDocument, OrderItem, OrderStatus, PriceOption, Product, ProductFile,
    ProductRelation, Review, Stage, User, Workspace, utcnow,
)
from ..security import RateLimiter, client_ip, get_current_user, get_optional_user
from ..services import email as mail
from ..services import bundles, support
from ..serializers import category_out, product_card, product_public
from ..services.storage import StorageError, get_storage

router = APIRouter(prefix="/api/store", tags=["store"])


def _published():
    return (
        select(Product)
        .where(Product.stage == Stage.published)
        .options(selectinload(Product.price_options), selectinload(Product.category), selectinload(Product.brand),
                 selectinload(Product.files))
    )


def _ratings(db: Session, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    rows = db.execute(
        select(Review.product_id, func.avg(Review.rating), func.count())
        .where(Review.product_id.in_(ids), Review.status == "approved").group_by(Review.product_id)
    ).all()
    return {pid: {"average": round(float(avg), 1), "count": n} for pid, avg, n in rows}


def _cards(db: Session, products: list[Product]) -> list[dict]:
    ratings = _ratings(db, [p.id for p in products])
    out = []
    for p in products:
        c = product_card(p)
        c["rating"] = ratings.get(p.id)
        out.append(c)
    return out


@router.get("/status")
def store_status():
    s = get_settings()
    return {"payments_enabled": s.payments_configured, "base_currency": s.base_currency}


@router.get("/categories")
def categories(db: Session = Depends(get_db)):
    counts = dict(db.execute(
        select(Product.category_id, func.count()).where(Product.stage == Stage.published).group_by(Product.category_id)
    ).all())
    return [{**category_out(c), "product_count": counts.get(c.id, 0)}
            for c in db.scalars(select(Category).order_by(Category.sort_order, Category.name))]


@router.get("/home")
def home(db: Session = Depends(get_db)):
    featured = list(db.scalars(_published().where(Product.is_featured.is_(True)).limit(6)))
    new = list(db.scalars(_published().order_by(Product.published_at.desc()).limit(8)))
    best_ids = [pid for pid, _ in db.execute(
        select(OrderItem.product_id, func.sum(OrderItem.quantity).label("units"))
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.status == OrderStatus.paid, Order.is_sample.is_(False))
        .group_by(OrderItem.product_id).order_by(func.sum(OrderItem.quantity).desc()).limit(8)
    ).all()]
    best = {p.id: p for p in db.scalars(_published().where(Product.id.in_(best_ids)))} if best_ids else {}
    promos = list(db.scalars(_published().where(Product.price_options.any(PriceOption.promo_price_cents.is_not(None))).limit(4)))
    testimonials = db.execute(
        select(Review, Product.title, User.full_name)
        .join(Product, Product.id == Review.product_id).join(User, User.id == Review.customer_id)
        .where(Review.status == "approved", Review.rating >= 4, Review.verified_purchase.is_(True))
        .order_by(Review.created_at.desc()).limit(6)
    ).all()
    return {
        "featured": _cards(db, featured),
        "new_arrivals": _cards(db, new),
        "best_sellers": _cards(db, [best[i] for i in best_ids if i in best]),
        "special_offers": _cards(db, promos),
        "categories": categories(db),
        "testimonials": [
            {"rating": r.rating, "title": r.title, "body": r.body, "product": title,
             "author": (name or "Verified customer").split(" ")[0]}
            for r, title, name in testimonials
        ],
    }


@router.get("/products")
def list_products(
    q: str | None = Query(None, max_length=100),
    category: str | None = None,
    workspace: Workspace | None = None,
    fmt: str | None = Query(None, alias="format", max_length=10),
    max_price_cents: int | None = Query(None, ge=0),
    sort: str = Query("newest", pattern="^(newest|price_asc|price_desc|title)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(24, ge=1, le=60),
    db: Session = Depends(get_db),
):
    stmt = _published()
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Product.title).like(like), func.lower(Product.subtitle).like(like),
                              func.lower(Product.description).like(like)))
    if category:
        cat = db.scalar(select(Category).where(Category.slug == category))
        if not cat:
            return {"items": [], "total": 0, "page": page, "page_size": page_size}
        child_ids = [c.id for c in db.scalars(select(Category).where(Category.parent_id == cat.id))]
        stmt = stmt.where(Product.category_id.in_([cat.id, *child_ids]))
    if workspace:
        stmt = stmt.where(Product.workspace == workspace)
    products = list(db.scalars(stmt))
    if fmt:
        products = [p for p in products if fmt.upper() in [f.upper() for f in p.formats]]
    cards = _cards(db, products)
    if max_price_cents is not None:
        cards = [c for c in cards if c["from_price"] and c["from_price"]["effective_price_cents"] <= max_price_cents]
    price = lambda c: c["from_price"]["effective_price_cents"] if c["from_price"] else 0  # noqa: E731
    if sort == "price_asc":
        cards.sort(key=price)
    elif sort == "price_desc":
        cards.sort(key=price, reverse=True)
    elif sort == "title":
        cards.sort(key=lambda c: c["title"].lower())
    else:
        cards.sort(key=lambda c: c["published_at"] or "", reverse=True)
    total = len(cards)
    start = (page - 1) * page_size
    return {"items": cards[start:start + page_size], "total": total, "page": page, "page_size": page_size}


@router.get("/products/{slug}")
def product_detail(slug: str, db: Session = Depends(get_db)):
    p = db.scalar(_published().where(Product.slug == slug))
    if not p:
        raise HTTPException(404, "Product not found")
    data = product_public(p)
    data["rating"] = _ratings(db, [p.id]).get(p.id)
    reviews = db.execute(
        select(Review, User.full_name).join(User, User.id == Review.customer_id)
        .where(Review.product_id == p.id, Review.status == "approved").order_by(Review.created_at.desc()).limit(20)
    ).all()
    data["reviews"] = [
        {"id": r.id, "rating": r.rating, "title": r.title, "body": r.body, "verified_purchase": r.verified_purchase,
         "author": (n or "Customer").split(" ")[0], "created_at": r.created_at.isoformat()} for r, n in reviews
    ]
    rel = db.execute(select(ProductRelation.related_id, ProductRelation.kind).where(ProductRelation.product_id == p.id)).all()
    rel_ids = [r for r, _ in rel]
    related = list(db.scalars(_published().where(Product.id.in_(rel_ids)))) if rel_ids else []
    if len(related) < 4 and p.category_id:
        related += list(db.scalars(_published().where(Product.category_id == p.category_id, Product.id != p.id,
                                                      Product.id.not_in(rel_ids or [0])).limit(4 - len(related))))
    kinds = dict(rel)
    data["related"] = [{**c, "relation": kinds.get(c["id"], "related")} for c in _cards(db, related)
                       if kinds.get(c["id"]) != "bundle_item"]
    included = [x for x in bundles.included_products(db, p.id) if x.stage == Stage.published]
    data["bundle_items"] = _cards(db, included)
    return data


@router.get("/previews/{file_id}")
def preview_file(file_id: int, db: Session = Depends(get_db)):
    f = db.get(ProductFile, file_id)
    if not f or f.kind != "preview":
        raise HTTPException(404, "Preview not found")
    product = db.get(Product, f.product_id)
    if not product or product.stage != Stage.published:
        raise HTTPException(404, "Preview not found")
    inline = f.mime_type.startswith("image/") or f.mime_type == "application/pdf"
    try:
        return get_storage().response(f.storage_key, f.mime_type, f.filename, inline=inline)
    except StorageError:
        raise HTTPException(404, "Preview not found")


class NewsletterIn(BaseModel):
    email: EmailStr
    source: str = Field(default="homepage", max_length=60)


newsletter_limiter = RateLimiter(limit=5, window_seconds=3600, name="newsletter")


@router.post("/newsletter", status_code=201)
def newsletter(body: NewsletterIn, request: Request, db: Session = Depends(get_db)):
    """Double opt-in: the address is only mailed after the owner clicks the confirmation link."""
    email = body.email.lower()
    newsletter_limiter.check(client_ip(request))
    sub = db.scalar(select(NewsletterSubscriber).where(NewsletterSubscriber.email == email))
    if sub is None:
        sub = NewsletterSubscriber(email=email, source=body.source)
        db.add(sub)
    if not sub.confirmed or sub.unsubscribed_at is not None:
        token = secrets.token_urlsafe(24)
        sub.confirm_token_hash = hashlib.sha256(token.encode()).hexdigest()
        db.commit()
        mail.newsletter_confirm(db, email, token)
    # Same response whether or not the address exists, to avoid leaking subscriber lists.
    return {"ok": True, "message": "Thanks! Please confirm your subscription from the email we send you."}


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


@router.post("/newsletter/confirm")
def newsletter_confirm(body: TokenIn, db: Session = Depends(get_db)):
    sub = db.scalar(select(NewsletterSubscriber).where(
        NewsletterSubscriber.confirm_token_hash == hashlib.sha256(body.token.encode()).hexdigest()))
    if not sub:
        raise HTTPException(400, "This confirmation link is invalid or was already used")
    sub.confirmed, sub.confirmed_at, sub.unsubscribed_at, sub.confirm_token_hash = True, utcnow(), None, None
    db.commit()
    return {"ok": True, "message": "Subscription confirmed."}


class UnsubIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    sig: str = Field(min_length=32, max_length=32)


@router.post("/newsletter/unsubscribe")
def newsletter_unsubscribe(body: UnsubIn, db: Session = Depends(get_db)):
    """Works without signing in (link from any marketing email). Also turns off cart reminders."""
    email = body.email.lower()
    if not hmac.compare_digest(body.sig, mail.unsubscribe_sig(email)):
        raise HTTPException(400, "This unsubscribe link is invalid")
    sub = db.scalar(select(NewsletterSubscriber).where(NewsletterSubscriber.email == email))
    if sub and sub.unsubscribed_at is None:
        sub.unsubscribed_at = utcnow()
        sub.confirmed = False
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user:
        user.marketing_opt_in = False
    db.commit()
    return {"ok": True, "message": "You are unsubscribed from NEXORA AI marketing emails."}


class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    title: str = Field(default="", max_length=200)
    body: str = Field(default="", max_length=5000)


@router.post("/products/{slug}/reviews", status_code=201)
def create_review(slug: str, body: ReviewIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = db.scalar(select(Product).where(Product.slug == slug, Product.stage == Stage.published))
    if not p:
        raise HTTPException(404, "Product not found")
    owns = db.scalar(select(Entitlement).where(Entitlement.customer_id == user.id, Entitlement.product_id == p.id,
                                               Entitlement.revoked_at.is_(None)))
    if not owns:
        raise HTTPException(403, "Only customers who purchased this product can review it")
    if db.scalar(select(Review).where(Review.product_id == p.id, Review.customer_id == user.id)):
        raise HTTPException(409, "You have already reviewed this product")
    db.add(Review(product_id=p.id, customer_id=user.id, rating=body.rating, title=body.title.strip(),
                  body=body.body.strip(), verified_purchase=True))
    db.commit()
    return {"ok": True, "message": "Thank you. Your review will appear once moderated."}


# ---------------------------------------------------------------- help centre & support assistant
support_limiter = RateLimiter(limit=20, window_seconds=600, name="support")


class SupportAskIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


@router.post("/support/ask")
def support_ask(body: SupportAskIn, request: Request, user: User | None = Depends(get_optional_user),
                db: Session = Depends(get_db)):
    support_limiter.check(client_ip(request))
    return support.answer(db, body.question, user.id if user else None)


@router.get("/policies")
def list_policies(db: Session = Depends(get_db)):
    docs = db.scalars(select(PolicyDocument).where(PolicyDocument.is_published.is_(True)).order_by(PolicyDocument.title))
    return [{"slug": d.slug, "title": d.title, "updated_at": d.updated_at.isoformat()} for d in docs]


@router.get("/policies/{slug}")
def get_policy(slug: str, db: Session = Depends(get_db)):
    d = db.scalar(select(PolicyDocument).where(PolicyDocument.slug == slug, PolicyDocument.is_published.is_(True)))
    if not d:
        raise HTTPException(404, "Page not found")
    return {"slug": d.slug, "title": d.title, "body": d.body, "updated_at": d.updated_at.isoformat()}
