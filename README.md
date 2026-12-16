# NOVA E-Invoicing
Independent multi-tenant electronic invoicing SaaS (not an ERP/E-Commerce module). Arabic RTL / English / French.
Create invoices, automate payment reminders, and track collections — from one dashboard.
## Run locally
Backend: `cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/alembic upgrade head && .venv/bin/uvicorn app.main:app --port 8000`
Frontend: `cd frontend && npm install && npm run dev`
Docker: `docker compose up --build` (runs the one-shot migration service first, then starts API, frontend, PostgreSQL, Redis, and the background automation worker)
Docs: docs/DEPLOYMENT.md, docs/ARCHITECTURE.md. No government e-invoicing submission/certification is claimed; UBL 2.1 generation + adapter architecture included. Email/payment gateways require provider credentials (adapters included, sandbox/log defaults).


## Production readiness

See [the production readiness checklist](docs/PRODUCTION-READINESS.md) for implemented capabilities and external release gates.
