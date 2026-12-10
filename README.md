# PaySplit — Backend API

Automated salary allocation engine built with FastAPI, PostgreSQL, and Redis.

---

## Architecture Overview

```
app/
├── core/           # Shared: enums, exceptions, security, dependencies, pagination
├── providers/      # All third-party integrations behind abstract interfaces
│   ├── base_*.py   # Abstract ports (KYC, virtual account, payout)
│   ├── dojah_kyc.py              # Nigeria KYC — Dojah sandbox
│   ├── paystack_virtual_account.py  # Dedicated virtual accounts
│   ├── paystack_payout.py        # Outbound transfers
│   └── mock_*.py   # Test doubles — no real HTTP calls in tests
└── modules/        # One sub-package per capability area
    ├── auth/           # Registration, email verification, login, password reset
    ├── users/          # Profile, KYC submission, virtual account provisioning
    ├── wallets/        # Wallet CRUD, target tracking, move-to-salary
    ├── beneficiaries/  # Beneficiary CRUD, account lookup
    ├── split_rules/    # Rule management, priority, activation
    ├── split_engine/   # Pure engine + orchestration + execution history
    ├── ledger/         # Double-entry ledger (no router — internal only)
    ├── transactions/   # History, detail, receipts, PDF/CSV statements
    ├── webhooks/       # Paystack + Dojah inbound event handling
    ├── notifications/  # Transactional email via Resend
    ├── scheduler/      # APScheduler: daily salary check, monthly summary
    └── admin/          # Separate auth surface for administrators
```

**Key design decisions:**

- **Split engine is pure.** `split_engine/engine.py` has no I/O. It takes rules and a balance and returns a plan. Fully unit-testable in isolation.
- **Double-entry ledger.** Every money movement creates one DEBIT and one CREDIT entry. Balances are derived from these entries — never stored as mutable columns.
- **All amounts in kobo.** No floating-point money anywhere. Percentages stored as integer basis points (100 bp = 1%).
- **Provider abstraction.** KYC, virtual accounts, and payouts are defined as abstract base classes. Mock adapters are injected in tests. Real adapters (Dojah, Paystack) are only loaded in production/development.
- **Idempotency.** Every external transfer has a unique idempotency key. Paystack returns the same result on duplicate requests rather than creating a second transfer.
- **Duplicate execution prevention.** A UNIQUE constraint on `SplitExecution.salary_transaction_id` guarantees at the database level that the same salary payment cannot trigger two executions.

---

## Tech Stack

| Component | Choice | Reason |
|---|---|---|
| Framework | FastAPI | Async-native, automatic OpenAPI docs, clean dependency injection |
| Database | PostgreSQL | Required for double-entry ledger with BigInteger precision |
| ORM | SQLAlchemy 2.0 async | Async support, type-safe mapped columns |
| Migrations | Alembic | Standard, reversible schema migrations |
| Cache / rate-limiting | Redis | TTL-based tokens, idempotency keys, rate limiting |
| KYC (Nigeria) | Dojah | Free sandbox, supports NIN + BVN + liveness for Nigeria |
| Payments | Paystack | Free sandbox, dedicated virtual accounts + transfers for Nigeria |
| Email | Resend | Simple API, free tier sufficient for assessment |
| Scheduling | APScheduler | Lightweight, no separate worker process needed |
| PDF / CSV | ReportLab + csv | Built-in PDF generation, no external service |
| Observability | structlog + Sentry | Structured logs, error tracking |
| Testing | pytest-asyncio | Async test support, clean fixture model |

---

## Setup

### Prerequisites
- Python 3.11+
- Docker and Docker Compose (for PostgreSQL and Redis)

### Local development

```bash
# Clone and enter
cd paysplit

# Copy environment variables
cp .env.example .env
# Edit .env with your Dojah and Paystack sandbox keys

# Start PostgreSQL and Redis
docker compose up db redis -d

# Create virtual environment
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run database migrations
alembic upgrade head

# Start the API
uvicorn app.main:app --reload
```

API available at: http://localhost:8000
Interactive docs: http://localhost:8000/docs

### Full Docker

```bash
docker compose up --build
```

---

## Running Tests

```bash
# Install test dependencies (included in requirements.txt)
pip install -r requirements.txt

# Run all tests
pytest

# Run with coverage
pytest --cov=app --cov-report=term-missing

# Run only unit tests (no DB required)
pytest tests/unit/

# Run only integration tests
pytest tests/integration/
```

Tests use:
- SQLite in-memory database (no PostgreSQL needed for tests)
- FakeRedis (no Redis needed for tests)
- Mock providers (no real Dojah or Paystack calls)

---

## API Reference

Full OpenAPI documentation is available at `/docs` when running in development mode.

### Base URL
```
http://localhost:8000/api/v1
```

### Authentication
All protected endpoints require a Bearer token in the Authorization header:
```
Authorization: Bearer <access_token>
```

Admin endpoints use a separate token obtained from `POST /admin/auth/login`.

### Key endpoints

| Method | Path | Description |
|---|---|---|
| POST | /auth/register | Register a new account |
| POST | /auth/verify-email | Verify email address |
| POST | /auth/login | Login and receive tokens |
| POST | /auth/refresh | Refresh access token |
| POST | /users/me/kyc | Submit NIN or BVN for verification |
| GET | /users/me/salary-account | Get salary account details |
| POST | /wallets/ | Create a wallet |
| POST | /beneficiaries/ | Add a beneficiary |
| POST | /split-rules/ | Create a split rule |
| POST | /split-rules/{id}/activate | Activate a split rule |
| POST | /splits/run-now | Manually trigger a split |
| GET | /splits/ | View execution history |
| GET | /transactions/ | View transaction history |
| GET | /transactions/{id}/receipt | Download PDF receipt |
| GET | /transactions/statement | Download CSV or PDF statement |
| POST | /webhooks/paystack | Paystack inbound events |
| POST | /webhooks/dojah | Dojah KYC inbound events |
| POST | /admin/auth/login | Admin login |
| GET | /admin/users | List all users |
| POST | /admin/pay-in | Initiate test salary pay-in |

---

## Migrations

```bash
# Generate a migration after model changes
alembic revision --autogenerate -m "describe the change"

# Apply migrations
alembic upgrade head

# Roll back one migration
alembic downgrade -1
```

---

## Environment Variables

See `.env.example` for the full list. Required for production:

- `SECRET_KEY` — Random 32-byte hex string for JWT signing
- `ADMIN_SECRET_KEY` — Separate secret for admin JWT signing
- `DATABASE_URL` — PostgreSQL async connection string
- `REDIS_URL` — Redis connection string
- `DOJAH_APP_ID` / `DOJAH_API_KEY` — Dojah sandbox credentials
- `PAYSTACK_SECRET_KEY` — Paystack test secret key
- `PAYSTACK_WEBHOOK_SECRET` — For validating Paystack webhook signatures
- `RESEND_API_KEY` — Resend API key for transactional email
- `SENTRY_DSN` — Sentry error tracking DSN

---

## Deployment (Railway)

1. Create a Railway project
2. Add a PostgreSQL plugin and a Redis plugin
3. Set all environment variables from `.env.example`
4. Connect your GitHub repository
5. Railway auto-deploys on push to main

The `Dockerfile` is production-ready. The `CMD` in the Dockerfile runs uvicorn without `--reload`.

After first deploy, run migrations:
```bash
railway run alembic upgrade head
```
