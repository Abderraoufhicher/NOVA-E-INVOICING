import os
import re

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./nova_e_invoicing.db")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-change-me-in-production-please")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "30"))
BASE_DOMAIN = os.getenv("BASE_DOMAIN", "localhost").strip().lower().rstrip(".")
PLATFORM_ADMIN_EMAILS = {e.strip().lower() for e in os.getenv("PLATFORM_ADMIN_EMAILS", "").split(",") if e.strip()}
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "")
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
CORS_ORIGIN_REGEX = os.getenv("CORS_ORIGIN_REGEX", "").strip()
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
REDIS_URL = os.getenv("REDIS_URL", "")

if APP_ENV in {"production", "prod"}:
    if not DATABASE_URL.startswith("postgresql+psycopg://"):
        raise RuntimeError("Production requires PostgreSQL through the Psycopg 3 SQLAlchemy driver.")
    if not REDIS_URL:
        raise RuntimeError("Production requires REDIS_URL for shared rate limiting.")
    if JWT_SECRET == "dev-only-change-me-in-production-please" or len(JWT_SECRET) < 32:
        raise RuntimeError("Production requires a unique JWT_SECRET of at least 32 characters.")
    if not CORS_ORIGINS or "*" in CORS_ORIGINS:
        raise RuntimeError("Production requires explicit CORS_ORIGINS; wildcard origins are forbidden.")
    if BASE_DOMAIN == "localhost" or not re.fullmatch(
            r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}", BASE_DOMAIN):
        raise RuntimeError("Production requires BASE_DOMAIN to be a valid public parent domain.")
    if not CORS_ORIGIN_REGEX:
        # Allow the app origin and one tenant subdomain, but never arbitrary origins.
        CORS_ORIGIN_REGEX = rf"^https://([a-z0-9-]+\.)?{re.escape(BASE_DOMAIN)}$"
    if JWT_EXPIRE_MINUTES < 5 or JWT_EXPIRE_MINUTES > 1440:
        raise RuntimeError("JWT_EXPIRE_MINUTES must be between 5 and 1440 in production.")

RESERVED_SLUGS = {
    "www", "api", "admin", "app", "platform", "support", "help", "mail", "smtp",
    "ftp", "blog", "docs", "status", "billing", "auth", "login", "register",
    "public", "static", "assets", "cdn", "nova", "root", "system", "internal",
    "test", "demo", "dev", "staging", "prod", "production",
}

PLANS = {
    "free": {"name": "Free", "price_monthly": 0, "currency": "USD",
             "limits": {"users": 2, "invoices_month": 10, "customers": 20}},
    "starter": {"name": "Starter", "price_monthly": 9, "currency": "USD",
                "limits": {"users": 5, "invoices_month": 100, "customers": 200}},
    "pro": {"name": "Pro", "price_monthly": 29, "currency": "USD",
            "limits": {"users": 20, "invoices_month": 1000, "customers": 2000}},
    "business": {"name": "Business", "price_monthly": 79, "currency": "USD",
                 "limits": {"users": 100, "invoices_month": 10000, "customers": 20000}},
}
ROLES = ["owner", "admin", "accountant", "finance_manager", "sales", "read_only"]
DOC_TYPES = ["invoice", "quotation", "proforma", "credit_note", "debit_note", "delivery_note"]
DOC_PREFIXES = {"invoice": None, "quotation": "QUO", "proforma": "PRO",
                "credit_note": "CN", "debit_note": "DN", "delivery_note": "DLN"}
