from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session
from ..config import DOC_TYPES
from ..db import get_db
from ..deps import check_limit, current_user, require_write
from ..helpers import apply_fields, get_tenant, paginate, parse_date
from ..models import CatalogItem, Company, Customer, Document, DocumentLine, Supplier, TaxSettings, User
from ..security import new_token
from ..serializers import document_out
from ..services import (D, assign_number, audit, calculate, document_pdf,
                        document_ubl, effective_status, send_email)

router = APIRouter(tags=["documents"])
DOC_FIELDS = ["doc_type", "customer_id", "supplier_id", "issue_date", "due_date",
              "currency", "language", "discount_percent", "shipping", "notes"]


def tax_flags(db, company_id):
    ts = db.query(TaxSettings).filter_by(company_id=company_id).first()
    return (bool(ts.tax_inclusive), bool(ts.reverse_charge)) if ts else (False, False)


def _validated_decimal(value, field, default="0"):
    try:
        number = D(default if value is None or value == "" else value)
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(422, f"{field} must be a valid number")
    if not number.is_finite():
        raise HTTPException(422, f"{field} must be finite")
    return number


def set_lines(db, doc, lines):
    if not isinstance(lines, list):
        raise HTTPException(422, "lines must be an array")
    document_discount = _validated_decimal(doc.discount_percent, "discount_percent")
    shipping = _validated_decimal(doc.shipping, "shipping")
    if document_discount < 0 or document_discount > 100:
        raise HTTPException(422, "discount_percent must be between 0 and 100")
    if shipping < 0 or shipping > Decimal("999999999999.99"):
        raise HTTPException(422, "shipping must be a non-negative supported amount")

    company = db.get(Company, doc.company_id)
    default_tax_rate = D(company.default_tax_rate or 0) if company else Decimal("0")
    validated_lines = []
    for index, line in enumerate(lines, start=1):
        if not isinstance(line, dict):
            raise HTTPException(422, f"Line {index} must be an object")
        description = str(line.get("description") or "").strip()
        if not description:
            raise HTTPException(422, f"Line {index} description is required")
        if len(description) > 500:
            raise HTTPException(422, f"Line {index} description must be 500 characters or fewer")
        quantity = _validated_decimal(line.get("quantity", 1), f"Line {index} quantity", "1")
        unit_price = _validated_decimal(line.get("unit_price", 0), f"Line {index} unit_price")
        tax_rate = _validated_decimal(line.get("tax_rate", default_tax_rate), f"Line {index} tax_rate")
        discount = _validated_decimal(line.get("discount_percent", 0), f"Line {index} discount_percent")
        if quantity <= 0 or quantity > Decimal("99999999999.999"):
            raise HTTPException(422, f"Line {index} quantity must be positive and within supported limits")
        if quantity * unit_price * (Decimal("1") + tax_rate / Decimal("100")) > Decimal("999999999999.99"):
            raise HTTPException(422, f"Line {index} total exceeds the supported amount")
        if unit_price < 0 or unit_price > Decimal("999999999999.99"):
            raise HTTPException(422, f"Line {index} unit_price is outside supported limits")
        if tax_rate < 0 or tax_rate > 100:
            raise HTTPException(422, f"Line {index} tax_rate must be between 0 and 100")
        if discount < 0 or discount > 100:
            raise HTTPException(422, f"Line {index} discount_percent must be between 0 and 100")
        catalog_item_id = line.get("catalog_item_id")
        if catalog_item_id is not None:
            try:
                catalog_item_id = int(catalog_item_id)
            except (TypeError, ValueError):
                raise HTTPException(422, f"Line {index} catalog_item_id must be an integer")
            get_tenant(db, CatalogItem, catalog_item_id, doc.company_id)
        validated_lines.append({
            "description": description, "quantity": quantity, "unit_price": unit_price,
            "tax_rate": tax_rate, "discount_percent": discount, "catalog_item_id": catalog_item_id,
        })

    doc.lines.clear()
    db.flush()
    inclusive, reverse = tax_flags(db, doc.company_id)
    subtotal, tax_total, total, line_totals = calculate(
        validated_lines, document_discount, shipping, inclusive, reverse)
    for line, line_total in zip(validated_lines, line_totals):
        doc.lines.append(DocumentLine(
            company_id=doc.company_id, catalog_item_id=line["catalog_item_id"],
            description=line["description"], quantity=line["quantity"],
            unit_price=line["unit_price"], tax_rate=line["tax_rate"],
            discount_percent=line["discount_percent"], line_total=line_total))
    max_amount = Decimal("999999999999.99")
    if max(subtotal, tax_total, total) > max_amount:
        raise HTTPException(422, "Document total exceeds the supported amount")
    doc.subtotal, doc.tax_total, doc.total = subtotal, tax_total, total


def validate_parties(db, company_id, body):
    for field, model in (("customer_id", Customer), ("supplier_id", Supplier)):
        value = body.get(field)
        if value in (None, ""):
            continue
        if isinstance(value, bool):
            raise HTTPException(422, f"{field} must be a positive integer")
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise HTTPException(422, f"{field} must be a positive integer")
        if value <= 0:
            raise HTTPException(422, f"{field} must be a positive integer")
        get_tenant(db, model, value, company_id)
        body[field] = value
    if body.get("customer_id") and body.get("supplier_id"):
        raise HTTPException(422, "A document must reference either a customer or a supplier, not both")


def build_document(db, user, body, source=None):
    doc_type = body.get("doc_type", "invoice")
    if doc_type not in DOC_TYPES:
        raise HTTPException(422, f"doc_type must be one of {DOC_TYPES}")
    company = db.get(Company, user.company_id)
    if doc_type == "invoice":
        check_limit(db, company, "invoices_month")
    source_document_id = source.id if source else body.get("source_document_id")
    source_document = None
    if source_document_id:
        try:
            source_document_id = int(source_document_id)
        except (TypeError, ValueError):
            raise HTTPException(422, "source_document_id must be an integer")
        source_document = get_tenant(db, Document, source_document_id, user.company_id)
    if doc_type in ("credit_note", "debit_note"):
        if not source_document:
            raise HTTPException(422, f"{doc_type} requires a source invoice")
        if source_document.doc_type != "invoice":
            raise HTTPException(422, f"{doc_type} must reference an invoice")
        if source_document.status in ("draft", "cancelled"):
            raise HTTPException(409, "A draft or cancelled invoice cannot be adjusted")
        if body.get("customer_id") not in (None, ""):
            try:
                requested_customer_id = int(body["customer_id"])
            except (TypeError, ValueError):
                raise HTTPException(422, "customer_id must be a positive integer")
            if requested_customer_id != source_document.customer_id:
                raise HTTPException(422, "Credit and debit notes must use the source invoice customer")
        else:
            body["customer_id"] = source_document.customer_id
        if body.get("supplier_id") not in (None, ""):
            try:
                requested_supplier_id = int(body["supplier_id"])
            except (TypeError, ValueError):
                raise HTTPException(422, "supplier_id must be a positive integer")
            if requested_supplier_id != source_document.supplier_id:
                raise HTTPException(422, "Credit and debit notes must use the source invoice supplier")
        else:
            body["supplier_id"] = source_document.supplier_id
        if body.get("currency") not in (None, ""):
            if str(body["currency"]).upper() != source_document.currency:
                raise HTTPException(422, "Credit and debit notes must use the source invoice currency")
        else:
            body["currency"] = source_document.currency
        if body.get("language") in (None, ""):
            body["language"] = source_document.language
    validate_parties(db, user.company_id, body)
    currency = str(body.get("currency") or company.currency or "USD").upper()
    if len(currency) != 3 or not currency.isalpha():
        raise HTTPException(422, "currency must be a three-letter code")
    language = str(body.get("language") or company.language or "en").lower()
    if language not in {"en", "ar", "fr"}:
        raise HTTPException(422, "language must be en, ar, or fr")
    body["currency"], body["language"] = currency, language
    doc = Document(company_id=user.company_id, doc_type=doc_type, status="draft",
                   currency=currency,
                   language=language,
                   public_token=new_token(),
                   source_document_id=source_document_id)
    apply_fields(doc, body, DOC_FIELDS, decimal_fields=("discount_percent", "shipping"),
                 date_fields=("issue_date", "due_date"))
    if not doc.issue_date:
        from datetime import date
        doc.issue_date = date.today()
    db.add(doc); db.flush()
    set_lines(db, doc, body.get("lines") or [])
    return doc


def issue_document(db, user, doc):
    if doc.status == "cancelled":
        raise HTTPException(409, "Cancelled document cannot be issued")
    if doc.status != "draft":
        return doc  # idempotent
    if not doc.lines:
        raise HTTPException(422, "Cannot issue a document with no lines")
    if doc.doc_type == "credit_note":
        source = db.query(Document).filter_by(
            id=doc.source_document_id, company_id=doc.company_id).with_for_update().first()
        if not source or source.doc_type != "invoice" or source.status in ("draft", "cancelled"):
            raise HTTPException(409, "Credit note source invoice is no longer eligible")
        issued_credits = db.query(Document).filter(
            Document.company_id == doc.company_id,
            Document.source_document_id == source.id,
            Document.doc_type == "credit_note",
            Document.status.notin_(("draft", "cancelled")),
            Document.id != doc.id,
        ).all()
        credited_total = sum((D(item.total) for item in issued_credits), D(0))
        if credited_total + D(doc.total) > D(source.total):
            raise HTTPException(422, "Credit notes cannot exceed the source invoice total")
    company = db.get(Company, doc.company_id)
    if not doc.number:
        doc.number = assign_number(db, company, doc)
    doc.status = "issued"
    doc.issued_at = datetime.now(timezone.utc).replace(tzinfo=None)
    if not doc.public_token:
        doc.public_token = new_token()
    audit(db, doc.company_id, user.id if user else None, "document.issue", "documents", doc.id, doc.number)
    return doc


@router.get("/api/documents")
def list_documents(doc_type: str = "", status: str = "", customer_id: int = 0,
                   q: str = "", limit: int = 200, offset: int = 0,
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = db.query(Document).filter_by(company_id=user.company_id)
    if doc_type:
        query = query.filter_by(doc_type=doc_type)
    if customer_id:
        query = query.filter_by(customer_id=customer_id)
    if q:
        query = query.filter(Document.number.ilike(f"%{q}%"))
    rows = paginate(query.order_by(Document.id.desc()), limit, offset)
    out = [document_out(d, include_lines=False) for d in rows]
    if status:
        out = [d for d in out if d["status"] == status]
    return out


@router.post("/api/documents", status_code=201)
async def create_document(request: Request, user: User = Depends(require_write),
                          db: Session = Depends(get_db)):
    body = await request.json()
    doc = build_document(db, user, body)
    audit(db, user.company_id, user.id, "document.create", "documents", doc.id, doc.doc_type)
    db.commit(); db.refresh(doc)
    return document_out(doc)


@router.get("/api/documents/{doc_id}")
def get_document(doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return document_out(get_tenant(db, Document, doc_id, user.company_id))


@router.patch("/api/documents/{doc_id}")
async def patch_document(doc_id: int, request: Request, user: User = Depends(require_write),
                         db: Session = Depends(get_db)):
    doc = get_tenant(db, Document, doc_id, user.company_id)
    body = await request.json()
    if doc.status != "draft":
        # Issued documents are immutable except notes and cancellation.
        allowed = {"notes", "status"}
        if set(body.keys()) - allowed:
            raise HTTPException(409, "Issued document is immutable; use a credit note to correct it")
        if "notes" in body:
            doc.notes = body["notes"]
        if body.get("status") == "cancelled":
            if D(doc.paid_amount) > 0:
                raise HTTPException(409, "Cannot cancel a document with payments; refund first")
            issued_adjustment = db.query(Document.id).filter(
                Document.company_id == user.company_id,
                Document.source_document_id == doc.id,
                Document.doc_type.in_(("credit_note", "debit_note")),
                Document.status.notin_(("draft", "cancelled")),
            ).first()
            if issued_adjustment:
                raise HTTPException(409, "Cannot cancel an invoice with issued credit or debit notes")
            doc.status = "cancelled"
        elif "status" in body and body["status"] != doc.status:
            raise HTTPException(409, "Status changes happen via issue/send/pay actions")
        db.commit(); db.refresh(doc)
        return document_out(doc)
    validate_parties(db, user.company_id, body)
    if body.get("doc_type") and body["doc_type"] not in DOC_TYPES:
        raise HTTPException(422, "Invalid doc_type")
    apply_fields(doc, body, DOC_FIELDS, decimal_fields=("discount_percent", "shipping"),
                 date_fields=("issue_date", "due_date"))
    lines = body.get("lines")
    if lines is None:
        lines = [{"description": ln.description, "quantity": str(ln.quantity),
                  "unit_price": str(ln.unit_price), "tax_rate": str(ln.tax_rate),
                  "discount_percent": str(ln.discount_percent),
                  "catalog_item_id": ln.catalog_item_id} for ln in doc.lines]
    set_lines(db, doc, lines)
    audit(db, user.company_id, user.id, "document.update", "documents", doc.id)
    db.commit(); db.refresh(doc)
    return document_out(doc)


@router.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int, user: User = Depends(require_write), db: Session = Depends(get_db)):
    doc = get_tenant(db, Document, doc_id, user.company_id)
    if doc.status != "draft":
        raise HTTPException(409, "Only draft documents can be deleted; cancel instead")
    audit(db, user.company_id, user.id, "document.delete", "documents", doc.id)
    db.delete(doc); db.commit()
    return {"ok": True}


@router.post("/api/documents/{doc_id}/issue")
def issue(doc_id: int, user: User = Depends(require_write), db: Session = Depends(get_db)):
    doc = get_tenant(db, Document, doc_id, user.company_id)
    issue_document(db, user, doc)
    db.commit(); db.refresh(doc)
    return document_out(doc)


def _copy_body(doc, target_type=None):
    return {"doc_type": target_type or doc.doc_type, "customer_id": doc.customer_id,
            "supplier_id": doc.supplier_id, "currency": doc.currency,
            "language": doc.language, "discount_percent": str(doc.discount_percent),
            "shipping": str(doc.shipping), "notes": doc.notes,
            "lines": [{"description": ln.description, "quantity": str(ln.quantity),
                       "unit_price": str(ln.unit_price), "tax_rate": str(ln.tax_rate),
                       "discount_percent": str(ln.discount_percent),
                       "catalog_item_id": ln.catalog_item_id} for ln in doc.lines]}


@router.post("/api/documents/{doc_id}/duplicate", status_code=201)
def duplicate(doc_id: int, user: User = Depends(require_write), db: Session = Depends(get_db)):
    src = get_tenant(db, Document, doc_id, user.company_id)
    doc = build_document(db, user, _copy_body(src), source=src)
    audit(db, user.company_id, user.id, "document.duplicate", "documents", doc.id, f"from {src.id}")
    db.commit(); db.refresh(doc)
    return document_out(doc)


@router.post("/api/documents/{doc_id}/convert", status_code=201)
async def convert(doc_id: int, request: Request, user: User = Depends(require_write),
                  db: Session = Depends(get_db)):
    src = get_tenant(db, Document, doc_id, user.company_id)
    body = await request.json()
    target = body.get("target_type") or body.get("doc_type")
    if target not in DOC_TYPES:
        raise HTTPException(422, f"target_type must be one of {DOC_TYPES}")
    doc = build_document(db, user, _copy_body(src, target), source=src)
    audit(db, user.company_id, user.id, "document.convert", "documents", doc.id,
          f"{src.doc_type}->{target} from {src.id}")
    db.commit(); db.refresh(doc)
    return document_out(doc)


@router.get("/api/documents/{doc_id}/pdf")
def pdf(doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = get_tenant(db, Document, doc_id, user.company_id)
    data = document_pdf(db.get(Company, doc.company_id), doc)
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{doc.number or "draft"}.pdf"'})


@router.get("/api/documents/{doc_id}/ubl")
def ubl(doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = get_tenant(db, Document, doc_id, user.company_id)
    if doc.doc_type not in ("invoice", "credit_note"):
        raise HTTPException(422, "UBL export currently supports invoices and credit notes only")
    inclusive, reverse = tax_flags(db, doc.company_id)
    source_document = (get_tenant(db, Document, doc.source_document_id, user.company_id)
                       if doc.source_document_id else None)
    data = document_ubl(db.get(Company, doc.company_id), doc, inclusive, reverse, source_document)
    return Response(content=data, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{doc.number or "draft"}.xml"'})


@router.post("/api/documents/{doc_id}/send")
async def send(doc_id: int, request: Request, user: User = Depends(require_write),
               db: Session = Depends(get_db)):
    doc = get_tenant(db, Document, doc_id, user.company_id)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if doc.status == "draft":
        issue_document(db, user, doc)
    if doc.status == "cancelled":
        raise HTTPException(409, "Cannot send a cancelled document")
    company = db.get(Company, doc.company_id)
    recipient = body.get("email") or (doc.customer.email if doc.customer else "")
    if not recipient:
        raise HTTPException(422, "No recipient email (customer has none)")
    subject = body.get("subject") or f"{doc.doc_type.replace('_', ' ').title()} {doc.number} from {company.name}"
    text = body.get("message") or (
        f"Hello,\n\nPlease find {doc.doc_type.replace('_', ' ')} {doc.number} "
        f"for {doc.total} {doc.currency}, due {doc.due_date or '-'}.\n"
        f"View it online with token: {doc.public_token}\n\n{company.name}")
    result, log = send_email(db, doc.company_id, recipient, subject, text, kind="document_send")
    if doc.status == "issued":
        doc.status = "sent"
    audit(db, doc.company_id, user.id, "document.send", "documents", doc.id,
          f"to {recipient} email_sent={result['email_sent']}")
    db.commit(); db.refresh(doc)
    return {"ok": True, "email_sent": result["email_sent"], "email_log_id": log.id,
            "recipient": recipient, "document": document_out(doc)}
