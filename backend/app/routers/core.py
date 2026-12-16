"""Company, customers, suppliers, catalog CRUD."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import check_limit, current_user, require_roles, require_write
from ..helpers import apply_fields, get_tenant, paginate
from ..models import CatalogItem, Company, Customer, Supplier, User
from ..serializers import catalog_out, company_out, customer_out, supplier_out
from ..services import audit
from .auth import validate_slug

router = APIRouter(tags=["core"])
COMPANY_FIELDS = ["name", "legal_name", "slug", "logo_url", "brand_color", "website",
                  "city", "registration_number", "bank_details", "footer_text",
                  "country", "currency", "language", "tax_id", "address", "email",
                  "phone", "invoice_prefix", "default_tax_rate", "timezone"]
PARTY_FIELDS = ["name", "email", "phone", "tax_id", "address", "language", "currency",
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
    company = db.get(Company, user.company_id)
    if body.get("slug") and body["slug"] != company.slug:
        validate_slug(body["slug"])
        if db.query(Company).filter(Company.slug == body["slug"], Company.id != company.id).first():
            raise HTTPException(409, "Slug already taken")
    apply_fields(company, body, COMPANY_FIELDS, decimal_fields=("default_tax_rate",))
    audit(db, company.id, user.id, "company.update", "company", company.id)
    db.commit(); db.refresh(company)
    return company_out(company)


def _crud(router_, path, model, fields, out, decimal_fields=(), create_hook=None):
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
        apply_fields(obj, await request.json(), fields, decimal_fields=decimal_fields)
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
      decimal_fields=("credit_limit",),
      create_hook=lambda db, user: check_limit(db, db.get(Company, user.company_id), "customers"))
_crud(router, "/api/suppliers", Supplier, PARTY_FIELDS, supplier_out,
      decimal_fields=("credit_limit",))
_crud(router, "/api/catalog", CatalogItem, CATALOG_FIELDS, catalog_out,
      decimal_fields=("price", "tax_rate"))
