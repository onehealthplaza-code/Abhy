# Go-live checklist

Work through this list in order. Steps marked **(you)** need an account, a decision or a legal text that only the business can provide;
the software cannot complete them for you. `scripts/preflight.sh` checks most technical items automatically and must end with no `FAIL`.

> Just want a link to show people first? Use the **Deploy to Render** button in `README.md`: a free demo site with sample data,
> no payments. Everything below is for the real shop.

## 1. Accounts and decisions (you)

- [ ] **Legal entity and country of registration** — decides which tax registrations, consumer-law terms and privacy law apply.
- [ ] **Domain** (e.g. `shop.yourcompany.com`) and a **server** with Docker (2 vCPU / 4 GB RAM is enough to start) and ports 80/443 open.
- [ ] **Stripe account** activated for live payments (business details, bank account, statement descriptor).
- [ ] **Email sending** (SMTP from a provider such as Postmark, SES, Mailgun) with SPF and DKIM set on your domain.
- [ ] Optional: **OpenAI API key** (AI features stay disabled without it), **S3 bucket** (otherwise files live on the server volume), **Sentry DSN**.

## 2. Server set-up

```bash
git clone https://github.com/onehealthplaza-code/Abhy.git nexora && cd nexora
cp .env.example .env && chmod 600 .env
```

Fill in `.env`:

| Variable | Value |
|---|---|
| `DOMAIN` | your domain; its DNS **A/AAAA record must point at the server** before start (Caddy fetches the TLS certificate) |
| `NEXORA_SECRET_KEY` | `openssl rand -hex 32` |
| `POSTGRES_PASSWORD` | `openssl rand -hex 24` |
| `NEXORA_CEO_EMAIL`, `NEXORA_CEO_PASSWORD` | the owner's account (a strong, unique password) |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | live keys (see step 4) — `sk_test_` keys are refused unless `ALLOW_STRIPE_TEST_MODE=true` (staging only) |
| `SMTP_*`, `EMAIL_FROM` | your email provider |
| `OPENAI_API_KEY`, `STORAGE_BACKEND=s3`, `S3_*`, `SENTRY_DSN` | optional |

`PUBLIC_BASE_URL`, `CORS_ORIGINS`, `DATABASE_URL`, `REDIS_URL`, `NEXORA_ENV=production` and `LOG_FORMAT=json` are set by `docker-compose.prod.yml`.

```bash
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec api python -m app.seed      # first deploy only — never with --demo
scripts/preflight.sh                                                          # read-only checks
curl https://$DOMAIN/api/health/ready                                         # database, Redis, storage
```

The API refuses to start in production if the secret key is weak, Stripe is missing or in test mode, the public URL is not HTTPS,
CORS allows localhost/http, SMTP is missing or staff 2FA is turned off.

## 3. Owner account

- [ ] Sign in at `https://<domain>/account/login` as the CEO.
- [ ] *My security* → set up 2FA (required before any Command Center page works) and **store the 10 recovery codes offline**.
- [ ] Governance → Staff accounts: create staff with the least role they need; each must set up 2FA at first sign-in.

## 4. Stripe (live mode)

- [ ] Developers → Webhooks → endpoint `https://<domain>/api/payments/stripe/webhook` with the 9 events listed in `docs/OPERATIONS.md`; put its signing secret in `STRIPE_WEBHOOK_SECRET` and restart `api`.
- [ ] Settings → Billing → Customer portal: enable cancellation, payment-method update and invoice history.
- [ ] Tax (you): activate Stripe Tax, add your registrations, then set `STRIPE_AUTOMATIC_TAX=true`.
- [ ] Preflight shows `stripe account: charges enabled`, `stripe webhook: all events` and the tax status you expect.

## 5. Content and legal (you)

- [ ] Orders & Support → Help centre pages: complete **Terms of sale, Refund policy, Privacy policy, Licences, Downloads, Subscriptions**.
      Replace every `[DRAFT TEMPLATE]`, `[NUMBER]`, `[LEGAL ENTITY]`, `[REGISTERED ADDRESS]`, `[SUPPORT EMAIL]`, `[STATEMENT]` — the API refuses to
      publish a page that still has them. Have refund, terms and privacy texts reviewed by a lawyer for your jurisdiction. Then publish them (they appear in the store footer).
- [ ] Catalog: no `SAMPLE` product may be published (preflight fails otherwise). Archive any demo products and publish only real, approved products with their files uploaded.
- [ ] Check each product page, price and currency; buy one product yourself with a real card, download it, and refund it from Orders.

## 6. Operations

- [ ] Backups: schedule `scripts/backup.sh` daily (cron), copy the output off the server encrypted; run one `scripts/restore.sh` test on a spare machine.
- [ ] Monitoring: an uptime check on `https://<domain>/api/health/ready` (alerts on non-200), Sentry for errors; watch Governance → Scheduled jobs and Email outbox weekly.
- [ ] Updates: CI publishes tested images to GHCR on every push to `main`; redeploy with `git pull && docker compose -f docker-compose.prod.yml up -d --build`. Migrations run automatically on start.
- [ ] Data requests: customers can download their data and delete their account themselves (Account → Security). Staff accounts are deactivated by an admin.

## 7. Launch

- [ ] Preflight: no `FAIL`, every `WARN` understood.
- [ ] Final test purchase in live mode, then refund it.
- [ ] Announce.
