"""Bootstrap the database.

    python -m app.seed                # create tables, agents and the CEO account only
    python -m app.seed --demo         # also load SAMPLE data (all flagged is_sample=True)

The CEO password comes from NEXORA_CEO_PASSWORD; if unset a random one is generated and printed once.
Sample data exists to exercise the UI. It is labelled everywhere and can be excluded from analytics.
Sample products cannot be purchased, and sample orders never grant download access.
"""
from __future__ import annotations

import io
import os
import random
import secrets
import sys
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from .db import SessionLocal, init_db
from .models import (
    Asset, Brand, CalendarEvent, Campaign, Category, ExchangeRate, Expense, Opportunity, Order, OrderItem, OrderStatus,
    PriceOption, Product, ProductFile, Role, Stage, User, WorkflowEvent, Workspace, utcnow,
)
from .security import hash_password
from .services.ai.agents import ensure_agents
from .services.scoring import confidence, score
from .services.storage import get_storage

CATEGORIES = [
    ("Ebooks & Guides", "Long-form publications and professional handbooks"),
    ("Business Toolkits", "Plans, frameworks and management toolkits"),
    ("Financial Templates", "Spreadsheets and models"),
    ("Research Reports", "Market and industry intelligence"),
    ("Courses", "Structured learning programmes"),
    ("Presentations", "Slide decks and infographics"),
    ("Creative Assets", "Design kits and visual resources"),
    ("Software & Tools", "Micro-applications and web tools"),
]

PRODUCTS = [
    ("The Remote Operations Playbook", "Systems for running a distributed team", Workspace.books, 0, "#1d4ed8",
     ["PDF", "EPUB"], 2900, ["Personal", "Team (up to 10)"]),
    ("Startup Financial Model Pro", "A 36-month three-statement model", Workspace.financial_templates, 2, "#0f766e",
     ["XLSX"], 4900, ["Single business", "Advisor (unlimited clients)"]),
    ("Digital Product Launch Toolkit", "Checklists, templates and timelines", Workspace.business_toolkits, 1, "#7c3aed",
     ["PDF", "DOCX", "XLSX"], 3900, ["Personal", "Commercial"]),
    ("Pricing Strategy Handbook", "Value-based pricing for small companies", Workspace.books, 0, "#b45309",
     ["PDF"], 1900, ["Personal"]),
    ("SaaS Metrics Dashboard Template", "Track MRR, churn and CAC", Workspace.financial_templates, 2, "#0369a1",
     ["XLSX", "CSV"], 2900, ["Personal", "Team"]),
    ("Investor Pitch Deck System", "A 20-slide narrative framework", Workspace.presentations, 5, "#be123c",
     ["PPTX", "PDF"], 5900, ["Personal", "Commercial"]),
    ("Customer Research Interview Course", "Five modules with exercises", Workspace.courses, 4, "#4338ca",
     ["PDF", "ZIP"], 7900, ["Individual", "Team (up to 10)"]),
    ("Brand Identity Starter Kit", "Logo grids, palettes and type scales", Workspace.creative_assets, 6, "#15803d",
     ["ZIP", "PNG"], 3400, ["Personal", "Commercial"]),
]

COUNTRIES = ["US", "GB", "DE", "CA", "AU", "NG", "IN", "FR", "NL", "AE", "ZA", "BR"]


def ensure_ceo(db) -> None:
    if db.scalar(select(User).where(User.role == Role.ceo)):
        return
    email = os.environ.get("NEXORA_CEO_EMAIL", "ceo@nexora.example.com")
    password = os.environ.get("NEXORA_CEO_PASSWORD")
    generated = password is None
    password = password or secrets.token_urlsafe(14)
    db.add(User(email=email, full_name="Chief Executive", role=Role.ceo, password_hash=hash_password(password)))
    db.commit()
    print(f"CEO account: {email}" + (f"  password (shown once): {password}" if generated else "  (password from env)"))


def _write_file(db, product: Product, kind: str, filename: str, content: str | bytes, mime: str) -> None:
    raw = content.encode() if isinstance(content, str) else content
    key, size, digest = get_storage().put(f"products/{product.id}/{kind}", filename, io.BytesIO(raw), 50_000_000)
    db.add(ProductFile(product_id=product.id, kind=kind, filename=filename, storage_key=key, mime_type=mime,
                       size_bytes=size, sha256=digest))


def load_demo(db) -> None:
    if db.scalar(select(Product).where(Product.is_sample.is_(True))):
        print("Sample data already loaded")
        return
    rnd = random.Random(42)
    demo_pw = os.environ.get("NEXORA_DEMO_PASSWORD", "Demo-Password-2026!")
    staff = []
    for role, name in [(Role.admin, "Ada Admin"), (Role.editor, "Eli Editor"), (Role.marketing, "Mia Marketing"),
                       (Role.finance, "Fin Finance"), (Role.support, "Sam Support")]:
        u = User(email=f"{role.value}@nexora.example.com", full_name=name, role=role, password_hash=hash_password(demo_pw), is_sample=True)
        db.add(u)
        staff.append(u)
    brands = [
        Brand(name="Nexora Press", slug="nexora-press", colors=["#1d4ed8", "#0f172a", "#f8fafc"], typography="Inter / Source Serif",
              guidelines="Clear, practical, evidence-led. No hype.", target_audience="Founders and operators",
              positioning="Practical professional knowledge", is_sample=True),
        Brand(name="Ledgerline", slug="ledgerline", colors=["#0f766e", "#022c22", "#f0fdfa"], typography="Inter / JetBrains Mono",
              guidelines="Precise, numerate, transparent formulas.", target_audience="Finance leads at small companies",
              positioning="Trustworthy financial templates", is_sample=True),
    ]
    db.add_all(brands)
    cats = []
    for i, (name, desc) in enumerate(CATEGORIES):
        c = Category(name=name, slug=name.lower().replace(" & ", "-").replace(" ", "-"), description=desc, sort_order=i)
        db.add(c)
        cats.append(c)
    db.flush()

    products = []
    for i, (title, subtitle, ws, cat_i, color, formats, price, tiers) in enumerate(PRODUCTS):
        p = Product(
            title=title, subtitle=subtitle, slug=title.lower().replace(" ", "-"), workspace=ws,
            brand_id=brands[1 if ws == Workspace.financial_templates else 0].id, category_id=cats[cat_i].id,
            description=f"SAMPLE LISTING. {title} is a demonstration product used to exercise the NEXORA AI marketplace. "
                        f"{subtitle}. Replace this listing with your own original product before launch.",
            benefits=["Save hours of set-up time", "Structured, step-by-step approach", "Editable source files",
                      "Free updates within the same major version"],
            contents_list=[f"Section {n}: placeholder chapter" for n in range(1, 6)],
            faq=[{"q": "How do I receive the files?", "a": "Immediately after payment is confirmed, the files appear in your library."},
                 {"q": "Can I use this commercially?", "a": "Only with a Commercial, Team or Advisor licence as described in the licence terms."}],
            formats=formats, cover_color=color, language="en", tags=[ws.value.replace("_", " ")],
            license_summary="Personal licence: use by one individual. Commercial/Team licences extend use as named. Resale or redistribution of the files is prohibited.",
            target_market="SAMPLE: founders and small-business operators", customer_persona="SAMPLE persona",
            market_research="SAMPLE research notes", outline="1. Sample outline", content="Sample content.",
            stage=Stage.published if i < 7 else Stage.quality_control, is_featured=i in (0, 1, 2, 5),
            production_cost_cents=rnd.choice([15000, 30000, 60000, 90000]), is_sample=True,
            published_at=utcnow() - timedelta(days=80 - i * 5) if i < 7 else None, created_by=None,
        )
        for t, tier in enumerate(tiers):
            p.price_options.append(PriceOption(name=tier, license_type="personal" if t == 0 else "commercial",
                                               price_cents=price * (1 if t == 0 else 3),
                                               promo_price_cents=int(price * 0.8) if i == 3 and t == 0 else None))
        db.add(p)
        products.append(p)
    db.flush()
    for p in products:
        db.add(WorkflowEvent(product_id=p.id, from_stage=None, to_stage=p.stage.value, note="Sample data import"))
        _write_file(db, p, "preview", "preview-sample.md", f"# {p.title}\n\nSAMPLE preview chapter.\n", "text/markdown")
        _write_file(db, p, "deliverable", f"{p.slug}-sample.md", f"# {p.title}\n\nSAMPLE deliverable content.\n", "text/markdown")
        db.add(Asset(title=f"{p.title} cover brief", kind="text", body="Sample cover brief", product_id=p.id,
                     review_status="approved", review_notes="Sample data"))

    customers = []
    for n in range(60):
        country = rnd.choice(COUNTRIES)
        c = User(email=f"sample.customer{n}@example.com", full_name=f"Sample Customer {n}", role=Role.customer,
                 country=country, password_hash=hash_password(secrets.token_urlsafe(16)), is_sample=True,
                 created_at=utcnow() - timedelta(days=rnd.randint(0, 120)))
        db.add(c)
        customers.append(c)
    db.flush()

    campaigns = [
        Campaign(code="LAUNCH-SPRING", name="Spring launch email", channel="email", budget_cents=50000, status="active", is_sample=True),
        Campaign(code="ADS-FINMODEL", name="Financial model search ads", channel="ads", budget_cents=150000, status="active", is_sample=True),
        Campaign(code="SOCIAL-PLAYBOOK", name="Playbook social series", channel="social", budget_cents=30000, status="ended", is_sample=True),
    ]
    db.add_all(campaigns)
    published = [p for p in products if p.stage == Stage.published]
    today = date.today()
    for n in range(220):
        c = rnd.choice(customers)
        p = rnd.choice(published)
        po = rnd.choice(p.price_options)
        paid_at = datetime.combine(today - timedelta(days=rnd.randint(0, 89)), datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=rnd.randint(0, 23))
        status = OrderStatus.refunded if rnd.random() < 0.03 else OrderStatus.paid
        total = po.effective_price_cents()
        o = Order(number=f"SAMPLE-{n:05d}", customer_id=c.id, status=status, currency="USD", subtotal_cents=total,
                  total_cents=total, fee_cents=round(total * 0.029) + 30, refunded_cents=total if status == OrderStatus.refunded else 0,
                  country=c.country, campaign_code=rnd.choice([None, None, None] + [k.code for k in campaigns]),
                  payment_provider="sample", paid_at=paid_at, created_at=paid_at, is_sample=True)
        o.items.append(OrderItem(product_id=p.id, price_option_id=po.id, title=f"{p.title} — {po.name}",
                                 license_type=po.license_type, unit_price_cents=total))
        db.add(o)
    for n in range(25):  # abandoned/pending checkouts for conversion metrics
        c = rnd.choice(customers)
        created = utcnow() - timedelta(days=rnd.randint(0, 60))
        db.add(Order(number=f"SAMPLE-P{n:04d}", customer_id=c.id, status=OrderStatus.canceled, currency="USD",
                     subtotal_cents=2900, total_cents=2900, created_at=created, is_sample=True, payment_provider="sample"))

    for d in range(0, 90, 7):
        day = today - timedelta(days=d)
        db.add(Expense(category="marketing", description="SAMPLE ad spend", amount_cents=rnd.randint(8000, 20000),
                       incurred_on=day, campaign_code="ADS-FINMODEL", is_sample=True))
        db.add(Expense(category="operating", description="SAMPLE hosting & tools", amount_cents=4500, incurred_on=day, is_sample=True))
        db.add(Expense(category="ai_api", description="SAMPLE AI API invoice", amount_cents=rnd.randint(1000, 4000),
                       incurred_on=day, product_id=rnd.choice(products).id, is_sample=True))
    db.add(Expense(category="marketing", description="SAMPLE email platform", amount_cents=9000, incurred_on=today - timedelta(days=20),
                   campaign_code="LAUNCH-SPRING", is_sample=True))
    for p in products:
        db.add(Expense(category="production", description=f"SAMPLE production: {p.title}", amount_cents=p.production_cost_cents,
                       incurred_on=today - timedelta(days=rnd.randint(30, 85)), product_id=p.id, is_sample=True))
    db.add(Expense(category="marketing", description="SAMPLE forecast: Q-next ads", amount_cents=300000,
                   incurred_on=today + timedelta(days=20), is_forecast=True, is_sample=True))
    db.add(ExchangeRate(currency="EUR", rate_to_base=1.08, as_of=today - timedelta(days=120),
                        source="SAMPLE rate - replace with your bank or ECB reference rate"))

    opps = [
        ("AI policy templates for small clinics", "Hypothesis: small clinics need ready-made AI usage policies.", "business_toolkits",
         {"demand_evidence": 6, "competition": 3, "differentiation": 7, "margin_potential": 8, "production_cost": 4,
          "purchasing_power": 7, "distribution": 5, "ip_risk": 2}),
        ("Freelancer tax-year spreadsheet (UK)", "Hypothesis: freelancers want a self-assessment tracker.", "financial_templates",
         {"demand_evidence": 7, "competition": 7, "differentiation": 4, "margin_potential": 7, "production_cost": 2,
          "purchasing_power": 5, "distribution": 7, "ip_risk": 1}),
        ("Climate-risk report for logistics SMEs", "Hypothesis: SMEs need plain-language climate risk summaries.", "research_reports",
         {"demand_evidence": 4, "competition": 2, "differentiation": 8, "margin_potential": 8, "production_cost": 8,
          "purchasing_power": 7, "distribution": 4, "ip_risk": 3}),
    ]
    for title, summary, ws, f in opps:
        factors = {k: {"score": v, "rationale": "SAMPLE rationale - replace with evidence"} for k, v in f.items()}
        s, _ = score(factors)
        db.add(Opportunity(title=title, summary=summary, workspace=ws, segment="SAMPLE segment", factors=factors,
                           score=s, evidence_type="hypothesis", confidence=confidence("hypothesis", []), is_sample=True))
    for title, kind, offset, rec in [("Weekly editorial review", "review", 0, "weekly"),
                                     ("Monthly product research sprint", "research", 2, "monthly"),
                                     ("Launch: Brand Identity Starter Kit", "launch", 10, "none"),
                                     ("Summer promotion", "promotion", 25, "none")]:
        db.add(CalendarEvent(title=title, kind=kind, starts_on=today + timedelta(days=offset), recurrence=rec))
    db.commit()
    print(f"Loaded SAMPLE data. Demo staff accounts: admin|editor|marketing|finance|support@nexora.example.com / {demo_pw}")


POLICY_TEMPLATES = [
    ("refund-policy", "Refund policy",
     "[DRAFT TEMPLATE - needs review against the consumer law of your country of registration before publishing]\n\n"
     "Digital products are delivered immediately after payment. You can request a refund from Account > Support "
     "within [NUMBER] days of purchase. Approved refunds are returned to the original payment method and access to "
     "the product's files ends when the refund is issued."),
    ("downloads-and-access", "Downloads and access",
     "After payment is confirmed, your purchases appear in Account > Library. Download links are created on demand "
     "and expire after a few minutes; open your library again to get a fresh link. Subscriptions give access while "
     "the subscription is active, including until the end of a period you have already paid for after cancelling."),
    ("licenses", "Licenses",
     "[DRAFT TEMPLATE - confirm license terms with legal counsel]\n\nPersonal license: use by one person. "
     "Team license: use within one organization by up to [NUMBER] people. Resale or redistribution of the files is not permitted."),
    ("subscriptions", "Subscriptions and billing",
     "Subscriptions renew automatically each month or year. Cancel any time from Account > Subscriptions; access "
     "continues until the end of the paid period. Taxes, where applicable, are calculated at checkout."),
    ("terms", "Terms of sale",
     "[DRAFT TEMPLATE - must be completed with your legal entity name, registered address, governing law and consumer "
     "rights for the countries you sell to, then reviewed by a lawyer before publishing]\n\n"
     "These terms apply to purchases from [LEGAL ENTITY NAME], [REGISTERED ADDRESS]. Prices are shown before tax; "
     "applicable tax is calculated at checkout. Digital products are supplied immediately after payment is confirmed. "
     "[STATEMENT ON THE STATUTORY WITHDRAWAL RIGHT FOR DIGITAL CONTENT IN YOUR JURISDICTIONS]. Licences are described on "
     "each product page. Contact: [SUPPORT EMAIL]."),
    ("privacy", "Privacy notice",
     "[DRAFT TEMPLATE - must be completed with your legal entity, address, data-protection contact and the laws that apply]\n\n"
     "We collect your email, name, country and order history to deliver purchases and provide support. Payments are "
     "processed by Stripe; we never see or store card numbers. You can download all your data or delete your account "
     "at any time from Account > Security. Paid orders are kept, without your name or email, for tax records."),
]


def ensure_policy_templates(db) -> None:
    """Unpublished drafts only: a person must review (and for legal text, complete) them before publishing."""
    from .models import PolicyDocument

    existing = set(db.scalars(select(PolicyDocument.slug)))
    for slug, title, body in POLICY_TEMPLATES:
        if slug not in existing:
            db.add(PolicyDocument(slug=slug, title=title, body=body, is_published=False))
    db.commit()


def main() -> None:
    init_db()
    with SessionLocal() as db:
        ensure_agents(db)
        ensure_ceo(db)
        ensure_policy_templates(db)
        if "--demo" in sys.argv:
            load_demo(db)
            # Demo only: publish the two pages that describe platform behaviour (no legal terms).
            from .models import PolicyDocument

            for d in db.scalars(select(PolicyDocument).where(PolicyDocument.slug.in_(("downloads-and-access", "subscriptions")))):
                d.is_published = True
            db.commit()


if __name__ == "__main__":
    main()
