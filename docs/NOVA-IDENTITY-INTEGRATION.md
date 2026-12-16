# NOVA E-Invoicing — NOVA Identity integration

## Decision

NOVA E-Invoicing is a first-class, independent NOVA product and must use the central NOVA Identity service for authentication, alongside NOVA ERP Core and NOVA E-Commerce.

- Identity issuer: configured per environment (for example `https://identity.<NOVA_DOMAIN>`).
- OIDC client ID: `nova-einvoicing`.
- Flow: OpenID Connect Authorization Code with PKCE S256.
- Required scopes: `openid profile email`; request additional scopes only when justified.
- Product callback: register the exact backend callback URL after the deployment URL is chosen. Do not use wildcard redirect URIs.
- Token audience: the E-Invoicing API's dedicated audience.

## Preserve product boundaries

NOVA Identity authenticates the person. E-Invoicing remains authoritative for:
- company/workspace membership and tenant resolution;
- owner, accountant, finance and other product roles;
- invoice, customer, supplier, payment and tax permissions;
- E-Invoicing plans, trials, billing and subscription entitlements;
- all invoicing records and audit history.

An authenticated NOVA account must not automatically become an E-Invoicing company owner or gain access to a workspace. Workspace invitations and membership checks remain enforced by E-Invoicing.

## Required implementation changes

1. Add an OIDC provider/client configuration to E-Invoicing using environment variables for issuer, client ID, client secret (confidential backend client only), callback URL and expected audience. Never hard-code secrets.
2. Implement server-side Authorization Code + PKCE S256 login with cryptographically random state, nonce and verifier. Validate state before code exchange.
3. Validate ID/access token signatures against the issuer JWKS and enforce issuer, audience, expiry, nonce and allowed algorithms. Do not trust decoded-but-unverified JWT claims.
4. Resolve the external identity by the stable pair `(issuer, sub)`, not by email. Add a dedicated external-identity mapping table with unique constraints and migration; preserve existing E-Invoicing user IDs.
5. After identity authentication, require an explicit E-Invoicing workspace selection or invitation/membership resolution. Apply the existing company-scoped authorization on every request.
6. Keep local email/password authentication available during a staged migration only if product policy allows it. Do not silently auto-link accounts by matching email.
7. Implement safe account linking: require recent authentication to NOVA Identity and proof of control of the existing E-Invoicing account, record audit events, and provide rollback/recovery.
8. Implement logout/session revocation behavior and handle identity-provider outages without bypassing authentication.
9. Add tests for valid login, invalid state/nonce, wrong issuer/audience, expired/revoked tokens, unknown subject, duplicate linking, cross-company access denial, invitation flows and local-login migration behavior.
10. Update frontend login/logout and error states to redirect through NOVA Identity while preserving Arabic RTL, English and French UX.

## Existing implementation to migrate

The current E-Invoicing backend has its own `/api/auth/register`, `/api/auth/login`, `/api/auth/me` and password-reset flow. It currently issues its own HS256 bearer token and stores local password hashes on the E-Invoicing user record. The SSO implementation must replace or phase out this login path deliberately; it must not assume the product is already connected to NOVA Identity.

## Rollout sequence

1. Configure a non-production OIDC client and callback URLs.
2. Add external identity mapping and migrations without changing existing user IDs or company records.
3. Complete backend token validation and tenant/membership enforcement.
4. Complete frontend login/logout integration.
5. Run unit, integration, security and cross-tenant isolation tests.
6. Pilot with selected accounts using explicit verified account linking.
7. Enable SSO by environment/feature flag; retain a documented rollback path.
8. Disable legacy password login only after successful migration and operational approval.

## Current status

This document defines the required integration contract. It is not evidence that E-Invoicing SSO has been implemented or deployed. Production sign-in must not be advertised until the full sequence and tests are complete.
