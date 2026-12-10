# Operations guide

## Configuration and secrets

All configuration is via environment variables (template: `.env.example`). Secrets — `NEXORA_SECRET_KEY`, `STRIPE_*`, `OPENAI_API_KEY`, database password — must come from your host's secret manager, never from the repository or the database. With `NEXORA_ENV=production` the API **refuses to start** if the secret key is weak or Stripe is not configured.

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
- **Staff 2FA** is mandatory in production; a staff member who loses their phone is reset by the CEO/admin in Governance → Staff accounts.
- **Redis** (`REDIS_URL`) is required in production so rate limits are shared across API instances.

## Connecting the AI provider

Set `OPENAI_API_KEY` and `OPENAI_MODEL`. Set `AI_COST_IN_PER_M` / `AI_COST_OUT_PER_M` to your contract prices so cost tracking is accurate. Per-agent monthly budgets and daily limits are set in Command Center → AI Agents. To add another provider, implement `AIProvider.complete` in `backend/app/services/ai/provider.py`.

## Deployment

```
cp .env.example .env          # fill in secrets
docker compose up -d --build
docker compose exec api python -m app.seed   # runs migrations, creates agents, the CEO account and draft help pages
```

The API container applies database migrations (`alembic upgrade head`) on start. The `worker` service runs scheduled jobs every 15 minutes. To create a new migration after changing models: `cd backend && alembic revision --autogenerate -m "describe change"`, review it, and commit it.

Put a TLS-terminating proxy or load balancer in front of `web` (port 3000). Only `web` needs to be public; `api` can stay on the private network because the web tier proxies `/api/*`. The Stripe webhook reaches the API through the same `/api` path.

## Backups and recovery

- `scripts/backup.sh` writes a PostgreSQL custom-format dump, a tarball of private storage and SHA-256 checksums to `backups/<UTC timestamp>/`.
- `scripts/restore.sh backups/<timestamp>` verifies checksums then restores (destructive).
- Schedule backups at least daily, copy them off-host (encrypted), keep 30 daily + 12 monthly, and test a restore monthly. The round-trip was verified on 10 Dec 2026.
- With managed PostgreSQL, also enable point-in-time recovery.

## Data retention and privacy

Default retention targets (editable under Governance → Policies): audit log 7 years, download log 2 years, never-paid orders 90 days. The `retention_purge` job applies them (paid orders are financial records and are never purged). Customer data export/deletion requests are currently handled manually by an administrator.

## Monitoring

`GET /api/health` checks the API and database. Set `LOG_FORMAT=json` for structured logs (each line has a `request_id`, also returned as the `X-Request-ID` header and in 500 responses) and `SENTRY_DSN` for error tracking. Job runs and their results are in Governance → Scheduled jobs; failed emails in Governance → Email outbox.
