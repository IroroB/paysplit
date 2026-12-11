# PaySplit — Backend API

**Assessment submission — Backend Engineer track**
Talent Nation · PaySplit

---

## Live deployment

| Resource | URL |
|---|---|
| **API base** | https://extraordinary-dedication-production-01079116.up.railway.app/api/v1 |
| **Interactive docs** | https://extraordinary-dedication-production-01079116.up.railway.app/docs |
| **Health check** | https://extraordinary-dedication-production-01079116.up.railway.app/health |
| **GitHub repository** | https://github.com/IroroB/paysplit |

---

## What this is

PaySplit is an automated salary allocation API. When a confirmed salary payment arrives, it evaluates the user's active split rules in priority order and distributes funds to internal wallets and external beneficiaries. Every financial movement is recorded in a double-entry ledger. The system handles insufficient funds, duplicate execution prevention, idempotent transfers, and async provider reconciliation.

---

## Tool-choice writeup

Every tool was chosen for a specific reason. This section explains each choice.

### Language and framework

**Python 3.11 + FastAPI**

FastAPI was chosen over Flask and Django REST Framework for three reasons: it is async-native (required for a financial system that makes concurrent provider calls), it generates OpenAPI documentation automatically (reducing submission overhead), and its dependency injection system maps cleanly onto the layered architecture the project requires. Python was chosen over Node.js because the team on this assessment track is Python-oriented and the ecosystem for async SQLAlchemy is mature.

### Database

**PostgreSQL (via SQLAlchemy 2.0 async + asyncpg)**

The double-entry ledger requires `BIGINT` for kobo amounts (integer minor units), reliable `UNIQUE` constraints for idempotency, and transactional integrity across multiple inserts per financial event. PostgreSQL provides all three. SQLite was used for the test suite (no installation required, identical schema behaviour for the ORM layer). SQLAlchemy 2.0's async mapped column API was used throughout — no legacy ORM patterns.

**Alembic** for schema migrations — reversible, version-controlled, auto-generated from the ORM models.

### Cache and rate limiting

**Redis (via redis-py async)**

Redis serves three purposes: short-lived TTL storage for email verification and password reset tokens (replacing a separate token table), rate limiting on auth endpoints (prevents brute force and email enumeration), and idempotency key storage for transfer deduplication. FakeRedis is injected in the test suite so no Redis installation is needed to run tests.

### KYC provider

**Dojah (Nigeria — NIN/BVN + liveness)**

Dojah was selected as the Nigeria KYC adapter because it supports both NIN and BVN verification plus a liveness/selfie check, has a free sandbox, and is widely used in the Nigerian fintech ecosystem. The adapter is fully implemented in `app/providers/dojah_kyc.py` against the Dojah API specification, including HMAC-SHA512 webhook signature validation. Sandbox access was unavailable at submission time due to a provider-side issue. The provider abstraction pattern (abstract base class + factory + mock) means the real adapter slots in without any changes to business logic.

### Payments provider

**Paystack (Dedicated Virtual Accounts + Transfers)**

Paystack was chosen for three capabilities: Dedicated Virtual Accounts (DVA) for provisioning per-user salary collection accounts, Transfers for outbound beneficiary payments, and webhook events for async salary confirmation. Paystack has a free sandbox, is the dominant payment infrastructure provider in Nigeria, and its DVA product maps directly to PaySplit's salary account model. Test secret keys are configured in production. HMAC-SHA512 webhook validation is implemented.

### Email

**Resend**

Resend was chosen for its simple REST API (a single POST to send), generous free tier, and reliable deliverability. All transactional email is fire-and-forget — email failures never block the financial flow. The service degrades gracefully when no API key is configured (logs a warning and continues).

### Scheduling

**APScheduler**

APScheduler runs two supporting jobs: a daily salary-awaited check (users whose expected salary day has passed but no salary arrived) and a monthly split summary email. The salary split itself is event-driven (triggered by the Paystack webhook), not scheduled — this is architecturally correct because salary timing is determined by the employer, not a fixed clock.

### PDF and CSV generation

**ReportLab + Python csv module**

ReportLab generates downloadable transaction receipts and PDF account statements. The standard library `csv` module generates CSV statements. No external service or template engine is needed.

### Observability

**structlog + Sentry**

structlog provides structured JSON logging throughout the application — every log entry includes context fields (user_id, amount_kobo, reference) rather than raw strings, making production debugging tractable. Sentry (free tier) captures unhandled exceptions with full stack traces. A `/health` endpoint is exposed for uptime monitoring.

### Testing

**pytest + pytest-asyncio + FakeRedis + SQLite in-memory**

The test suite runs with zero external infrastructure — no PostgreSQL, no Redis, no provider keys needed. SQLite in-memory replaces Postgres for the integration tests. FakeRedis replaces Redis. Mock providers replace Dojah and Paystack. This means `pytest` works on any machine immediately after `pip install -r requirements.txt`.

### Hosting

**Railway**

Railway was chosen because it provides managed PostgreSQL and Redis as plugins on the free tier, auto-deploys on git push, and requires no infrastructure configuration. The same `DATABASE_URL` environment variable works both locally (SQLite for development) and on Railway (PostgreSQL in production) with no code changes.

---

## Architecture

```
app/
├── core/                   # Shared: enums, exceptions, security, deps, pagination
├── providers/              # All third-party integrations — behind abstract interfaces
│   ├── base_kyc.py         # Abstract KYC port
│   ├── base_virtual_account.py
│   ├── base_payout.py
│   ├── dojah_kyc.py        # Nigeria KYC adapter (NIN/BVN/liveness)
│   ├── paystack_virtual_account.py
│   ├── paystack_payout.py
│   ├── mock_*.py           # Test doubles
│   └── provider_factory.py # Selects real or mock based on config
└── modules/
    ├── auth/               # Register, verify email, login, refresh, password reset
    ├── users/              # Profile, KYC, virtual account, expected salary date, dashboard
    ├── wallets/            # Wallet CRUD, target tracking, move-to-salary
    ├── beneficiaries/      # Beneficiary CRUD, account lookup
    ├── split_rules/        # Rule management, priority, activation, pause
    ├── split_engine/       # Pure engine + orchestration + execution history
    ├── ledger/             # Double-entry ledger (internal service, no router)
    ├── transactions/       # History, detail, PDF receipts, CSV/PDF statements
    ├── webhooks/           # Paystack + Dojah inbound events
    ├── notifications/      # Transactional email (Resend)
    ├── scheduler/          # APScheduler: daily check + monthly summary
    └── admin/              # Separate JWT scope, admin CRUD, pay-in testing
```

### Key design decisions

**Pure split engine.** `split_engine/engine.py` is a pure function with no I/O. It takes a salary amount, available balance, and a list of rules, and returns a complete execution plan. No database, no HTTP calls, no side effects. This makes it exhaustively unit-testable and means the core money logic is entirely isolated from infrastructure concerns.

**Double-entry ledger.** Every financial movement creates exactly one Transaction record and two LedgerEntry rows (one DEBIT, one CREDIT). Wallet balances and salary account balances are always derived by summing ledger entries — never stored as mutable columns. Reversals create new offsetting entries rather than modifying historical records.

**Integer minor units everywhere.** All amounts are stored as `BIGINT` kobo. No floating-point arithmetic anywhere in the codebase. Percentages are stored as integer basis points (e.g. 10.5% = 1050). Floor division is used for percentage calculations to guarantee allocations never exceed available funds.

**Provider abstraction.** KYC, virtual accounts, and payouts are defined as abstract base classes in `providers/`. The split engine and all business modules import only these interfaces — never a concrete adapter. The factory (`provider_factory.py`) selects the right adapter based on configuration. Swapping Dojah for Prembly or Paystack for Flutterwave requires only a new adapter class and a one-line factory change.

**Idempotency.** Every external transfer has a unique idempotency key passed as Paystack's `reference` field. A `UNIQUE` constraint on `Transaction.idempotency_key` prevents duplicate records from duplicate webhook deliveries. A `UNIQUE` constraint on `SplitExecution.salary_transaction_id` guarantees at the database level that the same salary payment cannot trigger two executions.

**Eligibility gating on the backend.** Every restricted financial endpoint uses a FastAPI dependency (`get_current_eligible_user`) that checks KYC status and virtual account status before the route handler runs. The frontend cannot bypass these checks by sending a direct API request.

**Admin isolation.** Admin routes use a separate JWT secret (`ADMIN_SECRET_KEY`) and a separate `get_current_admin` dependency. No shared auth path with customer routes. Admin actions are recorded in an append-only `AuditLog` table.

---

## Security

- Passwords hashed with bcrypt
- JWT tokens signed with separate secrets for users and admins
- Email verification tokens and password reset tokens are single-use (burned in Redis after use)
- Rate limiting on auth endpoints via Redis TTL keys
- Account numbers masked in API responses (last 4 digits only)
- Secrets and provider credentials in environment variables only — never in code or logs
- All sensitive actions recorded in the audit log
- Input validated at the API boundary via Pydantic v2

---

## Money correctness

The five properties the scope document grades on:

| Property | Implementation |
|---|---|
| Integer minor units | All amounts in kobo (`BIGINT`). No floats. |
| No floating-point money | Percentages as basis points, floor division |
| Double-entry ledger | Every movement = 1 Transaction + 2 LedgerEntry rows |
| Balances from ledger | `get_account_balance_kobo` sums credits minus debits |
| No duplicate execution | `UNIQUE(salary_transaction_id)` on SplitExecution |

---

## Setup (local)

```bash
# Clone
git clone https://github.com/IroroB/paysplit.git
cd paysplit

# Virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate        # Mac/Linux

# Dependencies
pip install -r requirements.txt

# Environment
cp .env.example .env
# Edit .env — set DATABASE_URL to sqlite+aiosqlite:///./paysplit.db for local dev

# Migrations
alembic upgrade head

# Start
uvicorn app.main:app --reload
```

API: http://localhost:8000
Docs: http://localhost:8000/docs

---

## Running tests

```bash
pytest                                    # all 69 tests
pytest tests/unit/                        # unit tests only (pure engine, ledger, security)
pytest tests/integration/                 # integration tests
pytest --cov=app --cov-report=term-missing  # with coverage
```

No PostgreSQL, Redis, Dojah, or Paystack keys needed — tests use SQLite, FakeRedis, and mock providers.

**Test results: 69 passed, 0 failed**

---

## API endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | /health | None | Health check |
| POST | /auth/register | None | Register new account |
| POST | /auth/verify-email | None | Verify email address |
| POST | /auth/resend-verification | None | Resend verification email |
| POST | /auth/login | None | Login, receive tokens |
| POST | /auth/refresh | None | Refresh access token |
| POST | /auth/forgot-password | None | Request password reset |
| POST | /auth/reset-password | None | Reset password |
| GET | /auth/me | User | Current user profile |
| GET | /users/dashboard | Verified | Full dashboard summary |
| GET | /users/me | Verified | User profile |
| PATCH | /users/me | Verified | Update profile |
| POST | /users/me/profile-setup | User | Set country and phone |
| GET | /users/me/kyc-status | Verified | KYC status |
| POST | /users/me/kyc | Verified | Submit NIN or BVN |
| POST | /users/me/kyc/liveness | Verified | Initiate liveness check |
| GET | /users/me/salary-account | Verified | Salary account details |
| POST | /users/me/salary-account/provision | KYC | Provision salary account |
| GET | /users/me/expected-salary-date | Verified | Expected salary date |
| PUT | /users/me/expected-salary-date | Verified | Set expected salary day |
| GET | /wallets/ | Verified | List wallets |
| POST | /wallets/ | Verified | Create wallet |
| GET | /wallets/{id} | Verified | Wallet detail |
| PATCH | /wallets/{id} | Verified | Update wallet |
| DELETE | /wallets/{id} | Verified | Delete wallet |
| POST | /wallets/{id}/move-to-salary | Eligible | Move wallet funds to salary |
| GET | /beneficiaries/banks | Verified | List supported banks |
| POST | /beneficiaries/lookup | Verified | Account name lookup |
| GET | /beneficiaries/ | Verified | List beneficiaries |
| POST | /beneficiaries/ | Verified | Add beneficiary |
| GET | /beneficiaries/{id} | Verified | Beneficiary detail |
| PATCH | /beneficiaries/{id} | Verified | Update beneficiary |
| DELETE | /beneficiaries/{id} | Verified | Remove beneficiary |
| GET | /split-rules/ | Verified | List split rules |
| POST | /split-rules/ | Verified | Create split rule |
| GET | /split-rules/{id} | Verified | Rule detail |
| PATCH | /split-rules/{id} | Verified | Update rule |
| POST | /split-rules/{id}/activate | Eligible | Activate rule |
| POST | /split-rules/{id}/pause | Verified | Pause rule |
| POST | /split-rules/{id}/resume | Eligible | Resume rule |
| DELETE | /split-rules/{id} | Verified | Delete rule |
| GET | /splits/ | Verified | Split execution history |
| GET | /splits/{id} | Verified | Execution detail |
| POST | /splits/run-now | Eligible | Manual split trigger |
| GET | /transactions/ | Verified | Transaction history |
| GET | /transactions/statement | Verified | Download CSV or PDF statement |
| GET | /transactions/{id} | Verified | Transaction detail |
| GET | /transactions/{id}/receipt | Verified | Download PDF receipt |
| POST | /webhooks/paystack | None | Paystack webhook handler |
| POST | /webhooks/dojah | None | Dojah webhook handler |
| POST | /admin/auth/login | None | Admin login |
| POST | /admin/auth/forgot-password | None | Admin password reset request |
| POST | /admin/auth/reset-password | None | Admin password reset |
| POST | /admin/auth/setup | None | First-time admin creation |
| GET | /admin/stats | Admin | Platform statistics |
| GET | /admin/users | Admin | List all users |
| GET | /admin/users/{id} | Admin | User detail |
| GET | /admin/transactions | Admin | Platform-wide transactions |
| POST | /admin/pay-in | Admin | Initiate test salary pay-in |
| GET | /admin/pay-in/history | Admin | Pay-in run history |
| GET | /admin/pay-in/{id} | Admin | Pay-in run detail |
| GET | /admin/settings | Admin | Admin profile |
| PATCH | /admin/settings | Admin | Update admin profile |

**Auth levels:** None = public, User = any authenticated user, Verified = email verified, KYC = KYC approved, Eligible = KYC approved + active salary account, Admin = admin JWT

---

## Environment variables

| Variable | Required | Description |
|---|---|---|
| `SECRET_KEY` | Yes | 32-byte hex string for user JWT signing |
| `ADMIN_SECRET_KEY` | Yes | Separate secret for admin JWT signing |
| `DATABASE_URL` | Yes | Async PostgreSQL or SQLite URL |
| `DATABASE_URL_SYNC` | Yes | Sync URL for Alembic migrations |
| `REDIS_URL` | Yes | Redis connection string |
| `DOJAH_APP_ID` | KYC | Dojah sandbox App ID |
| `DOJAH_API_KEY` | KYC | Dojah sandbox secret key |
| `DOJAH_WEBHOOK_SECRET` | KYC | Dojah webhook HMAC secret |
| `PAYSTACK_SECRET_KEY` | Yes | Paystack test secret key |
| `PAYSTACK_PUBLIC_KEY` | Yes | Paystack test public key |
| `PAYSTACK_WEBHOOK_SECRET` | Yes | Paystack webhook HMAC secret |
| `RESEND_API_KEY` | Email | Resend API key |
| `EMAIL_FROM` | Email | Sender email address |
| `USE_MOCK_PROVIDERS` | Dev | `true` to use mock providers locally |
| `APP_ENV` | Yes | `development` / `production` / `testing` |
| `SENTRY_DSN` | Prod | Sentry error tracking DSN |

---

## PRD coverage

Every Must-have functional requirement from the PRD is implemented:

| FR | Requirement | Status |
|---|---|---|
| FR-01 | Register + email verification | ✅ |
| FR-02 | Dashboard access after verification | ✅ |
| FR-03 | Country and phone setup | ✅ |
| FR-04 | Nigeria KYC (NIN/BVN) + liveness | ✅ |
| FR-05 | Verification status display | ✅ |
| FR-06 | Financial eligibility enforcement | ✅ |
| FR-07 | Dedicated virtual salary account | ✅ |
| FR-08 | Expected salary date | ✅ |
| FR-09 | Wallet creation + targets | ✅ |
| FR-10 | Wallet detail + activity | ✅ |
| FR-11 | Move wallet funds to salary | ✅ |
| FR-12 | Beneficiary management | ✅ |
| FR-13 | Beneficiary detail | ✅ |
| FR-14 | Split rule creation | ✅ |
| FR-15 | Allocation methods + priority | ✅ |
| FR-16 | Rule review + activation | ✅ |
| FR-17 | Rule management | ✅ |
| FR-18 | Automatic + manual split execution | ✅ |
| FR-19 | Insufficient funds handling | ✅ |
| FR-20 | Split execution history | ✅ |
| FR-21 | Dashboard | ✅ |
| FR-22 | Transaction history | ✅ |
| FR-23 | Transaction detail + receipts | ✅ |
| FR-24 | Notification preferences | ✅ |
| FR-25 | Profile + settings | ✅ |
| FR-26 | Access controls | ✅ |
| FR-27 | Double-entry ledger | ✅ |
| FR-28 | Duplicate prevention + failure handling | ✅ |
| FR-29 | Admin authentication | ✅ |
| FR-30 | Admin user visibility | ✅ |
| FR-31 | Admin transaction + destination visibility | ✅ |
| FR-32 | Admin salary pay-in | ✅ |
| FR-33 | Admin profile management | ✅ |
