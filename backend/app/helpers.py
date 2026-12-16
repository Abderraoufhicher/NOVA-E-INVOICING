from datetime import date, datetime
from fastapi import HTTPException
from .services import D


def parse_date(v, default=None):
    if v is None or v == "":
        return default
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(422, f"Invalid date: {v}")


def get_tenant(db, model, obj_id, company_id):
    obj = db.query(model).filter(model.id == obj_id, model.company_id == company_id).first()
    if not obj:
        raise HTTPException(404, "Not found")
    return obj


def apply_fields(obj, body, fields, decimal_fields=(), date_fields=()):
    for f in fields:
        if f in body and body[f] is not None:
            v = body[f]
            if f in decimal_fields:
                v = D(v)
            elif f in date_fields:
                v = parse_date(v)
            setattr(obj, f, v)


def paginate(q, limit=200, offset=0):
    return q.offset(max(offset, 0)).limit(min(max(limit, 1), 500)).all()
