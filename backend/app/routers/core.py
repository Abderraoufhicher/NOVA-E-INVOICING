"""Company, customers, suppliers, catalog CRUD."""
from decimal import Decimal, InvalidOperation
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import check_limit, current_user, require_roles, require_write
from ..helpers import apply_fields, get_tenant, paginate
from ..models import CatalogItem, Company, Customer, Supplier, TaxSettings, User
from ..serializers import catalog_out, company_out, customer_out, supplier_out
from ..services import audit
from .auth import validate_slug

router = APIRouter(tags=["core"])
COMPANY_FIELDS = ["name", "legal_name", "slug", "logo_url", "brand_color", "website",
                  "city", "registration_number", "bank_details", "footer_text",
                  "country", "currency", "language", "tax_id", "address", "email",
                  "phone", "invoice_prefix", "default_tax_rate", "timezone"]
PARTY_FIELDS = ["name", "email", "phone", "tax_id", "address", "city", "country", "language", "currency",
                "payment_terms_days", "credit_limit", "notes"]
CATALOG_FIELDS = ["name", "sku", "description", "unit", "price", "tax_rate",
                  "category", "active", "type"]


@router.get("/api/company")
def get_company(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return company_out(db.get(Company, user.company_id))


@router.get("/api/company/branding")
def branding(user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = company_out(db.get(Company, user.company_id))
    return {k: c[k] for k in ("id", "name", "slug", "logo_url", "brand_color",
                              "country", "currency", "language", "invoice_prefix")}


@router.patch("/api/company")
async def patch_company(request: Request, user: User = Depends(require_roles("owner", "admin")),
                        db: Session = Depends(get_db)):
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(422, "Company profile must be an object")
    unknown = set(body) - set(COMPANY_FIELDS)
    if unknown:
        raise HTTPException(422, f"Unsupported company fields: {', '.join(sorted(unknown))}")
    limits = {
        "name": 255, "legal_name": 255, "slug": 100, "logo_url": 1000,
        "brand_color": 20, "website": 500, "city": 120, "registration_number": 100,
        "bank_details": 5000, "footer_text": 2000, "country": 100, "currency": 10,
        "language": 10, "tax_id": 100, "address": 2000, "email": 255,
        "phone": 50, "invoice_prefix": 20, "timezone": 100,
    }
    for field, limit in limits.items():
        if field in body and body[field] is not None:
            if not isinstance(body[field], str) or len(body[field]) > limit:
                raise HTTPException(422, f"{field} must be a string of at most {limit} characters")
            body[field] = body[field].strip()
    if "timezone" in body:
        try:
            ZoneInfo(body["timezone"])
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            raise HTTPException(422, "timezone must be a valid IANA timezone")

    for field in ("name", "slug", "brand_color", "currency", "language", "invoice_prefix"):
        if field in body and not body[field]:
            raise HTTPException(422, f"{field} cannot be empty")
    if body.get("email") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", body["email"]):
        raise HTTPException(422, "Company email is invalid")
    if body.get("website") and not re.match(r"^https?://[^\s/$.?#].[^\s]*$", body["website"], re.I):
        raise HTTPException(422, "Website must be a valid http or https URL")
    if body.get("logo_url") and not re.match(r"^https?://[^\s/$.?#].[^\s]*$", body["logo_url"], re.I):
        raise HTTPException(422, "logo_url must be a valid http or https URL")
    if body.get("brand_color") and not re.fullmatch(r"#[0-9a-fA-F]{6}", body["brand_color"]):
        raise HTTPException(422, "brand_color must be a six-digit hexadecimal color")
    if body.get("currency") and not re.fullmatch(r"[A-Za-z]{3}", body["currency"]):
        raise HTTPException(422, "currency must be a three-letter code")
    if body.get("language") and body["language"] not in {"ar", "en", "fr"}:
        raise HTTPException(422, "language must be ar, en, or fr")
    if "default_tax_rate" in body and body["default_tax_rate"] is not None:
        try:
            tax_rate = Decimal(str(body["default_tax_rate"]))
        except (InvalidOperation, ValueError, TypeError):
            raise HTTPException(422, "default_tax_rate must be a valid number")
        if not tax_rate.is_finite() or tax_rate < 0 or tax_rate > 100:
            raise HTTPException(422, "default_tax_rate must be between 0 and 100")
    company = db.get(Company, user.company_id)
    if body.get("slug") and body["slug"] != company.slug:
        validate_slug(body["slug"])
        if db.query(Company).filter(Company.slug == body["slug"], Company.id != company.id).first():
            raise HTTPException(409, "Slug already taken")
    apply_fields(company, body, COMPANY_FIELDS, decimal_fields=("default_tax_rate",))
    if "tax_id" in body or "country" in body:
        tax_settings = db.query(TaxSettings).filter_by(company_id=company.id).first()
        if tax_settings:
            if "tax_id" in body:
                tax_settings.tax_id = company.tax_id
            if "country" in body:
                tax_settings.country = company.country
    audit(db, company.id, user.id, "company.update", "company", company.id)
    db.commit(); db.refresh(company)
    return company_out(company)


def validate_party_payload(body):
    if not isinstance(body, dict):
        raise HTTPException(422, "Party profile must be an object")
    unknown = set(body) - set(PARTY_FIELDS)
    if unknown:
        raise HTTPException(422, f"Unsupported party fields: {', '.join(sorted(unknown))}")
    limits = {"name": 255, "email": 255, "phone": 50, "tax_id": 100,
              "address": 2000, "city": 120, "country": 100, "language": 10,
              "currency": 10, "notes": 5000}
    for field, limit in limits.items():
        if field in body and body[field] is not None:
            if not isinstance(body[field], str) or len(body[field]) > limit:
                raise HTTPException(422, f"{field} must be a string of at most {limit} characters")
            body[field] = body[field].strip()
    if "name" in body and not body["name"]:
        raise HTTPException(422, "name is required")
    if body.get("email") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", body["email"]):
        raise HTTPException(422, "email is invalid")
    if body.get("currency") and not re.fullmatch(r"[A-Za-z]{3}", body["currency"]):
        raise HTTPException(422, "currency must be a three-letter code")
    if body.get("language") and body["language"] not in {"ar", "en", "fr"}:
        raise HTTPException(422, "language must be ar, en, or fr")
    if "payment_terms_days" in body and body["payment_terms_days"] is not None:
        raw = body["payment_terms_days"]
        if isinstance(raw, bool):
            raise HTTPException(422, "payment_terms_days must be an integer")
        try:
            terms = int(raw)
        except (TypeError, ValueError):
            raise HTTPException(422, "payment_terms_days must be an integer")
        if terms < 0 or terms > 3650:
            raise HTTPException(422, "payment_terms_days must be between 0 and 3650")
        body["payment_terms_days"] = terms
    if "credit_limit" in body and body["credit_limit"] is not None:
        try:
            limit = Decimal(str(body["credit_limit"]))
        except (InvalidOperation, ValueError, TypeError):
            raise HTTPException(422, "credit_limit must be a valid number")
        if not limit.is_finite() or limit < 0 or limit > Decimal("999999999999.99"):
            raise HTTPException(422, "credit_limit must be a supported non-negative amount")
    return body


def _crud(router_, path, model, fields, out, decimal_fields=(), create_hook=None, validate_hook=None):
    @router_.get(path)
    def list_(q: str = "", limit: int = 200, offset: int = 0,
              user: User = Depends(current_user), db: Session = Depends(get_db)):
        query = db.query(model).filter_by(company_id=user.company_id)
        if q and hasattr(model, "name"):
            query = query.filter(model.name.ilike(f"%{q}%"))
        rows = paginate(query.order_by(model.id.desc()), limit, offset)
        return [out(db, r) if out in (customer_out, supplier_out) else out(r) for r in rows]

    @router_.post(path, status_code=201)
    async def create(request: Request, user: User = Depends(require_write),
                     db: Session = Depends(get_db)):
        body = await request.json()
        if validate_hook:
            body = validate_hook(body)
        if not str(body.get("name", "")).strip():
            raise HTTPException(422, "name is required")
        if create_hook:
            create_hook(db, user)
        obj = model(company_id=user.company_id)
        apply_fields(obj, body, fields, decimal_fields=decimal_fields)
        db.add(obj); db.flush()
        audit(db, user.company_id, user.id, f"{model.__tablename__}.create", model.__tablename__, obj.id)
        db.commit(); db.refresh(obj)
        return out(db, obj) if out in (customer_out, supplier_out) else out(obj)

    @router_.get(path + "/{obj_id}")
    def detail(obj_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
        obj = get_tenant(db, model, obj_id, user.company_id)
        return out(db, obj) if out in (customer_out, supplier_out) else out(obj)

    @router_.patch(path + "/{obj_id}")
    async def patch(obj_id: int, request: Request, user: User = Depends(require_write),
                    db: Session = Depends(get_db)):
        obj = get_tenant(db, model, obj_id, user.company_id)
        body = await request.json()
        if validate_hook:
            body = validate_hook(body)
        apply_fields(obj, body, fields, decimal_fields=decimal_fields)
        audit(db, user.company_id, user.id, f"{model.__tablename__}.update", model.__tablename__, obj.id)
        db.commit(); db.refresh(obj)
        return out(db, obj) if out in (customer_out, supplier_out) else out(obj)

    @router_.delete(path + "/{obj_id}")
    def delete(obj_id: int, user: User = Depends(require_write), db: Session = Depends(get_db)):
        obj = get_tenant(db, model, obj_id, user.company_id)
        audit(db, user.company_id, user.id, f"{model.__tablename__}.delete", model.__tablename__, obj.id)
        db.delete(obj); db.commit()
        return {"ok": True}


_crud(router, "/api/customers", Customer, PARTY_FIELDS, customer_out,
      decimal_fields=("credit_limit",), validate_hook=validate_party_payload,
      create_hook=lambda db, user: check_limit(db, db.get(Company, user.company_id), "customers"))
_crud(router, "/api/suppliers", Supplier, PARTY_FIELDS, supplier_out,
      decimal_fields=("credit_limit",), validate_hook=validate_party_payload)
_crud(router, "/api/catalog", CatalogItem, CATALOG_FIELDS, catalog_out,
      decimal_fields=("price", "tax_rate"))
