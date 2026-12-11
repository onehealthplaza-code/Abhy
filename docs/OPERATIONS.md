# Operations guide

## Configuration and secrets

All configuration is via environment variables (template: `.env.example`). Secrets — `NEXORA_SECRET_KEY`, `STRIPE_*`, `OPENAI_API_KEY`, database password — must come from your host's secret manager, never from the repository or the database. With `NEXORA_ENV=production` the API **refuses to start** if the secret key is weak, Stripe is missing or uses test keys (unless `ALLOW_STRIPE_TEST_MODE=true` on staging), `PUBLIC_BASE_URL` is not HTTPS, `CORS_ORIGINS` contains localhost/http, `SMTP_HOST` is missing, or staff 2FA is turned off.

## Connecting Stripe

1. In the Stripe Dashboard (test mode first), copy the secret key into `STRIPE_SECRET_KEY`.
2. Developers → Webhooks → add endpoint `https://<your-domain>/api/payments/stripe/webhook` with events
   `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`,
   `checkout.session.expired`, `charge.refunded`, `customer.subscription.created`, `customer.subscription.updated`,
   `customer.subscription.deleted`, `invoice.paid`. Copy the signing secret into `STRIPE_WEBHOOK_SECRET`.
3. Locally: `stripe listen --forward-to localhost:8000/api/payments/stripe/webhook` and use the printed `whsec_…`.
4. Place a test order with card `4242 4242 4242 4242`; the order turns `paid` only when the webhook arrives.
5. Subscriptions: in Settings → Billing → Customer portal, enable the portal (cancellation, payment methods, invoices).
6. Tax: activate Stripe Tax, add your registrations, then set `STRIPE_AUTOMATIC_TAX=true`. Prices are treated as tax-exclusive.
7. Before live mode: statement descriptor, and publish your completed refund policy (Orders & Support → Help centre pages).

## Email, storage, security

- **Email**: set `SMTP_HOST/PORT/USER/PASSWORD` and `EMAIL_FROM` (use a domain with SPF/DKIM set up). Until then every email is recorded in Governance → Email outbox as *not configured*.
- **S3**: create a private bucket (Block Public Access on), give the API role `s3:PutObject/GetObject/DeleteObject` on it, set `STORAGE_BACKEND=s3`, `S3_BUCKET`, `S3_REGION`. Copy existing files from `STORAGE_DIR` with `aws s3 sync` (keys are identical).
- **Staff 2FA** is mandatory in production. Everyone who enables 2FA gets 10 single-use recovery codes (stored hashed); they can sign in with one if they lose their phone and generate a new set from *My security*. If the codes are lost too, the CEO/admin resets 2FA in Governance → Staff accounts.
- **Redis** (`REDIS_URL`) is required in production so rate limits are shared across API instances.

## Discount codes

Marketing → Discount codes (create/edit needs `marketing:approve`). A code is a percentage or a fixed amount in one currency, with optional minimum order, dates and redemption limit. At checkout the discount is sent to Stripe as a single-use coupon, so the charged amount always matches the order the webhook verifies. Redemptions are counted when payment is confirmed, and a limited code is reserved for 60 minutes while a checkout using it is open; codes cannot be used on subscriptions.

## Bundles

In the Factory, open the bundle product → Relations and add each included product as *Bundle item*; give the bundle its own price. Customers then get every included product in their library when the bundle's payment is confirmed. Keep all included products published: the bundle cannot be bought while one is unpublished or a sample.

## Connecting the AI provider

Set `OPENAI_API_KEY` and `OPENAI_MODEL`. Set `AI_COST_IN_PER_M` / `AI_COST_OUT_PER_M` to your contract prices so cost tracking is accurate. Per-agent monthly budgets and daily limits are set in Command Center → AI Agents. To add another provider, implement `AIProvider.complete` in `backend/app/services/ai/provider.py`.

## Deployment

Production (single server, automatic HTTPS) — full checklist in `docs/LAUNCH.md`:

```
cp .env.example .env          # fill in secrets, DOMAIN and POSTGRES_PASSWORD
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec api python -m app.seed   # first deploy: migrations, agents, CEO account, draft help pages
scripts/preflight.sh          # read-only go-live checks; exits 1 on any FAIL
```

`docker-compose.prod.yml` runs Caddy (ports 80/443, Let's Encrypt certificate for `DOMAIN`, the only public service) → `web`
(Next.js standalone) → `api` → `db` (PostgreSQL) / `redis`, plus the `worker`. Data lives in the `pgdata`, `redisdata`, `storage` and
Caddy volumes. Next.js fixes the `/api` proxy address at **build** time, so the web image is built with
`--build-arg API_INTERNAL_URL=http://api:8000` (both compose files do this). CI builds both images on every push and publishes them to
`ghcr.io/<owner>/<repo>-api|-web` on `main`.

Development: `docker compose up -d --build` uses `docker-compose.yml` without TLS.

Hosted demo/staging on Render: `render.yaml` (Blueprint) builds `deploy/render/Dockerfile`, a single container that runs the site on
`$PORT`, the API on 127.0.0.1:8000 and the jobs loop (`deploy/render/start.sh`, which migrates and seeds first and exits if any
process stops so Render restarts it). `NEXORA_ENV=staging`, so the production guard is not applied; session cookies are still
`Secure` because the public address is HTTPS (`RENDER_EXTERNAL_URL`). To make it a live shop on Render, use paid plans, a persistent
disk or S3 for files, set `NEXORA_ENV=production` and every value the production guard asks for.

The API container applies database migrations (`alembic upgrade head`) on start. The `worker` service runs scheduled jobs every 15 minutes. To create a new migration after changing models: `cd backend && alembic revision --autogenerate -m "describe change"`, review it, and commit it.

Behind your own load balancer instead of Caddy: only `web` (port 3000) needs to be public; `api` stays private because the web tier proxies `/api/*`, including the Stripe webhook.

## Backups and recovery

- `scripts/backup.sh` writes a PostgreSQL custom-format dump, a tarball of private storage and SHA-256 checksums to `backups/<UTC timestamp>/`.
- `scripts/restore.sh backups/<timestamp>` verifies checksums then restores (destructive).
- Schedule backups at least daily, copy them off-host (encrypted), keep 30 daily + 12 monthly, and test a restore monthly. The round-trip was verified on 10 Dec 2026.
- With managed PostgreSQL, also enable point-in-time recovery.

## Data retention and privacy

Default retention targets (editable under Governance → Policies): audit log 7 years, download log 2 years, never-paid orders 90 days. The `retention_purge` job applies them (paid orders are financial records and are never purged). Customers download their data (JSON) and delete their account themselves under Account → Security. Deletion anonymises personal data and keeps paid orders as anonymous financial records; it is refused for staff accounts and while a subscription still renews (the customer cancels first). Both actions are audited.

## Monitoring

`GET /api/health` is a liveness check (used by the Docker health checks). `GET /api/health/ready` checks the database schema version, Redis and storage and returns 503 when any is degraded — point your uptime monitor at it. Set `LOG_FORMAT=json` for structured logs (each line has a `request_id`, also returned as the `X-Request-ID` header and in 500 responses) and `SENTRY_DSN` for error tracking. Job runs and their results are in Governance → Scheduled jobs; failed emails in Governance → Email outbox.
