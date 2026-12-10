# Implementation status

Latest: **Milestone 6 — security fixes and bundles** (10 December 2026), on top of Stage 5 below. The known-issues list in
the Stage 5 section is updated to match.

## Milestone 6 — completed features

| Area | What now works (tested) |
|---|---|
| 2FA replay guard | Each authenticator code is accepted once. A code that was already used (or an older one) is refused even inside its validity window, so a code seen over a shoulder or in a log cannot be replayed. Recovery codes are unchanged. |
| Discount-code reservations | A limited code is reserved while a checkout using it is open: at checkout the code is locked and paid uses plus other customers' open checkouts must stay under the limit. Checkouts with a code expire after 60 minutes (the Stripe session gets the same expiry), which frees the place again. A customer retrying their own checkout is not locked out. |
| Bundle checkout | A product whose *Bundle item* relations list other products is sold as a bundle: paying for it adds the bundle and every included product to the library on the same order, so a refund removes them all. The bundle can't be bought while an included product is unpublished or a sample, nor together with a product it already includes, nor as a subscription. The product page shows "Included in this bundle". |

Files: NEW `backend/app/services/bundles.py`, `backend/migrations/versions/0004_totp_replay_guard.py`, `backend/tests/test_milestone6.py`;
CHG `security.py`, `models.py`, routers `auth`/`commerce`/`store`, services `coupons`/`payments`, `tests/conftest.py` (test clock for 2FA codes),
`tests/test_stage5.py`, product page and types in the frontend. Database: migration `0004` adds `users.mfa_last_step` (verified upgrade → downgrade → upgrade).

Tests: **50 passed** (45 + 5 new). `tsc` and `next build` clean; product page with a bundle checked in the browser, 0 console errors (`docs/screenshots/21-bundle.png`).


## Stage 5 — completed features

| Area | What now works (tested) |
|---|---|
| 2FA recovery codes | Enabling 2FA shows 10 single-use recovery codes (copy / download / confirm saved). The sign-in code field accepts them; using one says how many are left. Codes are stored only as hashes; regenerating needs a current app code; disabling or an admin reset clears them. |
| Discount codes | Marketing → Discount codes: percentage or fixed amount (with currency), minimum order, start/end dates, redemption limit, activate/deactivate (create/edit needs `marketing:approve`; audited). Cart: "Apply" checks the code (rate limited) and shows subtotal / discount / total. Checkout passes the discount to Stripe as a one-off coupon so the amount Stripe charges equals the order total the webhook verifies. Redemptions are counted only when payment is confirmed. Not allowed on subscriptions. Finance shows discounts. |
| Customer data rights | Account → Security: **download my data** (JSON: profile, orders, library, subscriptions, downloads, reviews, tickets, newsletter, emails) and **delete my account** (password + typing DELETE). Deletion anonymises personal data (email, name, ticket and review text, download IPs, email outbox, newsletter, audit e-mails) and signs the person out; paid orders are kept as anonymous financial records. Blocked for staff and while a subscription still renews. |
| Legal page safety | New *Terms of sale* draft template. The API refuses to publish any help/policy page still containing template placeholders. Published policy pages are listed in the store footer. |
| Production guard | With `NEXORA_ENV=production` the API also refuses to start with Stripe test keys (unless `ALLOW_STRIPE_TEST_MODE=true`), a non-HTTPS public URL, localhost/http CORS origins, no SMTP, or staff 2FA turned off. |
| Readiness & preflight | `GET /api/health/ready` checks database schema version, Redis and storage (503 if degraded). `python -m app.preflight` / `scripts/preflight.sh` is a read-only go-live check: configuration, schema at head, CEO 2FA, no published sample products, no placeholders in published pages, Redis, storage (S3 Block Public Access), SMTP login, Stripe account/webhook events/Tax, AI key. |
| Production deployment | `docker-compose.prod.yml`: Caddy with automatic HTTPS (only public service) → Next.js standalone → API → PostgreSQL/Redis (persistent volumes) + jobs worker; health checks in both images. Fixed a defect that would have broken the Docker web image (API address was baked in at build time as localhost). |
| Web security headers | Content-Security-Policy, HSTS (production), Permissions-Policy, frame-ancestors none, nosniff, referrer policy. |
| CI/CD | CI now also audits Python and npm dependencies and builds both production images; on `main` it publishes them to GitHub Container Registry (no extra secrets needed). |
| Dependency audit | `pip-audit`: no known vulnerabilities. `npm audit --omit=dev`: 0 after pinning Next's bundled PostCSS to a fixed version. |

## Stage 5 — files

```
NEW  backend/app/{preflight.py, services/coupons.py, services/privacy.py}
NEW  backend/migrations/versions/0003_stage_5_coupons_recovery_codes_account_deletion.py, backend/tests/test_stage5.py
NEW  docker-compose.prod.yml, deploy/Caddyfile, scripts/preflight.sh, docs/LAUNCH.md
CHG  backend: config, main, models, seed, serializers, routers auth/business/commerce, services/payments, Dockerfile, tests/conftest
CHG  frontend: SecurityPanel, AuthForm, cart, account, store layout (footer), admin marketing & orders, types, next.config, Dockerfile, package.json/lock
CHG  docker-compose.yml, .env.example, .github/workflows/ci.yml, docs
```

## Stage 5 — database changes

Migration `0003`: new table `coupons`; new columns `users.mfa_recovery_hashes` (JSON, default `[]`), `users.deleted_at`, `orders.coupon_code`.
Verified upgrade → downgrade → upgrade; the migrations-equal-models test passes.

## Stage 5 — test results

- `python -m pytest -q` → **45 passed** (38 earlier + 7 new: recovery codes, coupon permissions/validation, coupon checkout → Stripe parameters → redemption on payment → finance, data export and account deletion, readiness, production configuration checks, placeholder publishing block).
- `tsc --noEmit` clean; `next build` clean (standalone output). `pip-audit` and `npm audit --omit=dev`: no known vulnerabilities.
- Browser walkthrough on the production build: register → 2FA with recovery codes → sign in with a code → sign in with a recovery code (9 left) → delete account → old login refused; CEO creates a discount code; cart applies it (−$6.00 on $40.00 at 15%); finance, security and all admin pages — **0 console errors**. Screenshots 17–20 in `docs/screenshots/`.
- `preflight` on the development configuration correctly reports FAIL for the missing production settings and WARN for the 7 published SAMPLE products and the CEO without 2FA.

## Known issues and limits (current)

1. **Not yet run against live services** (no credentials in this environment): Stripe (checkout, coupons, Billing, Tax, portal), SMTP and S3 are built to their documented APIs and tested with signed fake webhooks, an outbox and moto. Run one end-to-end test of each with your accounts (see `docs/LAUNCH.md`).
2. **Your decisions are still needed**: country of registration and tax registrations; completed and lawyer-reviewed Terms, Refund and Privacy texts; real products (the 7 seeded products are SAMPLE data and must be archived — preflight fails while they are published).
3. ~~2FA code reuse~~ fixed in milestone 6.
4. A discount code's limit can now be exceeded only by a payment method that completes more than an hour after checkout (rare delayed methods), or by one customer paying two of their own open checkouts.
5. Refunds of subscription **renewals** must be done in the Stripe Dashboard; portal plan changes update status/period but not the stored price.
6. Support search is keyword (PostgreSQL full-text), not semantic. The AI answer path is tested with a fake provider only.
7. Single-server deployment: for high availability use managed PostgreSQL (point-in-time recovery), managed Redis and S3 + CDN; no load or penetration test has been run yet.
8. Carried over: marketing-channel publishing integrations, visitor analytics, affiliates, image generation/translation, automated market data feeds.

## Next milestone (after launch)

1. Live end-to-end test with your Stripe, SMTP, AI and S3 accounts; then go live following `docs/LAUNCH.md`.
2. Load test and external penetration test; uptime alerting.
3. Marketing-channel integrations (with approval), visitor analytics, affiliates.

---

# Earlier report — Milestone 2

## Milestone 2 — completed features

| Area | What now works (tested) |
|---|---|
| Database migrations | Alembic: `0001` baseline (27 tables) and `0002` (5 new tables, new columns). `alembic upgrade head` runs on API container start. A test builds an empty DB from migrations and asserts it matches the models exactly, then downgrades to base. |
| Two-factor authentication | Authenticator-app codes (TOTP): setup with QR code, enable, two-step login (password → short-lived `mfa` token → code), disable (customers only when staff 2FA is mandatory), admin "reset 2FA" for a lost device. Secrets stored encrypted. `REQUIRE_STAFF_MFA` (on by default in production) blocks every Command Center API until a staff member has 2FA; the UI sends them to *My security*. |
| Passwords & sessions | Forgot / reset (single-use hashed token, 30 min, identical response for unknown emails), change password. Reset, change, 2FA changes and deactivation revoke all existing sessions. |
| Rate limiting | Redis-backed fixed window shared across API instances (falls back to in-process); used for login, 2FA, password reset, newsletter, support assistant, downloads. |
| Observability | `X-Request-ID` on every response (accepts a well-formed upstream ID), access log with timing, JSON log format option, optional Sentry with no personal data, request ID in 500 responses. |
| Email | SMTP sender with an outbox table recording every message as `sent`, `failed` (with error) or `not_configured`. Order receipt (after payment is confirmed), password reset, newsletter confirmation, cart recovery with signed one-click unsubscribe. Governance → Email outbox (reset/confirm links never shown). |
| Newsletter | Double opt-in; only confirmed addresses count as subscribers; unsubscribe also turns off cart reminders and needs an explicit click (mail scanners can't trigger it). |
| Subscriptions (Stripe Billing) | Monthly/yearly packages in the Factory pricing tab; subscription checkout (must be bought on its own; no duplicate active subscription). Webhooks: subscription created/updated/deleted, `invoice.paid` renewals create renewal orders (both old and new Stripe invoice formats). Access continues while active/trialing/past-due and after "cancel at period end" until the period ends; removed when Stripe reports it ended, restored if it becomes active again. Out-of-order events get a 409 so Stripe redelivers them. Customer: Subscriptions tab, cancel/resume, Stripe billing portal. |
| Tax (Stripe Tax) | `STRIPE_AUTOMATIC_TAX=true` turns on automatic tax with tax-exclusive prices. Webhook check is now `amount_total − amount_tax = order total`. Tax is stored per order, shown to the customer, reported as "tax collected" and excluded from revenue; refunds record only the pre-tax share as refunded revenue. |
| MRR / ARR | Computed from subscriptions Stripe reports active (annual = 1/12 per month), plus counts, past-due and MRR set to cancel. Replaces the hard-coded zero. |
| Scheduled jobs | `python -m app.jobs [cart_recovery\|expire_stale_orders\|retention_purge\|all] [--loop N]`, a `worker` service in docker-compose (every 15 min), every run recorded; Governance → Scheduled jobs with "Run now". Cart recovery: opted-in customers only, at most one email per customer per 3 days. Stale orders: pending > 48 h → canceled; a later verified payment still wins. Retention purge follows the `data_retention` policy and never deletes paid orders. |
| Support assistant & help centre | `/help` with an assistant that searches only **published** help pages and the public parts of published product listings (never paid content). With an AI key it writes a short answer that must cite the passages it used (uncited answers are discarded); without one it shows the matching passages. It never takes actions: refund or cancellation questions get a hand-off to a support ticket. Orders & Support → Help centre pages editor. Five **unpublished draft** templates are seeded (refund policy, downloads, licences, subscriptions, privacy); legal ones contain `[DRAFT TEMPLATE]`/`[NUMBER]` placeholders and the editor warns until they're completed. |
| S3 storage | `STORAGE_BACKEND=s3`: uploads to a private bucket with server-side encryption, size cap enforced before upload; downloads and previews redirect to 60-second presigned URLs after the API's own entitlement check. |

## Milestone 2 — files

```
NEW  backend/alembic.ini, backend/migrations/{env.py, versions/0001_…, versions/0002_…}
NEW  backend/app/{jobs.py, observability.py}, backend/app/services/{email.py, support.py}
NEW  backend/requirements-dev.txt, backend/tests/test_milestone2.py
NEW  frontend/components/{SecurityPanel.tsx, store/SupportAssistant.tsx}
NEW  frontend/app/(store)/{account/forgot, account/reset, newsletter/confirm, newsletter/unsubscribe, help, help/[slug]}, frontend/app/admin/security
CHG  config, db (migrations), main, models, security, serializers, seed; routers auth/business/commerce/factory/operations/store;
     services payments/metrics/storage/ai/agents; account, admin layout, governance, orders, finance, factory pricing, AuthForm, BuyBox, Header
CHG  docker-compose (redis healthcheck, worker), backend/Dockerfile (migrations), CI, .env.example, requirements.txt
```

## Milestone 2 — database changes

Migration `0002`: new tables `subscriptions`, `password_reset_tokens`, `email_messages`, `policy_documents`, `job_runs`; new columns
`users.mfa_secret_enc / mfa_enabled / tokens_valid_after`, `orders.tax_cents / kind / subscription_id / recovery_email_sent_at`,
`entitlements.subscription_id`, `newsletter_subscribers.confirm_token_hash / confirmed_at / unsubscribed_at`. Existing data migrates in place
(verified upgrade → downgrade → upgrade on the dev database with 245 orders).

## Milestone 2 — test results

- `cd backend && pip install -r requirements-dev.txt && python -m pytest -q` → **38 passed** (22 earlier + 16 new: 2FA flow and session revocation, staff 2FA enforcement and admin reset, customer disable, password reset/expiry/change, newsletter double opt-in/unsubscribe, full subscription lifecycle with tax and out-of-order events, cancel/portal endpoints, refund with tax, jobs, late payment after expiry, support assistant grounding and paid-content protection, S3 via moto, request IDs, migrations = models).
- `tsc --noEmit` clean; `next build` clean (28 routes).
- Browser walkthrough: help centre, help page, forgot password, register → set up 2FA with a real QR/TOTP → sign out → sign in with code; CEO: My security, integrations, email outbox, jobs (run now), help-page editor, finance (MRR + tax), plus all 11 earlier admin pages — **0 console errors**. Found and fixed a bug: signing out from the account page sent people to the sign-in page.

## Known issues and limits (milestone 2, superseded)

1. **Not yet run against live services** (no credentials here): Stripe (checkout, Billing, Tax, portal), SMTP and S3 are built to their documented APIs and tested with signed fake webhooks, an SMTP outbox and moto, but each needs one end-to-end test with your accounts.
2. **Stripe Tax** also needs activation and your tax registrations in the Stripe Dashboard; which registrations depends on your country of registration and where you sell.
3. Renewal orders from newer Stripe API versions may lack a payment-intent ID, so a **refund of a renewal** must be done in the Stripe Dashboard (the `charge.refunded` webhook can't match it). Proration/plan changes from the billing portal update status and period but not the stored price.
4. **Draft policy pages** must be completed and, for refund/licence/privacy, legally reviewed before you publish them. The storefront no longer states a refund window until you publish one.
5. 2FA has no backup/recovery codes yet (recovery is an admin reset); a code can be reused within its 30–90 s validity window.
6. Support search is PostgreSQL full-text (keyword based), not semantic/vector search. The AI answer path is tested with a fake provider only.
7. Carried over: marketing-channel integrations, visitor analytics, bundle checkout, coupons/affiliates, image generation/translation, automated market data feeds, and policy settings that aren't yet read by the approval code.
8. Data export/deletion (GDPR-style) requests are still manual.

## Next milestone (as planned at milestone 2)

1. Connect your Stripe test account and run checkout, subscription, tax, refund and portal end to end; same for SMTP and the AI key.
2. Staging environment (managed PostgreSQL with point-in-time recovery, Redis, S3 + CDN, TLS), deployment pipeline from CI, secrets in a secret manager.
3. 2FA recovery codes; customer data export/deletion; coupon codes and bundle checkout.
4. Load and security testing (dependency audit, OWASP checks), uptime monitoring and alerting, then go-live checklist.

---

# Earlier report — Stage 1–3 (milestone 1)

Date: 10 December 2026

### Completed features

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

### Files created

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

### Database changes

New schema with 27 tables (see ARCHITECTURE.md §3). Created by `python -m app.seed` (`Base.metadata.create_all`). No migrations framework yet — see Known issues.

### Test results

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

### Known issues and limits (not operational yet)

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

### Next milestone (Stage 4–5)

1. Alembic migrations; S3 storage; Redis rate limiter; structured logging + error monitoring (e.g. Sentry); 2FA for staff; password reset via email.
2. Email provider integration: receipts, double opt-in, abandoned-cart recovery.
3. Stripe Tax and subscriptions (Billing) → real MRR/ARR.
4. Live-test the OpenAI adapter; add image generation, translation, customer support assistant with pgvector RAG over approved product docs and policies.
5. Bundle checkout, coupon codes, affiliate/referral tracking.
6. Deploy to a staging environment with Stripe test mode end-to-end.
