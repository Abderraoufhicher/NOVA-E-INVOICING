# NOVA E-Invoicing — Backend

Independent multi-tenant invoicing SaaS API. FastAPI + SQLAlchemy + Alembic,
PostgreSQL-ready (SQLite for local/tests), Decimal money throughout.

## Run
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # set DATABASE_URL, JWT_SECRET, BASE_DOMAIN, ...
DATABASE_URL=sqlite:///./nova_e_invoicing.db .venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000
```
For local dev without Alembic: `python -m app.main` creates tables directly.
API docs at `/docs`, health at `/health`.

## Tests
```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests -q
```

## Honest integration status
- Email: real SMTP only when `SMTP_HOST` is set; otherwise messages are
  logged and responses report `email_sent: false`.
- Payments: manual payment recording; gateway adapter is sandbox-only and
  never charges. Subscription plan changes are recorded, not billed
  (`billing_configured: false`).
- Compliance: UBL 2.1 XML generation + validation only. No government /
  tax-authority submission is performed or claimed.

## Key design
- Tenant isolation: `company_id` on every tenant table; cross-tenant access
  returns 404. Hostname middleware resolves `{slug}.<BASE_DOMAIN>`.
- Auth: PBKDF2-HMAC-SHA256 passwords, HS256 JWT (stdlib), hashed
  reset/invite tokens, login/register rate limiting.
- Issued documents are immutable (PATCH 409 except notes/cancel);
  corrections via credit notes. Numbering sequences per company + doc type.
- Roles enforced server-side: owner, admin, accountant, finance_manager,
  sales (no purchases/tax), read_only (no writes).
- Platform admin (`PLATFORM_ADMIN_EMAILS`) sees tenant metadata only,
  never tenant financial detail.
