# NOVA E-Invoicing
Independent multi-tenant electronic invoicing SaaS (not an ERP/E-Commerce module). Arabic RTL / English / French.
Create invoices, automate payment reminders, and track collections — from one dashboard.
## Run locally
Backend: `cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/alembic upgrade head && .venv/bin/uvicorn app.main:app --port 8000`
Frontend: `cd frontend && npm install && npm run dev`
Docker: `docker compose up --build` (starts API, frontend, PostgreSQL, Redis, and the background automation worker; migrations explicit: `docker compose exec backend alembic upgrade head`)
Docs: docs/DEPLOYMENT.md, docs/ARCHITECTURE.md. No government e-invoicing submission/certification is claimed; UBL 2.1 generation + adapter architecture included. Email/payment gateways require provider credentials (adapters included, sandbox/log defaults).
