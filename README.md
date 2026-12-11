# NEXORA AI — Global Digital Product Ecosystem

The operating system for a company that researches, produces, publishes, sells and delivers its own digital products worldwide.

- **Command Center** (`/admin`): executive dashboard and assistant, market intelligence, product factory, content studio, brands & catalog, calendar, orders & support, CRM, marketing, finance, AI agents, governance.
- **Marketplace** (`/`): catalog, product pages, cart, Stripe checkout, customer library with protected downloads, support and refunds.

Stack: Next.js 15 · React 19 · Tailwind 4 · FastAPI · SQLAlchemy 2 · PostgreSQL 16 · Stripe · model-agnostic AI provider.

## Run locally

Requirements: Python 3.12+, Node 22, PostgreSQL 16.

```bash
# database
createuser -P nexora            # password: nexora (dev only)
createdb -O nexora nexora && createdb -O nexora nexora_test

# backend
cd backend
pip install -r requirements-dev.txt
NEXORA_CEO_PASSWORD='choose-a-strong-one' python -m app.seed --demo   # --demo loads SAMPLE data
uvicorn app.main:app --port 8000

# frontend (new terminal)
cd frontend
npm install
npm run dev                      # http://localhost:3000
```

Sign in at `/account/login` with `ceo@nexora.example.com` (or `NEXORA_CEO_EMAIL`). Demo staff accounts (sample data only): `admin|editor|marketing|finance|support@nexora.example.com` with the `NEXORA_DEMO_PASSWORD` shown by the seed.

Without Stripe, AI, SMTP and S3 settings the platform runs, but checkout and AI generation are clearly disabled and emails are recorded in the outbox as "not configured". See `docs/OPERATIONS.md` to connect them.

## Put it online in a few clicks (free demo on Render)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/onehealthplaza-code/Abhy)

Click the button, sign in to Render with GitHub, fill in the owner e-mail and passwords it asks for, and press **Apply**. After the
first build (about 10 minutes) the site is at `https://nexora-….onrender.com` (store) and `…/admin` (Command Center). It uses
`render.yaml`: one free web service, a free PostgreSQL database and a free Redis. It is a **demo/staging site**: it loads clearly
labelled SAMPLE products, checkout stays disabled until you add Stripe keys, it sleeps after 15 idle minutes, the free database
expires after 30 days and uploaded files do not survive a restart. For real sales follow `docs/LAUNCH.md`.

## Deploy to production

```bash
cp .env.example .env            # fill in DOMAIN, secrets, Stripe, SMTP
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec api python -m app.seed
scripts/preflight.sh            # go-live checks
```

Follow `docs/LAUNCH.md` — it lists what only the business can provide (legal entity, live Stripe account, legal texts, real products).

## Tests

```bash
cd backend && python -m pytest -q        # 50 tests, needs the nexora_test database (the migration test also creates and drops nexora_migcheck)
cd frontend && npm run typecheck && npm run build
```

## Documentation

- `docs/ARCHITECTURE.md` — requirements, architecture, workflows, data model, roles, UI design, decisions
- `docs/STATUS.md` — what is built, test results, known issues, next milestone
- `docs/OPERATIONS.md` — secrets, Stripe, AI provider, deployment, backups
- `docs/LAUNCH.md` — go-live checklist

## Data honesty rules built into the code

- Analytics use only recorded transactions; demonstration data is flagged `SAMPLE` everywhere and can be excluded.
- Orders become paid only on a verified Stripe webhook with matching amount; files unlock only then.
- AI output is never simulated; agents draft, people approve.
