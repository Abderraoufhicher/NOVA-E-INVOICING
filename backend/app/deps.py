import hashlib
import threading
import time
from collections import defaultdict

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from redis import Redis
from redis.exceptions import RedisError

from .config import APP_ENV, PLATFORM_ADMIN_EMAILS, PLANS, REDIS_URL
from .db import get_db
from .models import Company, Document, User, Customer
from .security import decode_jwt
from .services import company_today, company_month_start_utc
from datetime import date

_rate = defaultdict(list)
_rate_lock = threading.Lock()
_last_cleanup = 0.0
_redis = Redis.from_url(REDIS_URL, socket_connect_timeout=1, socket_timeout=1) if REDIS_URL else None


def rate_limit(key: str, limit=20, window=60):
    """Use a shared Redis fixed-window counter in production; bounded local fallback in dev/tests."""
    if _redis is not None:
        digest = hashlib.sha256(key.encode()).hexdigest()
        bucket = int(time.time() // window)
        redis_key = f"nova:rate:{window}:{bucket}:{digest}"
        try:
            hits = _redis.incr(redis_key)
            if hits == 1:
                _redis.expire(redis_key, window + 1)
        except RedisError:
            if APP_ENV in {"production", "prod"}:
                raise HTTPException(503, "Rate limiting service is temporarily unavailable")
        else:
            if hits > limit:
                raise HTTPException(429, "Too many attempts; try again later")
            return

    now = time.monotonic()
    global _last_cleanup
    with _rate_lock:
        if now - _last_cleanup > max(window, 30):
            for existing_key, timestamps in list(_rate.items()):
                recent = [stamp for stamp in timestamps if now - stamp < window]
                if recent:
                    _rate[existing_key] = recent
                else:
                    _rate.pop(existing_key, None)
            _last_cleanup = now
        if key not in _rate and len(_rate) >= 10000:
            raise HTTPException(503, "Rate limiting capacity reached; try again later")
        hits = _rate[key]
        if len(hits) >= limit:
            raise HTTPException(429, "Too many attempts; try again later")
        hits.append(now)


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
    if payload["company_id"] != user.company_id:
        raise HTTPException(401, "Token is no longer valid")
    if payload["auth_version"] != user.auth_version:
        raise HTTPException(401, "Session has been revoked")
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
        today = company_today(company)
        count = db.query(Document).filter(
            Document.company_id == company.id, Document.doc_type == "invoice",
            Document.created_at >= company_month_start_utc(company, today)).count()
    else:
        return
    if count >= limits[kind]:
        raise HTTPException(402, f"Plan limit reached for {kind} ({limits[kind]}). Upgrade your plan.")
