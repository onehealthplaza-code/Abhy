# Operations guide

## Configuration and secrets

All configuration is via environment variables (template: `.env.example`). Secrets — `NEXORA_SECRET_KEY`, `STRIPE_*`, `OPENAI_API_KEY`, database password — must come from your host's secret manager, never from the repository or the database. With `NEXORA_ENV=production` the API **refuses to start** if the secret key is weak or Stripe is not configured.

## Connecting Stripe

1. In the Stripe Dashboard (test mode first), copy the secret key into `STRIPE_SECRET_KEY`.
2. Developers → Webhooks → add endpoint `https://<your-domain>/api/payments/stripe/webhook` with events
   `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`,
   `checkout.session.expired`, `charge.refunded`. Copy the signing secret into `STRIPE_WEBHOOK_SECRET`.
3. Locally: `stripe listen --forward-to localhost:8000/api/payments/stripe/webhook` and use the printed `whsec_…`.
4. Place a test order with card `4242 4242 4242 4242`; the order turns `paid` only when the webhook arrives.
5. Before live mode: configure Stripe Tax for your jurisdictions, statement descriptor, and your refund policy text.

## Connecting the AI provider

Set `OPENAI_API_KEY` and `OPENAI_MODEL`. Set `AI_COST_IN_PER_M` / `AI_COST_OUT_PER_M` to your contract prices so cost tracking is accurate. Per-agent monthly budgets and daily limits are set in Command Center → AI Agents. To add another provider, implement `AIProvider.complete` in `backend/app/services/ai/provider.py`.

## Deployment

```
cp .env.example .env          # fill in secrets
docker compose up -d --build
docker compose exec api python -m app.seed   # creates tables, agents and the CEO account
```

Put a TLS-terminating proxy or load balancer in front of `web` (port 3000). Only `web` needs to be public; `api` can stay on the private network because the web tier proxies `/api/*`. The Stripe webhook reaches the API through the same `/api` path.

## Backups and recovery

- `scripts/backup.sh` writes a PostgreSQL custom-format dump, a tarball of private storage and SHA-256 checksums to `backups/<UTC timestamp>/`.
- `scripts/restore.sh backups/<timestamp>` verifies checksums then restores (destructive).
- Schedule backups at least daily, copy them off-host (encrypted), keep 30 daily + 12 monthly, and test a restore monthly. The round-trip was verified on 10 Dec 2026.
- With managed PostgreSQL, also enable point-in-time recovery.

## Data retention and privacy

Default retention targets (editable under Governance → Policies): audit log 7 years, download log 2 years, abandoned orders 90 days. Automated purge jobs are not yet implemented. Customer data export/deletion requests are currently handled manually by an administrator.

## Monitoring

`GET /api/health` checks the API and database. Application errors are logged with stack traces to stdout; connect them to your log platform and an error tracker before launch.
