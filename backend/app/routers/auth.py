import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from ..config import BASE_DOMAIN, RESERVED_SLUGS
from ..db import get_db
from ..deps import current_user, rate_limit
from ..models import Company, PasswordResetToken, ReminderSettings, TaxSettings, User
from ..security import create_jwt, hash_password, hash_token, new_token, verify_password
from ..serializers import company_out, user_out
from ..services import audit, send_email, slugify, local_today

router = APIRouter(tags=["auth"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SLUG_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,58}[a-z0-9])?$")


def validate_slug(slug):
    if not SLUG_RE.match(slug or "") or len(slug) < 3:
        raise HTTPException(422, "Slug must be 3+ chars: lowercase letters, digits, hyphens")
    if slug in RESERVED_SLUGS:
        raise HTTPException(422, "Slug is reserved")


def auth_response(user, company):
    return {"access_token": create_jwt(user.id, company.id, user.role, user.auth_version),
            "token_type": "bearer", "user": user_out(user), "company": company_out(company)}


@router.get("/api/workspaces/check-slug")
def check_slug(slug: str, db: Session = Depends(get_db)):
    slug = slugify(slug)
    reserved = slug in RESERVED_SLUGS or len(slug) < 3 or not SLUG_RE.match(slug)
    taken = db.query(Company).filter_by(slug=slug).first() is not None
    return {"slug": slug, "available": not reserved and not taken,
            "url": f"https://{slug}.{BASE_DOMAIN}"}


@router.post("/api/auth/register", status_code=201)
async def register(request: Request, db: Session = Depends(get_db)):
    body = await request.json()
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    rate_limit(f"register:{request.client.host}:{email}")
    if not EMAIL_RE.match(email):
        raise HTTPException(422, "Invalid email")
    if len(password) < 8:
        raise HTTPException(422, "Password must be at least 8 characters")
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "Email already registered")
    company_name = str(body.get("company_name") or body.get("name") or "My Company").strip()
    slug = slugify(body["slug"]) if body.get("slug") else slugify(company_name)
    if body.get("slug"):
        validate_slug(slug)
        if db.query(Company).filter_by(slug=slug).first():
            raise HTTPException(409, "Slug already taken")
    else:
        base, n = slug, 2
        if slug in RESERVED_SLUGS:
            slug = f"{slug}-company"
            base = slug
        while db.query(Company).filter_by(slug=slug).first():
            slug = f"{base}-{n}"; n += 1
    timezone_name = str(body.get("timezone") or "Asia/Dubai").strip()
    try:
        ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise HTTPException(422, "timezone must be a valid IANA timezone")
    company = Company(name=company_name, slug=slug, timezone=timezone_name,
                      country=body.get("country", ""), currency=body.get("currency", "USD"),
                      language=body.get("language", "ar"), email=email,
                      trial_ends=local_today(timezone_name) + timedelta(days=14))
    db.add(company); db.flush()
    user = User(company_id=company.id, email=email, password_hash=hash_password(password),
                name=body.get("name", ""), role="owner")
    db.add(user)
    db.add(ReminderSettings(company_id=company.id, enabled=False, offsets_days=[-3, 0, 7, 14],
                            max_reminders=3,
                            channel="email",
                            templates={"ar": "تذكير: الفاتورة {number} بمبلغ {amount} تستحق في {due_date}",
                                       "en": "Reminder: invoice {number} for {amount} is due on {due_date}",
                                       "fr": "Rappel : la facture {number} de {amount} est due le {due_date}"}))
    db.add(TaxSettings(company_id=company.id, country=company.country, rates=[],
                       tax_inclusive=False, reverse_charge=False, required_fields=[]))
    db.flush()
    audit(db, company.id, user.id, "auth.register", "company", company.id)
    db.commit(); db.refresh(user); db.refresh(company)
    return auth_response(user, company)


@router.post("/api/auth/login")
async def login(request: Request, db: Session = Depends(get_db)):
    body = await request.json()
    email = str(body.get("email", "")).strip().lower()
    rate_limit(f"login:{request.client.host}:{email}")
    user = db.query(User).filter_by(email=email).first()
    if not user or not user.active or not verify_password(str(body.get("password", "")), user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    company = db.get(Company, user.company_id)
    audit(db, company.id, user.id, "auth.login", "user", user.id)
    db.commit()
    return auth_response(user, company)


@router.get("/api/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"user": user_out(user), "company": company_out(db.get(Company, user.company_id))}


@router.post("/api/auth/logout")
def logout(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Revoke every access token issued to this user."""
    user.auth_version += 1
    audit(db, user.company_id, user.id, "auth.logout", "user", user.id)
    db.commit()
    return {"ok": True}


@router.post("/api/auth/forgot-password")
async def forgot(request: Request, db: Session = Depends(get_db)):
    body = await request.json()
    email = str(body.get("email", "")).strip().lower()
    rate_limit(f"forgot:{request.client.host}:{email}", limit=10)
    user = db.query(User).filter_by(email=email).first()
    if user:
        token = new_token()
        db.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(token),
                                  expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=2)))
        send_email(db, user.company_id, email, "Reset your NOVA E-Invoicing password",
                   f"Use this token to reset your password (valid 2 hours): {token}",
                   kind="password_reset")
        db.commit()
    # The response is deliberately identical whether the account exists or not.
    return {"ok": True, "message": "If the account exists, password reset instructions will be sent."}


@router.post("/api/auth/reset-password")
async def reset(request: Request, db: Session = Depends(get_db)):
    rate_limit(f"reset-password:{request.client.host}", limit=10, window=60)
    body = await request.json()
    password = str(body.get("password", ""))
    if len(password) < 8:
        raise HTTPException(422, "Password must be at least 8 characters")
    row = db.query(PasswordResetToken).filter_by(token_hash=hash_token(str(body.get("token", "")))).with_for_update().first()
    if not row or row.used or row.expires_at <= datetime.now(timezone.utc).replace(tzinfo=None):
        raise HTTPException(400, "Invalid or expired reset token")
    user = db.get(User, row.user_id)
    user.password_hash = hash_password(password)
    user.auth_version += 1
    db.query(PasswordResetToken).filter_by(user_id=user.id, used=False).update(
        {"used": True}, synchronize_session=False)
    audit(db, user.company_id, user.id, "auth.password_reset", "user", user.id)
    db.commit()
    return {"ok": True}
