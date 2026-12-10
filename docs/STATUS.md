# Implementation status — Stage 1–3 report

Date: 10 December 2026

## Completed features

**Stage 1 — Architecture**: requirements, architecture, workflows, data model, roles, UI design and ADRs in `docs/ARCHITECTURE.md`.

**Stage 2 — MVP (working software)**

- Authentication: registration, login (rate-limited), logout, httpOnly session cookie, Bearer tokens, 7 roles, permission matrix enforced on every admin endpoint.
- Executive Command Center: 8 KPI tiles with prior-period deltas, today / month-to-date sales, daily sales chart, sales by country, revenue by category, product profitability, cost breakdown, campaign ROI, top opportunities, AI cost, alerts; date, category, country and sample-data filters; Executive Assistant answering 7 question types by database query.
- Market Intelligence: opportunities with 8-factor explainable scores, per-factor rationale, dated sources, verified vs hypothesis, computed confidence, convert-to-product.
- Product Factory: kanban across 10 stages, 8 production workspaces, full product record, stage gates, QC checklist, CEO/admin-only publishing, rework, archive/reopen with version bump, file uploads (preview/deliverable, SHA-256), packages/licences/promotions, version history and restore, optimistic locking, AI drafting with human apply.
- Content Studio: asset library with ownership, licence, source (human/AI/licensed stock), version, product link, three-point review; unapproved linked assets block publishing.
- Brands & Catalog: brands with colours, typography, guidelines, audience, positioning; category tree; product relations (related/upsell/cross-sell/bundle item).
- Marketplace: server-rendered home, catalog (search, category, type, format, price, sort, pagination), product pages (JSON-LD, previews, contents, FAQ, licence, reviews, related), cart, Stripe Checkout, payment-confirmation page that polls for the webhook result, library with protected downloads, order history, support/refund requests, verified-buyer reviews with moderation, newsletter sign-up.
- Orders & support, CRM (segments, LTV, profiles), Finance (full P&L metrics, expenses, FX rates, forecast separation), Marketing campaigns with approval and ROI, Calendar (day/week/month, weekly/monthly recurrence), AI agent registry/configuration/execution log, Governance (staff accounts, audit log, permission matrix, policy settings, integration status, production-readiness check).

**Stage 3 — Lifecycle testing**: covered by automated tests (below) and a browser walkthrough of every page.

## Files created

```
backend/app/            config, db, models, security, audit, serializers, main, seed
backend/app/routers/    auth, store, commerce, factory, operations, business
backend/app/services/   workflow, scoring, storage, payments, metrics, assistant, ai/provider, ai/agents
backend/tests/          conftest, test_lifecycle, test_platform
frontend/app/(store)/   home, products, products/[slug], cart, checkout/success, account, account/login, account/register
frontend/app/admin/     dashboard, factory, factory/[id], intelligence, studio, catalog, calendar, orders, customers, marketing, finance, agents, governance
frontend/components/    ui, charts, Cover, ProductCard, store/{Header, BuyBox, AuthForm, Newsletter}
frontend/lib/           api, session, cart, format, types, cx
docs/                   ARCHITECTURE.md, STATUS.md, OPERATIONS.md, screenshots/
docker-compose.yml, backend/Dockerfile, frontend/Dockerfile, .env.example, .github/workflows/ci.yml, scripts/backup.sh, scripts/restore.sh
```

## Database changes

New schema with 27 tables (see ARCHITECTURE.md §3). Created by `python -m app.seed` (`Base.metadata.create_all`). No migrations framework yet — see Known issues.

## Test results

`cd backend && python -m pytest -q` → **22 passed** (PostgreSQL 16).

| Area | What is proven |
|---|---|
| Full lifecycle | idea → each gate rejects missing work → QC checklist → editor cannot publish → CEO publishes → appears in store → checkout → nothing downloadable while pending → forged webhook rejected → amount mismatch grants nothing → signed webhook marks paid → duplicate ignored → download works with no-store headers → repeat purchase refused → dashboard shows the sale → verified review → refund webhook revokes access |
| Payments | checkout returns 503 when Stripe is not configured; sample products cannot be bought |
| Governance | RBAC across roles; admin cannot create a CEO; deactivated users lose access immediately; login rate limit; audit entries written |
| Workflow | unapproved assets block publication; archive/reopen/republish bumps version; concurrent edits rejected (409) |
| AI agents | no provider → blocked and logged; draft waits for human apply; stale draft rejected after a human edit; budget/daily limit enforced; agent config restricted to CEO/admin; costs attributed per agent |
| Analytics | opportunity scoring maths; FX conversion with recorded rates, unconverted amounts reported instead of guessed; forecasts excluded from actuals; assistant answers from data and declines unsupported questions |
| Storage | path traversal rejected; disallowed file types rejected; size limit enforced |
| Calendar | weekly and month-end recurrence |

Also verified: `tsc --noEmit` clean, `next build` clean, browser walkthrough of all 18 pages with **0 console errors**, backup → restore round-trip with checksum verification.

## Known issues and limits (not operational yet)

1. **Live payments need your Stripe account**: set `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`. Until then the store correctly refuses checkout. Stripe Tax/VAT is not configured.
2. **AI generation needs a provider key** (`OPENAI_API_KEY`). The OpenAI adapter has not been exercised against the live API in this environment; tests use a fake provider. Image generation, translation and the customer-facing support chat are not built.
3. **Subscriptions** (recurring billing, MRR/ARR) are not implemented; subscription price options are rejected at checkout.
4. **Schema migrations**: no Alembic yet. Required before the first production deploy.
5. **Rate limiting is per process**; move to Redis before running multiple API instances.
6. **File storage is local disk**; production needs an S3/GCS backend plus CDN with signed URLs.
7. **Email** (order receipts, newsletter double opt-in, abandoned-cart recovery, password reset) is not integrated. The newsletter stores sign-ups but sends no confirmation yet.
8. **Marketing integrations** (social, ads, email platforms, affiliates/referrals) are not connected; campaigns track codes, spend and attributed revenue only.
9. **Visitor analytics** are not collected, so "conversion" is checkout conversion (paid ÷ checkouts started), labelled as such.
10. **Policy settings** under Governance are stored and auditable, but publish/refund/campaign approval rules are enforced by the role matrix in code, not read from those settings.
11. Market research is manual or agent-hypothesis; no automated trend/search/competitor data feeds.
12. Bundles can be linked as relations but are not sold as a single discounted package yet.
13. No two-factor authentication or password reset yet.

## Next milestone (Stage 4–5)

1. Alembic migrations; S3 storage; Redis rate limiter; structured logging + error monitoring (e.g. Sentry); 2FA for staff; password reset via email.
2. Email provider integration: receipts, double opt-in, abandoned-cart recovery.
3. Stripe Tax and subscriptions (Billing) → real MRR/ARR.
4. Live-test the OpenAI adapter; add image generation, translation, customer support assistant with pgvector RAG over approved product docs and policies.
5. Bundle checkout, coupon codes, affiliate/referral tracking.
6. Deploy to a staging environment with Stripe test mode end-to-end.
