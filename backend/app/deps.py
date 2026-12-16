import time
from collections import defaultdict
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from .config import PLATFORM_ADMIN_EMAILS, PLANS
from .db import get_db
from .models import Company, Document, User, Customer
from .security import decode_jwt
from datetime import date

_rate = defaultdict(list)


def rate_limit(key: str, limit=20, window=60):
    now = time.time()
    hits = [t for t in _rate[key] if now - t < window]
    if len(hits) >= limit:
        raise HTTPException(429, "Too many attempts; try again later")
    hits.append(now)
    _rate[key] = hits


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(401, "Not authenticated")
    payload = decode_jwt(auth[7:].strip())
    if not payload:
        raise HTTPException(401, "Invalid or expired token")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.active:
        raise HTTPException(401, "User not found or inactive")
    tenant_company_id = getattr(request.state, "tenant_company_id", None)
    if tenant_company_id and tenant_company_id != user.company_id:
        raise HTTPException(403, "Token does not belong to this workspace")
    return user


def require_write(user: User = Depends(current_user)) -> User:
    if user.role == "read_only":
        raise HTTPException(403, "Read-only role cannot make changes")
    return user


def require_roles(*roles):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Insufficient role")
        return user
    return dep


def block_sales(user: User = Depends(current_user)) -> User:
    if user.role == "sales":
        raise HTTPException(403, "Sales role has no access to this area")
    return user


def is_platform_admin(user) -> bool:
    return user.email.lower() in PLATFORM_ADMIN_EMAILS


def plan_limits(company) -> dict:
    return PLANS.get(company.plan, PLANS["free"])["limits"]


def check_limit(db, company, kind):
    """kind: users|customers|invoices_month. Raises 402 when exceeded."""
    limits = plan_limits(company)
    if kind == "users":
        count = db.query(User).filter_by(company_id=company.id, active=True).count()
    elif kind == "customers":
        count = db.query(Customer).filter_by(company_id=company.id).count()
    elif kind == "invoices_month":
        today = date.today()
        count = db.query(Document).filter(
            Document.company_id == company.id, Document.doc_type == "invoice",
            Document.created_at >= date(today.year, today.month, 1)).count()
    else:
        return
    if count >= limits[kind]:
        raise HTTPException(402, f"Plan limit reached for {kind} ({limits[kind]}). Upgrade your plan.")
