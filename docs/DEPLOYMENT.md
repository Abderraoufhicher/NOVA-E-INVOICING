# Deployment

## Required environment
Set these values through the deployment platform's secret manager (never commit real values):
- `APP_ENV=production`
- `DATABASE_URL=postgresql+psycopg://...` (Psycopg 3 driver; SQLite and other drivers are rejected in production)
- `JWT_SECRET`: unique cryptographically random value of at least 32 characters
- `JWT_EXPIRE_MINUTES`: 5–1440 (default 30 minutes)
- `CORS_ORIGINS`: comma-separated exact browser origins; wildcard is rejected in production
- `REDIS_URL`: private Redis endpoint used for shared authentication rate limits and distributed automation-worker leases
- `BASE_DOMAIN`: parent domain used for workspace subdomains
- `VITE_API_BASE_URL`: public API origin baked into the frontend image at build time
- PostgreSQL credentials and optional `SMTP_*` settings

For local Docker Compose, copy the root `.env.example` to `.env`, replace all example secrets, and set the correct public API and frontend origins. Compose refuses to start when required secrets or URLs are missing. PostgreSQL, Redis, and the API have health checks; the API waits for PostgreSQL and Redis readiness. A dedicated `scheduler` service runs the background worker for due recurring documents and payment reminders. The worker shares the API database and Redis configuration, waits for PostgreSQL and Redis readiness, and restarts automatically. Redis uses append-only persistence on the named `redisdata` volume so rate-limit state and worker leases survive container recreation; Redis persistence is not a substitute for database backups. The backend image installs Noto Arabic and DejaVu Unicode fonts for embedded-font, right-to-left PDF rendering. Redis is internal to the Compose network and is not published to the host.

## Background automation
The Compose `scheduler` service runs `python -m app.worker` independently from web requests. It checks due recurring schedules and reminder dates continuously, uses Redis leases to coordinate worker replicas, and relies on database row locks and unique constraints for recurring-document idempotency. Keep at least one worker replica running. Monitor its logs and alert on repeated generation or delivery failures. Reminder email delivery still requires valid SMTP settings, and automated reminders are disabled for new tenants until an authorized user explicitly enables them.

## Database migrations
Docker Compose runs a one-shot `migrate` service after PostgreSQL is healthy and blocks the API and scheduler until `alembic upgrade head` succeeds. Review migrations and take a verified backup before each production release. For managed deployments outside Compose, run `alembic upgrade head` as an explicit release step before routing traffic to the new API version. Verify the migration revision and application health after deployment.

## Networking and TLS
Expose the frontend and API behind HTTPS. Configure DNS and certificates for the app domain and wildcard workspace subdomains. Ensure `CORS_ORIGINS` contains only trusted frontend origins, including scheme and port where applicable. In production, the API also derives a strict HTTPS origin pattern for the configured `BASE_DOMAIN` and one-level tenant subdomains, so each workspace origin can call the shared API without enabling wildcard CORS.

## Email and payments
Configure SMTP with a verified sender domain and SPF/DKIM/DMARC. Without SMTP, password reset and reminder emails cannot be delivered. For non-Docker backend deployments, install `fonts-noto-core` and `fonts-dejavu-core` at the OS level; the PDF renderer requires an Arabic-capable Unicode font. Payment integrations must use provider-issued credentials, verified webhook signatures, idempotent webhook processing, and separate sandbox/live environments.

## Operations
Use managed PostgreSQL or durable encrypted storage, automated backups, periodic restore drills, monitoring, alerting, log retention, and a documented rollback plan. Do not treat a successful container health check as proof that migrations, email, payment providers, or external e-invoicing authority integrations are operational.

## PostgreSQL backup and restore scripts

The repository includes `scripts/backup-postgres.sh` and `scripts/restore-postgres.sh` for Docker Compose deployments. Run the backup script from the directory containing `docker-compose.yml`; it creates a PostgreSQL custom-format dump, validates the archive with `pg_restore --list`, and writes it with restrictive local permissions. You may pass an explicit output path. The script refuses to overwrite an existing file.

Example:

```bash
bash scripts/backup-postgres.sh
bash scripts/backup-postgres.sh /secure/staging/nova-before-release.dump
```

A restore is destructive and requires the exact target database name as an explicit confirmation. Stop API and scheduler writers first, take a fresh backup, and confirm the target environment before running it:

```bash
docker compose stop backend scheduler
bash scripts/restore-postgres.sh /secure/backups/nova.dump --confirm-database nova_einvoicing
docker compose up -d
```

The restore script verifies the confirmation against `POSTGRES_DB` inside the Compose database container and validates the dump before invoking `pg_restore`. It does not create an off-site copy, encrypt backup files, schedule backups, manage retention, or prove recoverability. Production deployments must additionally configure encrypted off-host storage with restricted credentials, automated backup scheduling and retention, monitoring/alerts, and periodic restore drills into an isolated database. Protect backup files as sensitive financial and personal data. Do not store production dumps in the repository.

## Compliance boundary
The application generates structured UBL 2.1 Invoice and CreditNote XML; other document types are not exported as invoices. The current generic export is not yet validated against the official UBL XSD package and does not implement country-specific profiles, mandatory-field rules, signing, clearance, or government submission. Do not claim tax-authority compliance, clearance, or certification until the applicable jurisdiction adapter, official schema validation, and authority integration have been implemented and independently tested.
