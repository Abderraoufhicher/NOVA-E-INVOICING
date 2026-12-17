# Production Readiness

This document separates capabilities implemented in the repository from integrations that still require a provider, jurisdiction, credentials, or operational approval. Passing CI is not a production certification.

## Implemented and covered by automated checks

- Tenant-scoped API access and ownership checks for customer, supplier, document, catalog, and payment records.
- Short-lived access tokens with server-side revocation on logout and password reset.
- PostgreSQL migration validation and a Docker Compose startup gate that runs migrations before the API and scheduler.
- Invoice, quotation, pro-forma, delivery, credit-note, and debit-note workflows, including source-invoice linkage and cumulative credit-note limits.
- Credit/debit note effects in customer balances, ageing, sales analytics, and net collections.
- Multi-currency customer and supplier balances without summing unlike currencies.
- Supplier payment history, recorded refunds, and purchase balance updates.
- Configurable recurring invoices with calendar-anchor preservation and background execution.
- Opt-in automated reminders, per-invoice limits, retry handling, and deduplication.
- Multilingual PDF generation with embedded fonts, Arabic shaping, pagination, and thread-safe font registration.
- UBL invoice and credit-note XML generation, including original-invoice references for credit notes.
- CI checks for backend tests against PostgreSQL, frontend tests/build, dependency audit, container builds, migrations, and Docker Compose smoke tests.

## External integrations still required before a real production launch

- **Central identity:** NOVA Identity is currently documented as an integration target. The E-Invoicing application still has its local authentication flow; OIDC must be implemented and tested against a running NOVA Identity issuer before claiming SSO. Production MFA and verified-email enforcement must be supplied by that identity provider or implemented and independently tested before relying on local authentication for enterprise accounts.
- **Live payment processing:** payment and refund endpoints currently record manual transactions and use the sandbox adapter. Configure and verify a real payment provider, signed webhooks, idempotency, settlement reconciliation, and provider-side refund handling before accepting live payments.
- **Email delivery:** configure production SMTP credentials, sender-domain authentication (SPF, DKIM, DMARC), delivery monitoring, and retry policy. Automated reminders are disabled until a tenant explicitly opts in.
- **Tenant-branded sender identities:** the current SMTP adapter uses one platform-wide `SMTP_FROM`; per-tenant sender addresses such as `invoices@{workspace}.{BASE_DOMAIN}` and automated sender-domain verification are not implemented. Add a provider-backed sender identity and DNS verification workflow before promising branded sender addresses.
- **Jurisdiction-specific e-invoicing:** generic UBL XML generation is not the same as local tax-authority compliance. Select the legal jurisdiction for each company, implement the applicable profile and official XSD/business-rule validation, certificate/key management, submission protocol, acknowledgements, rejection handling, and legally required archival.
- **Tax configuration:** validate tax rates, exemptions, reverse-charge rules, rounding, and invoice numbering against the selected jurisdiction and accounting policy.
- **Production operations:** configure TLS and DNS, managed secrets, database backups with a tested restore, retention and disaster recovery, centralized logs/metrics/alerts, vulnerability scanning, and load/concurrency testing.
- **Security assurance:** complete an independent security review, verify MFA and account-recovery policy through the chosen identity provider, review data-retention/privacy obligations, and perform penetration testing before handling live financial data.

## Release gate

Do not describe the service as production-certified or legally compliant until the external integrations above are configured for the target jurisdiction and the complete release process—including backup/restore and end-to-end acceptance tests—has been signed off.
