# NEXORA AI — System Architecture

Version 0.1 (MVP) · December 2026

NEXORA AI is the operating system for a company that **creates original digital products and sells them worldwide**. It has two connected environments built on **one data model**:

| Environment | Users | Purpose |
|---|---|---|
| **Command Center** (`/admin`) | CEO, administrators, editors, marketing, finance, support | Research, produce, approve, publish, sell, support and analyse |
| **Global Marketplace** (`/`) | Visitors and customers | Discover, evaluate, buy securely, download, get support |

---

## 1. Requirements

### 1.1 Functional requirements (by module)

| # | Module | Must do | MVP status |
|---|---|---|---|
| 1 | Executive Command Center | KPIs, charts, date/category/country filters, prior-period comparison, alerts, AI Executive Assistant answering from real data | **Built** |
| 2 | Market Intelligence | Record opportunities; explainable 8-factor score; dated sources; verified vs hypothesis; confidence | **Built** (manual + agent entry; automated web research not yet) |
| 3 | Product Factory | 11-stage workflow with gates, 8 workspaces, all product fields, files, pricing, versions, save-and-resume | **Built** |
| 4 | Content & Creative Studio | Asset library with ownership, licence, versions, product links, mandatory review | **Built** (AI writing via agents; image generation not yet) |
| 5 | Brand & Catalog | Multiple brands, category tree, tags, packages/licences, promos, versions, related/upsell/cross-sell/bundle relations | **Built** (bundle *checkout* not yet) |
| 6 | Public Marketplace | Home, catalog search/filter, product pages, previews, cart, Stripe checkout, confirmation, library, protected downloads, history, refund requests | **Built** (subscriptions not yet) |
| 7 | Marketing | Campaigns with tracking codes, approval, ROI; AI launch copy | **Partial** (no external publishing integrations, affiliates, abandoned-cart emails) |
| 8 | CRM | Profiles, purchase history, segments, LTV, tickets, complaints, refunds, review moderation | **Built** (AI support assistant agent defined, no customer-facing chat yet) |
| 9 | Finance & BI | Gross/net sales, fees, refunds, discounts, expenses by type, gross/operating profit, cash flow, AOV, CAC, LTV, conversion, margin, ROMI, multi-currency with recorded FX, forecast separation | **Built** (MRR/ARR report zero until subscriptions exist) |
| 10 | Agent Orchestration | 12 agents, permissions, budgets, limits, logs, approval, cost by agent & product, conflict prevention | **Built** (5 production tasks wired; others registered) |
| 11 | Calendar | Day/week/month views, recurring workflows | **Built** |
| 12 | Governance | 7 roles, RBAC matrix, audit log, user management, policies, integration status, backups | **Built** |

### 1.2 Non-functional requirements

- **Integrity of numbers.** Analytics are computed only from stored transactions. Demonstration records carry `is_sample=true`, are badged in every UI, and can be excluded with one toggle. Forecasts live in the same table but are flagged `is_forecast` and never summed into actuals.
- **No simulated success.** Payment success requires a Stripe webhook whose HMAC signature verifies and whose amount/currency match the order. AI output requires a configured provider. Missing integrations return `503 … not configured`, are logged, and are shown as alerts.
- **Security.** bcrypt (cost 12) passwords; signed JWT in an `httpOnly`, `SameSite=Lax` cookie (Bearer also accepted for API clients); RBAC on every admin route; login rate limit; upload extension allow-list and size cap; path-traversal-safe storage; files never publicly addressable; 5-minute signed download tokens re-checked against entitlements; security headers; production start-up refuses weak secrets or missing payment keys.
- **Auditability.** Every state change by staff writes an `audit_logs` row in the same transaction.
- **Concurrency.** `products.lock_version` (SQLAlchemy optimistic locking) blocks lost updates between people and agents.
- **Extensibility.** New product types/categories are data, not code: categories, brands, price options and files are rows; a new workspace is one enum value.

---

## 2. Architecture

```
                ┌──────────────────────────── Browser ────────────────────────────┐
                │   Marketplace (SSR for SEO)            Command Center (SPA-like) │
                └───────────────┬─────────────────────────────────┬───────────────┘
                                │ HTTPS                           │
                     ┌──────────▼──────────┐  /api/* rewrite      │
                     │  Next.js 15 (Node)  │──────────────────────┘
                     │  React 19, Tailwind │
                     └──────────┬──────────┘
                                │ internal HTTP
                     ┌──────────▼──────────────────────────────────────────┐
                     │  FastAPI (Python 3.13)                               │
                     │  routers: auth · store · commerce · factory ·        │
                     │           operations · business                     │
                     │  services: workflow · scoring · metrics · assistant │
                     │            payments · storage · ai/provider · agents│
                     └───┬───────────────┬──────────────┬──────────────┬───┘
                         │               │              │              │
                 ┌───────▼──────┐ ┌──────▼─────┐ ┌──────▼──────┐ ┌─────▼──────┐
                 │ PostgreSQL 16│ │ Private    │ │ Stripe      │ │ AI provider│
                 │ (one schema) │ │ file store │ │ Checkout +  │ │ (OpenAI or │
                 └──────────────┘ │ (local/S3) │ │ webhooks    │ │  any impl) │
                                  └────────────┘ └─────────────┘ └────────────┘
```

### 2.1 Key flows

**Product lifecycle**

```
IDEA → RESEARCH → VALIDATION → OUTLINE → PRODUCTION → DESIGN → QUALITY CONTROL → APPROVAL → PUBLISHED
                                                                                    │          │
                              (rework: any earlier stage) ◄─────────────────────────┘          ▼
                                                                         SALES & PERFORMANCE (orders, analytics)
                                                                                    │
                                                                       ARCHIVED ──► PRODUCTION (new version)
```

| Into stage | Gate enforced by `services/workflow.py` |
|---|---|
| Validation | market research recorded |
| Outline | target market and customer persona |
| Production | outline |
| Design | content or a deliverable file |
| Quality control | store description and cover |
| Approval | 5-item QC checklist (factual accuracy, originality, copyright cleared, files verified, proofread) + deliverable + active price |
| Published | role `ceo`/`admin` + every linked asset approved for licensing + deliverable + price; snapshot saved as a version |

Published products are read-only; changing one means archive → reopen → re-approve, which bumps the version.

**Purchase and delivery**

1. Customer adds packages to cart → `POST /api/checkout` validates (published, not sample, not already owned, one currency) and creates a `pending` order with price snapshots.
2. Stripe Checkout Session is created; the customer pays on Stripe's hosted page.
3. Stripe calls `POST /api/payments/stripe/webhook`. The signature is verified, the event id de-duplicated, amount/currency matched, then in **one transaction** the order becomes `paid` and `entitlements` are granted.
4. The library lists entitled products. A download needs a 5-minute signed token whose entitlement is re-checked at download time; every download is logged.
5. A refund (approved by CEO/finance) is issued through Stripe; the `charge.refunded` webhook marks the order refunded and revokes entitlements.

**AI agent run**

`run_task` → check agent enabled, daily limit, monthly budget → call provider through `AIProvider` → validate structured output → log tokens and cost → `awaiting_approval` → a person applies it → applied only if `lock_version` is unchanged since the run started (else 409) → version snapshot saved before the change.

---

## 3. Data model

All tables live in one PostgreSQL schema (`backend/app/models.py`). Money is integer minor units + ISO currency.

| Domain | Tables |
|---|---|
| Identity & governance | `users` (role enum), `audit_logs`, `system_settings` |
| Catalog | `brands`, `categories` (self-referencing tree), `products`, `price_options`, `product_files`, `product_versions`, `product_relations`, `workflow_events` |
| Content | `assets` |
| Intelligence | `opportunities` (factors JSON, score, evidence_type, confidence, sources JSON) |
| Commerce | `orders`, `order_items` (price snapshot), `entitlements`, `download_events`, `payment_events` (idempotency), `reviews`, `newsletter_subscribers` |
| CRM | `support_tickets` (support / refund / complaint / feedback) |
| Finance | `expenses` (category, product, campaign, is_forecast), `exchange_rates` (rate, as_of, source) |
| Marketing & ops | `campaigns`, `calendar_events` (recurrence) |
| AI | `agent_definitions`, `agent_runs` (tokens, cost in micro-USD, status, error, model) |

Key relationships: `products` → `brands`, `categories`; `price_options/product_files/product_versions/workflow_events/assets` → `products`; `orders` → `users`; `order_items` → `orders`, `products`, `price_options`; `entitlements` → `users`, `products`, `orders` (unique per order+product); `agent_runs` → `agent_definitions`, `products`.

---

## 4. Roles and permissions

| Permission | CEO | Admin | Editor | Marketing | Finance | Support |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| Executive dashboard & assistant | ✓ | ✓ | | | ✓ | |
| Read products/pipeline | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Create/edit products, files, prices | ✓ | ✓ | ✓ | | | |
| **Approve & publish** | ✓ | ✓ | | | | |
| Assets: create / review | ✓/✓ | ✓/✓ | ✓/✓ | ✓/– | | |
| Market intelligence write | ✓ | ✓ | ✓ | ✓ | | |
| Orders read | ✓ | ✓ | | | ✓ | ✓ |
| Customers (CRM) read | ✓ | ✓ | | ✓ | | ✓ |
| Support tickets & reviews | ✓ | ✓ | | | | ✓ |
| **Approve refunds** | ✓ | | | | ✓ | |
| Finance read / write | ✓/✓ | ✓/– | | | ✓/✓ | |
| Campaigns write / **activate** | ✓/✓ | ✓/✓ | | ✓/– | | |
| Run agents / configure agents | ✓/✓ | ✓/✓ | ✓/– | ✓/– | ✓/– | |
| Users, audit log, settings | ✓ | ✓ | | | | |

Only the CEO can create or modify CEO accounts. Nobody can change their own role. Source of truth: `PERMISSIONS` in `backend/app/security.py`; the live matrix is shown under Governance → Permissions.

---

## 5. UI design

- **Identity**: deep navy (`#0b1f4d`) + royal blue (`#1d4ed8`) on white/`#f6f8fb`; Inter type; tabular numerals for all figures; 8-px spacing rhythm; 12-px radii on cards.
- **Marketplace**: dark hero with layered generated covers; shelves (featured, new, best sellers from real non-sample sales only, offers); category tiles; testimonials only from approved, verified-purchase reviews (hidden when none exist); trust strip; newsletter. Product pages are server-rendered with JSON-LD for search engines, a sticky licence chooser, preview downloads, contents, FAQ, licence and reviews.
- **Command Center**: fixed left navigation grouped Executive / Create / Sell / Run, filtered by the user's permissions; a top status bar that always shows whether payments and AI are configured; filters in one row above charts; KPI tiles with prior-period deltas; single-hue charts with hover tooltips and a table view.
- **Separate interfaces**: CEO Command Center, Product Factory (kanban + workspace with 8 tabs), Content Studio, Catalog, Marketplace, Customer account, Finance dashboard.

---

## 6. Architecture decisions (ADRs)

| ADR | Decision | Why |
|---|---|---|
| 001 | **FastAPI + SQLAlchemy 2 (Python)** for the backend | Typed, fast, first-class for AI/data work; the data-science and AI ecosystem is Python. |
| 002 | **Next.js 15 + React 19 + Tailwind 4** for both front-ends, one app | Server rendering for marketplace SEO; shared components; `/api` rewrite keeps cookies same-origin (no CORS credentials in the browser). |
| 003 | **PostgreSQL** as the single source of truth | Transactions for payment → entitlement; JSON columns for flexible fields; row locks for webhooks. |
| 004 | **Stripe Checkout (hosted)** | PCI scope stays with Stripe; supports 135+ currencies and local payment methods; signed webhooks. Swap-in point: `services/payments.py`. |
| 005 | **Model-agnostic `AIProvider` interface** | One class per provider; costs captured from token usage; tests inject a fake provider; no vendor lock-in. |
| 006 | **Agents produce drafts, humans apply** | Prevents unreviewed AI content reaching customers; optimistic locking prevents conflicting records; no agent has a financial write path. |
| 007 | **In-process rate limiter** for MVP (superseded in milestone 2: Redis-backed, in-process fallback for development) | Zero dependencies. Multi-instance deployments must use Redis. |
| 008 | **Private local storage behind a storage interface** | Same `put/path_for/delete` contract as S3/GCS; files are only served through authorised endpoints. |
| 009 | **Computed, not generated, executive answers** | The assistant maps questions to SQL-backed analyses, so it cannot invent figures. An LLM may later phrase answers, but only from the computed rows. |
| 010 | **Alembic migrations** (superseded `create_all` in milestone 2) | Every schema change is a reviewed migration; a test asserts migrations reproduce the models exactly. |
| 011 | **Payment provider is the source of truth for subscriptions** | Access, MRR and renewals come only from signed Stripe events; out-of-order events are retried (409), never guessed. |
| 012 | **Support assistant is retrieval-grounded and action-free** | Answers only from published pages and public listing text, must cite sources, and hands refunds/cancellations to humans. |
| 013 | **Email outbox records real delivery outcome** | `sent` / `failed` / `not_configured` — the system never claims an email was sent when it wasn't. |
| 014 | Vector search deferred | No retrieval workload exists yet; pgvector on the same PostgreSQL is the planned path when the support assistant and RAG over product docs ship. |
| 015 | **Discounts are applied by Stripe, not only by us** | A single-use Stripe coupon per checkout keeps the charged amount equal to the order total the webhook verifies; redemptions count only on confirmed payment. |
| 016 | **Account deletion anonymises, never deletes financial records** | Personal data is removed or replaced; paid orders stay (tax/accounting obligations) without identifying the person. |
| 017 | **Fail closed in production** | The API refuses to start with unsafe configuration; publishing pages with template placeholders is refused; `preflight` is the go-live gate. |
| 018 | **Single-server Docker Compose + Caddy** for launch | Smallest operable footprint with automatic TLS; the same images run on managed PostgreSQL/Redis/S3 when scale requires it. |

---

## 7. Implementation plan

| Stage | Scope | State |
|---|---|---|
| 1 | Architecture, requirements, workflows, data model, roles, UI design | **Done** (this document) |
| 2 | MVP: auth, CEO dashboard, product management, AI workspace, asset library, approval, storefront, product pages, accounts, checkout architecture, secure delivery | **Done** |
| 3 | End-to-end lifecycle tests | **Done** (21 automated tests incl. idea → paid → download → refund) |
| 4 | Marketing, CRM, finance, agents | **Core done**; integrations outstanding (see STATUS.md) |
| 5 | Production hardening & deployment | **Done in code** (migrations, S3, Redis limiter, monitoring, 2FA recovery, data rights, production compose with HTTPS, preflight, CI image publishing); go-live needs the business's accounts and legal texts — see LAUNCH.md |
