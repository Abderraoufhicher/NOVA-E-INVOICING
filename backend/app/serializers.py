from datetime import date
from .config import PLATFORM_ADMIN_EMAILS
from .models import Company, Document, Purchase
from .services import D, effective_status, num, company_today


def company_out(c):
    return {"id": c.id, "name": c.name, "legal_name": c.legal_name or "",
            "slug": c.slug, "logo_url": c.logo_url or "", "brand_color": c.brand_color,
            "website": c.website or "", "city": c.city or "",
            "registration_number": c.registration_number or "",
            "bank_details": c.bank_details or "", "footer_text": c.footer_text or "",
            "country": c.country, "currency": c.currency,
            "language": c.language, "tax_id": c.tax_id, "address": c.address,
            "email": c.email, "phone": c.phone, "invoice_prefix": c.invoice_prefix,
            "default_tax_rate": num(c.default_tax_rate), "timezone": c.timezone,
            "plan": c.plan, "subscription_status": c.subscription_status,
            "trial_ends": c.trial_ends.isoformat() if c.trial_ends else None,
            "created_at": c.created_at.isoformat() if c.created_at else None}


def user_out(u):
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role,
            "company_id": u.company_id, "active": bool(u.active),
            "is_platform_admin": u.email.lower() in PLATFORM_ADMIN_EMAILS,
            "created_at": u.created_at.isoformat() if u.created_at else None}


def _balances_by_currency(db, company_id, customer_id=None, supplier_id=None):
    balances = {}
    company = db.get(Company, company_id)
    today = company_today(company)

    def bucket(currency):
        return balances.setdefault(currency or "USD", {"outstanding": D(0), "overdue": D(0), "credits": D(0)})

    statuses = ["issued", "sent", "partially_paid", "partially_refunded", "refunded"]
    if customer_id:
        documents = db.query(Document).filter(
            Document.company_id == company_id,
            Document.customer_id == customer_id,
            Document.supplier_id.is_(None),
            Document.doc_type.in_(["invoice", "credit_note", "debit_note"]),
            Document.status.in_(statuses),
        ).all()
        for document in documents:
            current = bucket(document.currency)
            amount = D(document.total) - D(document.paid_amount)
            if document.doc_type == "credit_note":
                current["outstanding"] -= amount
                current["credits"] += amount
            else:
                current["outstanding"] += amount
                if amount > 0 and document.due_date and document.due_date < today:
                    current["overdue"] += amount
    elif supplier_id:
        purchases = db.query(Purchase).filter_by(
            company_id=company_id, supplier_id=supplier_id).all()
        for purchase in purchases:
            current = bucket(purchase.currency)
            amount = D(purchase.amount) + D(purchase.tax_amount) - D(purchase.paid_amount)
            current["outstanding"] += amount
            if amount > 0 and purchase.due_date and purchase.due_date < today:
                current["overdue"] += amount
        documents = db.query(Document).filter(
            Document.company_id == company_id,
            Document.supplier_id == supplier_id,
            Document.doc_type.in_(["invoice", "credit_note", "debit_note"]),
            Document.status.in_(statuses),
        ).all()
        for document in documents:
            current = bucket(document.currency)
            amount = D(document.total) - D(document.paid_amount)
            if document.doc_type == "credit_note":
                current["outstanding"] -= amount
                current["credits"] += amount
            else:
                current["outstanding"] += amount
                if amount > 0 and document.due_date and document.due_date < today:
                    current["overdue"] += amount
    for current in balances.values():
        current["overdue"] = max(D(0), current["overdue"] - current["credits"])
    return balances


def customer_out(db, c):
    balances = _balances_by_currency(db, c.company_id, customer_id=c.id)
    company = db.get(Company, c.company_id)
    currency = c.currency or (company.currency if company else "USD") or "USD"
    selected = balances.get(currency, {"outstanding": D(0), "overdue": D(0)})
    by_currency = {cur: {"outstanding": num(value["outstanding"]),
                         "overdue": num(value["overdue"])}
                   for cur, value in balances.items()}
    return {"id": c.id, "company_id": c.company_id, "name": c.name, "email": c.email,
            "phone": c.phone, "tax_id": c.tax_id, "address": c.address, "city": c.city, "country": c.country,
            "language": c.language, "currency": currency,
            "payment_terms_days": c.payment_terms_days, "credit_limit": num(c.credit_limit),
            "notes": c.notes, "balance": num(selected["outstanding"]),
            "outstanding": num(selected["outstanding"]), "overdue": num(selected["overdue"]),
            "balances_by_currency": by_currency,
            "created_at": c.created_at.isoformat() if c.created_at else None}


def supplier_out(db, s):
    balances = _balances_by_currency(db, s.company_id, supplier_id=s.id)
    company = db.get(Company, s.company_id)
    currency = s.currency or (company.currency if company else "USD") or "USD"
    selected = balances.get(currency, {"outstanding": D(0), "overdue": D(0)})
    by_currency = {cur: {"outstanding": num(value["outstanding"]),
                         "overdue": num(value["overdue"])}
                   for cur, value in balances.items()}
    return {"id": s.id, "company_id": s.company_id, "name": s.name, "email": s.email,
            "phone": s.phone, "tax_id": s.tax_id, "address": s.address, "city": s.city, "country": s.country,
            "language": s.language, "currency": currency,
            "payment_terms_days": s.payment_terms_days, "credit_limit": num(s.credit_limit),
            "notes": s.notes, "balance": num(selected["outstanding"]),
            "outstanding": num(selected["outstanding"]), "overdue": num(selected["overdue"]),
            "balances_by_currency": by_currency,
            "created_at": s.created_at.isoformat() if s.created_at else None}


def catalog_out(i):
    return {"id": i.id, "company_id": i.company_id, "name": i.name, "sku": i.sku,
            "description": i.description, "unit": i.unit, "price": num(i.price),
            "tax_rate": num(i.tax_rate), "category": i.category,
            "active": bool(i.active), "type": i.type}


def line_out(ln):
    return {"id": ln.id, "catalog_item_id": ln.catalog_item_id,
            "description": ln.description, "quantity": float(D(ln.quantity)),
            "unit_price": num(ln.unit_price), "tax_rate": num(ln.tax_rate),
            "discount_percent": num(ln.discount_percent), "line_total": num(ln.line_total)}


def document_out(d, include_lines=True):
    out = {"id": d.id, "company_id": d.company_id, "doc_type": d.doc_type,
           "number": d.number, "customer_id": d.customer_id, "supplier_id": d.supplier_id,
           "source_document_id": d.source_document_id, "recurring_id": d.recurring_id,
           "customer_name": d.customer.name if d.customer else None,
           "supplier_name": d.supplier.name if d.supplier else None,
           "issue_date": d.issue_date.isoformat() if d.issue_date else None,
           "due_date": d.due_date.isoformat() if d.due_date else None,
           "currency": d.currency, "language": d.language,
           "status": effective_status(d),
           "discount_percent": num(d.discount_percent), "shipping": num(d.shipping),
           "notes": d.notes, "subtotal": num(d.subtotal), "tax_total": num(d.tax_total),
           "total": num(d.total), "paid_amount": num(d.paid_amount),
           "balance_due": num(D(d.total) - D(d.paid_amount)),
           "public_token": d.public_token,
           "issued_at": d.issued_at.isoformat() if d.issued_at else None,
           "created_at": d.created_at.isoformat() if d.created_at else None,
           "updated_at": d.updated_at.isoformat() if d.updated_at else None}
    if include_lines:
        out["lines"] = [line_out(ln) for ln in d.lines]
    return out


def purchase_out(p):
    return {"id": p.id, "company_id": p.company_id, "supplier_id": p.supplier_id,
            "number": p.number, "supplier_name": p.supplier.name if p.supplier else None,
            "date": p.date.isoformat() if p.date else None,
            "due_date": p.due_date.isoformat() if p.due_date else None,
            "amount": num(p.amount), "tax_amount": num(p.tax_amount),
            "total": num(D(p.amount) + D(p.tax_amount)),
            "currency": p.currency, "category": p.category, "status": p.status,
            "paid_amount": num(p.paid_amount),
            "balance_due": num(D(p.amount) + D(p.tax_amount) - D(p.paid_amount)),
            "notes": p.notes}


def purchase_payment_out(p):
    purchase = p.purchase
    return {"id": p.id, "company_id": p.company_id, "purchase_id": p.purchase_id,
            "purchase_number": purchase.number if purchase else None,
            "amount": num(p.amount), "method": p.method,
            "date": p.date.isoformat() if p.date else None,
            "reference": p.reference, "notes": p.notes, "status": p.status,
            "created_at": p.created_at.isoformat() if p.created_at else None}


def payment_out(p):
    document = p.document
    return {"id": p.id, "company_id": p.company_id, "document_id": p.document_id,
            "document_number": document.number if document else None,
            "customer_name": document.customer.name if document and document.customer else None,
            "amount": num(p.amount), "method": p.method,
            "date": p.date.isoformat() if p.date else None,
            "reference": p.reference, "notes": p.notes, "status": p.status,
            "created_at": p.created_at.isoformat() if p.created_at else None}
