from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from ..adapters import PaymentAdapter
from ..config import DOC_TYPES
from ..db import get_db
from ..deps import block_sales, current_user, require_write
from ..helpers import apply_fields, get_tenant, paginate, parse_date
from ..models import (Company, Customer, Document, Payment, Purchase, Recurring,
                      ReminderLog, ReminderSettings, Supplier, User, PurchasePayment)
from ..serializers import document_out, payment_out, purchase_out, purchase_payment_out
from ..services import D, add_interval, audit, money, refresh_payment_status, send_email, company_today
from .documents import build_document, issue_document, set_lines, validate_parties

router = APIRouter(tags=["finance"])
PURCHASE_FIELDS = ["supplier_id", "number", "date", "due_date", "amount", "tax_amount",
                   "currency", "category", "notes"]


def sales_write(user: User = Depends(require_write)):
    if user.role == "sales":
        raise HTTPException(403, "Sales role has no access to purchases")
    return user


def validate_purchase_payload(db, company_id, body, current=None):
    if "supplier_id" in body and body["supplier_id"] not in (None, ""):
        value = body["supplier_id"]
        if isinstance(value, bool):
            raise HTTPException(422, "supplier_id must be a positive integer")
        try:
            supplier_id = int(value)
        except (TypeError, ValueError):
            raise HTTPException(422, "supplier_id must be a positive integer")
        if supplier_id <= 0:
            raise HTTPException(422, "supplier_id must be a positive integer")
        get_tenant(db, Supplier, supplier_id, company_id)
        body["supplier_id"] = supplier_id
    elif "supplier_id" in body:
        body["supplier_id"] = None

    values = {}
    for field in ("amount", "tax_amount"):
        raw = body.get(field, getattr(current, field, 0) if current else 0)
        try:
            value = D(raw)
        except (InvalidOperation, ValueError, TypeError):
            raise HTTPException(422, f"{field} must be a valid number")
        if not value.is_finite() or value < 0 or value > Decimal("999999999999.99"):
            raise HTTPException(422, f"{field} must be a finite non-negative supported amount")
        values[field] = value
    if values["amount"] + values["tax_amount"] > Decimal("999999999999.99"):
        raise HTTPException(422, "Purchase total exceeds the supported amount")
    if current and values["amount"] + values["tax_amount"] < D(current.paid_amount):
        raise HTTPException(409, "Purchase total cannot be lower than payments already recorded")
    return values


# ---------------- Purchases / expenses ----------------
@router.get("/api/purchases")
def list_purchases(status: str = "", category: str = "", limit: int = 200, offset: int = 0,
                   user: User = Depends(block_sales), db: Session = Depends(get_db)):
    q = db.query(Purchase).filter_by(company_id=user.company_id)
    if status:
        q = q.filter_by(status=status)
    if category:
        q = q.filter_by(category=category)
    return [purchase_out(p) for p in paginate(q.order_by(Purchase.id.desc()), limit, offset)]


@router.post("/api/purchases", status_code=201)
async def create_purchase(request: Request, user: User = Depends(sales_write),
                          db: Session = Depends(get_db)):
    body = await request.json()
    amounts = validate_purchase_payload(db, user.company_id, body)
    p = Purchase(company_id=user.company_id,
                 currency=body.get("currency") or db.get(Company, user.company_id).currency)
    body.update({field: str(value) for field, value in amounts.items()})
    apply_fields(p, body, PURCHASE_FIELDS, decimal_fields=("amount", "tax_amount"),
                 date_fields=("date", "due_date"))
    if not p.date:
        p.date = company_today(db.get(Company, user.company_id))
    db.add(p); db.flush()
    audit(db, user.company_id, user.id, "purchase.create", "purchases", p.id)
    db.commit(); db.refresh(p)
    return purchase_out(p)


@router.get("/api/purchases/{pid}")
def get_purchase(pid: int, user: User = Depends(block_sales), db: Session = Depends(get_db)):
    return purchase_out(get_tenant(db, Purchase, pid, user.company_id))


@router.patch("/api/purchases/{pid}")
async def patch_purchase(pid: int, request: Request, user: User = Depends(sales_write),
                         db: Session = Depends(get_db)):
    p = db.query(Purchase).filter_by(id=pid, company_id=user.company_id).with_for_update().first()
    if not p:
        raise HTTPException(404, "Not found")
    body = await request.json()
    financial_fields = {"supplier_id", "number", "date", "amount", "tax_amount", "currency"}
    has_payment_history = db.query(PurchasePayment.id).filter_by(
        company_id=user.company_id, purchase_id=p.id).first() is not None
    if has_payment_history and financial_fields.intersection(body):
        raise HTTPException(409, "Financial purchase details are locked after a payment; update notes or due date only")
    amounts = validate_purchase_payload(db, user.company_id, body, current=p)
    body.update({field: str(value) for field, value in amounts.items()})
    apply_fields(p, body, PURCHASE_FIELDS, decimal_fields=("amount", "tax_amount"),
                 date_fields=("date", "due_date"))
    db.commit(); db.refresh(p)
    return purchase_out(p)


@router.delete("/api/purchases/{pid}")
def delete_purchase(pid: int, user: User = Depends(sales_write), db: Session = Depends(get_db)):
    p = db.query(Purchase).filter_by(id=pid, company_id=user.company_id).with_for_update().first()
    if not p:
        raise HTTPException(404, "Not found")
    if db.query(PurchasePayment.id).filter_by(
            company_id=user.company_id, purchase_id=p.id).first():
        raise HTTPException(409, "A purchase with payment history cannot be deleted")
    db.delete(p); db.commit()
    return {"ok": True}


@router.post("/api/purchases/{pid}/pay")
async def pay_purchase(pid: int, request: Request, user: User = Depends(sales_write),
                       db: Session = Depends(get_db)):
    p = db.query(Purchase).filter_by(id=pid, company_id=user.company_id).with_for_update().first()
    if not p:
        raise HTTPException(404, "Not found")
    try:
        body = await request.json()
    except Exception:
        body = {}
    total = D(p.amount) + D(p.tax_amount)
    try:
        amount = D(body["amount"]) if body.get("amount") is not None else total - D(p.paid_amount)
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(422, "amount must be a valid positive number")
    if not amount.is_finite() or amount <= 0:
        raise HTTPException(422, "amount must be a valid positive number")
    if D(p.paid_amount) + amount > total:
        raise HTTPException(422, "Payment exceeds purchase balance")
    method = str(body.get("method") or "bank_transfer")
    if method not in {"cash", "bank_transfer", "card", "other"}:
        raise HTTPException(422, "method must be cash|bank_transfer|card|other")
    payment = PurchasePayment(
        company_id=user.company_id, purchase_id=p.id, amount=money(amount),
        method=method,
        date=parse_date(body.get("date"), company_today(db.get(Company, user.company_id))),
        reference=str(body.get("reference") or "")[:255],
        notes=str(body.get("notes") or ""),
    )
    db.add(payment)
    db.flush()
    p.paid_amount = money(D(p.paid_amount) + amount)
    p.status = "paid" if p.paid_amount >= total else "partially_paid"
    audit(db, user.company_id, user.id, "purchase.payment.create", "purchase_payments",
          payment.id, f"purchase {p.id} amount {amount}")
    db.commit(); db.refresh(p); db.refresh(payment)
    return {**purchase_out(p), "payment": purchase_payment_out(payment)}


@router.get("/api/purchases/{pid}/payments")
def list_purchase_payments(pid: int, user: User = Depends(block_sales),
                            db: Session = Depends(get_db)):
    purchase = get_tenant(db, Purchase, pid, user.company_id)
    rows = (db.query(PurchasePayment).filter_by(
        company_id=user.company_id, purchase_id=purchase.id)
        .order_by(PurchasePayment.id.desc()).all())
    return [purchase_payment_out(payment) for payment in rows]


@router.post("/api/purchases/{pid}/payments/{payment_id}/refund")
def refund_purchase_payment(pid: int, payment_id: int,
                            user: User = Depends(sales_write), db: Session = Depends(get_db)):
    purchase = db.query(Purchase).filter_by(
        id=pid, company_id=user.company_id).with_for_update().first()
    if not purchase:
        raise HTTPException(404, "Not found")
    payment = db.query(PurchasePayment).filter_by(
        id=payment_id, purchase_id=purchase.id, company_id=user.company_id
    ).with_for_update().first()
    if not payment:
        raise HTTPException(404, "Payment not found")
    if payment.status == "refunded":
        raise HTTPException(409, "Payment already refunded")
    payment.status = "refunded"
    purchase.paid_amount = money(max(D(purchase.paid_amount) - D(payment.amount), D(0)))
    total = D(purchase.amount) + D(purchase.tax_amount)
    purchase.status = ("paid" if purchase.paid_amount >= total else
                       "partially_paid" if purchase.paid_amount > 0 else "unpaid")
    audit(db, user.company_id, user.id, "purchase.payment.refund", "purchases",
          purchase.id, f"payment {payment.id} amount {payment.amount}")
    db.commit(); db.refresh(purchase); db.refresh(payment)
    return {**purchase_out(purchase), "payment": purchase_payment_out(payment)}


# ---------------- Payments ----------------
@router.post("/api/credit-notes/{doc_id}/refund")
async def refund_credit_note(doc_id: int, request: Request,
                             user: User = Depends(sales_write), db: Session = Depends(get_db)):
    doc = db.query(Document).filter(
        Document.id == doc_id, Document.company_id == user.company_id
    ).with_for_update().first()
    if not doc:
        raise HTTPException(404, "Not found")
    if doc.doc_type != "credit_note" or not doc.customer_id or doc.supplier_id:
        raise HTTPException(409, "This refund endpoint is only for customer credit notes")
    if doc.status in ("draft", "cancelled", "refunded"):
        raise HTTPException(409, f"Cannot refund a {doc.status} credit note")
    source = db.query(Document).filter(
        Document.id == doc.source_document_id, Document.company_id == user.company_id
    ).with_for_update().first()
    if not source or source.doc_type != "invoice" or source.status in ("draft", "cancelled"):
        raise HTTPException(409, "The source invoice is no longer eligible for a refund")
    body = await request.json()
    remaining_credit = D(doc.total) - D(doc.paid_amount)
    try:
        amount = D(body.get("amount")) if body.get("amount") is not None else remaining_credit
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(422, "amount must be a valid positive number")
    if not amount.is_finite() or amount <= 0:
        raise HTTPException(422, "amount must be a valid positive number")
    if amount > remaining_credit:
        raise HTTPException(422, "Refund exceeds the remaining credit note balance")
    credit_note_ids = [row[0] for row in db.query(Document.id).filter(
        Document.company_id == user.company_id,
        Document.source_document_id == source.id,
        Document.doc_type == "credit_note",
    ).all()]
    previous_refunds = db.query(Payment).filter(
        Payment.company_id == user.company_id,
        Payment.document_id.in_(credit_note_ids),
        Payment.status == "refunded",
    ).all() if credit_note_ids else []
    refunded_total = sum((D(payment.amount) for payment in previous_refunds), D(0))
    available_refund = max(D(source.paid_amount) - refunded_total, D(0))
    if amount > available_refund:
        raise HTTPException(409, "Refund cannot exceed payments received against the source invoice")
    method = str(body.get("method") or "bank_transfer")
    if method not in {"cash", "bank_transfer", "card", "other"}:
        raise HTTPException(422, "method must be cash|bank_transfer|card|other")
    reference = str(body.get("reference") or "")
    if len(reference) > 255:
        raise HTTPException(422, "reference must be 255 characters or fewer")
    payment = Payment(
        company_id=user.company_id, document_id=doc.id, amount=money(amount),
        method=method, date=parse_date(body.get("date"), company_today(db.get(Company, user.company_id))),
        reference=reference, notes=str(body.get("notes") or ""), status="refunded",
    )
    db.add(payment)
    db.flush()
    doc.paid_amount = money(D(doc.paid_amount) + amount)
    doc.status = "refunded" if doc.paid_amount >= D(doc.total) else "partially_refunded"
    audit(db, user.company_id, user.id, "credit_note.refund", "payments", payment.id,
          f"credit note {doc.id} source invoice {source.id} amount {amount}")
    db.commit(); db.refresh(doc); db.refresh(payment)
    return {"document": document_out(doc), "payment": payment_out(payment)}


@router.get("/api/payments")
def list_payments(document_id: int = 0, limit: int = 200, offset: int = 0,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(Payment).filter_by(company_id=user.company_id)
    if document_id:
        q = q.filter_by(document_id=document_id)
    return [payment_out(p) for p in paginate(q.order_by(Payment.id.desc()), limit, offset)]


@router.post("/api/payments", status_code=201)
async def create_payment(request: Request, user: User = Depends(require_write),
                         db: Session = Depends(get_db)):
    body = await request.json()
    if not body.get("document_id"):
        raise HTTPException(422, "document_id is required")
    doc = db.query(Document).filter(
        Document.id == body["document_id"],
        Document.company_id == user.company_id,
    ).with_for_update().first()
    if not doc:
        raise HTTPException(404, "Not found")
    if doc.status in ("draft", "cancelled"):
        raise HTTPException(409, f"Cannot pay a {doc.status} document; issue it first")
    if doc.doc_type not in ("invoice", "debit_note"):
        raise HTTPException(409, "Only invoices and debit notes can receive customer payments")
    if doc.supplier_id and not doc.customer_id:
        raise HTTPException(409, "Supplier invoices are settled through the purchasing workflow")
    try:
        amount = D(body.get("amount"))
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(422, "amount must be a valid positive number")
    if not amount.is_finite() or amount <= 0:
        raise HTTPException(422, "amount must be positive")
    balance = D(doc.total) - D(doc.paid_amount)
    if amount > balance:
        raise HTTPException(422, f"Payment {amount} exceeds balance due {money(balance)}")
    method = str(body.get("method") or "bank_transfer")
    if method not in {"cash", "bank_transfer", "card", "other"}:
        raise HTTPException(422, "method must be cash|bank_transfer|card|other")
    reference = str(body.get("reference") or "")
    if len(reference) > 255:
        raise HTTPException(422, "reference must be 255 characters or fewer")
    payment = Payment(company_id=user.company_id, document_id=doc.id, amount=money(amount),
                      method=method, date=parse_date(body.get("date"), company_today(db.get(Company, user.company_id))),
                      reference=reference, notes=str(body.get("notes") or ""))
    db.add(payment)
    db.flush()
    doc.paid_amount = money(D(doc.paid_amount) + amount)
    refresh_payment_status(doc)
    # Honest sandbox gateway record; manual payments are recorded, not charged.
    gateway = PaymentAdapter().charge(str(amount), doc.currency, payment.reference)
    audit(db, user.company_id, user.id, "payment.create", "payments", payment.id,
          f"doc {doc.id} amount {amount} gateway={gateway['status']}")
    db.commit(); db.refresh(payment); db.refresh(doc)
    return {**payment_out(payment), "document": document_out(doc, include_lines=False)}


@router.post("/api/payments/{pid}/refund")
def refund_payment(pid: int, user: User = Depends(require_write), db: Session = Depends(get_db)):
    payment = db.query(Payment).filter(
        Payment.id == pid,
        Payment.company_id == user.company_id,
    ).with_for_update().first()
    if not payment:
        raise HTTPException(404, "Not found")
    if payment.status == "refunded":
        raise HTTPException(409, "Payment already refunded")
    doc = db.query(Document).filter(
        Document.id == payment.document_id,
        Document.company_id == user.company_id,
    ).with_for_update().first()
    payment.status = "refunded"
    if doc:
        doc.paid_amount = money(max(D(doc.paid_amount) - D(payment.amount), D(0)))
        refresh_payment_status(doc)
    audit(db, user.company_id, user.id, "payment.refund", "payments", payment.id)
    db.commit(); db.refresh(payment)
    return {**payment_out(payment),
            "document": document_out(doc, include_lines=False) if doc else None}


# ---------------- Reminders ----------------
DEFAULT_TEMPLATES = {"ar": "تذكير: الفاتورة {number} بمبلغ {amount} تستحق في {due_date}",
                     "en": "Reminder: invoice {number} for {amount} is due on {due_date}",
                     "fr": "Rappel : la facture {number} de {amount} est due le {due_date}"}


def get_settings(db, company_id):
    s = db.query(ReminderSettings).filter_by(company_id=company_id).first()
    if not s:
        s = ReminderSettings(company_id=company_id, enabled=False, offsets_days=[-3, 0, 7, 14],
                             channel="email", max_reminders=3, templates=dict(DEFAULT_TEMPLATES))
        db.add(s); db.flush()
    return s


def settings_out(s):
    return {"enabled": bool(s.enabled), "offsets_days": s.offsets_days or [],
            "channel": s.channel, "max_reminders": s.max_reminders,
            "templates": s.templates or {}}


@router.get("/api/reminders/settings")
def reminder_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = get_settings(db, user.company_id)
    db.commit()
    return settings_out(s)


@router.put("/api/reminders/settings")
async def put_reminder_settings(request: Request, user: User = Depends(require_write),
                                db: Session = Depends(get_db)):
    body = await request.json()
    s = get_settings(db, user.company_id)
    if "enabled" in body:
        if not isinstance(body["enabled"], bool):
            raise HTTPException(422, "enabled must be a boolean")
        s.enabled = body["enabled"]
    if "offsets_days" in body:
        raw_offsets = body["offsets_days"]
        if not isinstance(raw_offsets, list) or len(raw_offsets) > 20:
            raise HTTPException(422, "offsets_days must be an array of at most 20 integers")
        offsets = []
        for raw_offset in raw_offsets:
            if isinstance(raw_offset, bool) or (
                    isinstance(raw_offset, float) and not raw_offset.is_integer()):
                raise HTTPException(422, "Each reminder offset must be an integer")
            try:
                offset = int(raw_offset)
            except (TypeError, ValueError):
                raise HTTPException(422, "Each reminder offset must be an integer")
            if offset < -365 or offset > 365:
                raise HTTPException(422, "Reminder offsets must be between -365 and 365 days")
            offsets.append(offset)
        s.offsets_days = sorted(set(offsets))
    if "channel" in body:
        if body["channel"] != "email":
            raise HTTPException(422, "channel must be email until additional delivery adapters are configured")
        s.channel = body["channel"]
    if "max_reminders" in body:
        raw_limit = body["max_reminders"]
        if isinstance(raw_limit, bool) or (
                isinstance(raw_limit, float) and not raw_limit.is_integer()):
            raise HTTPException(422, "max_reminders must be an integer between 0 and 20")
        try:
            max_reminders = int(raw_limit)
        except (TypeError, ValueError):
            raise HTTPException(422, "max_reminders must be an integer between 0 and 20")
        if max_reminders < 0 or max_reminders > 20:
            raise HTTPException(422, "max_reminders must be an integer between 0 and 20")
        s.max_reminders = max_reminders
    if "templates" in body:
        s.templates = body["templates"]
    db.commit(); db.refresh(s)
    return settings_out(s)


def log_out(log):
    return {"id": log.id, "document_id": log.document_id, "offset_days": log.offset_days,
            "channel": log.channel, "recipient": log.recipient, "message": log.message,
            "status": log.status, "email_sent": bool(log.email_sent),
            "created_at": log.created_at.isoformat() if log.created_at else None}


@router.get("/api/reminders/logs")
def reminder_logs(limit: int = 200, offset: int = 0, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    q = db.query(ReminderLog).filter_by(company_id=user.company_id)
    return [log_out(l) for l in paginate(q.order_by(ReminderLog.id.desc()), limit, offset)]


def render_template(template, company, doc):
    return template.format(number=doc.number or doc.id,
                           amount=f"{money(D(doc.total)-D(doc.paid_amount))} {doc.currency}",
                           due_date=doc.due_date or "-", company=company.name,
                           customer=doc.customer.name if doc.customer else "")


def create_reminder(db, company, doc, offset, settings):
    # Serialize retries so concurrent workers cannot send the same failed reminder twice.
    existing = (db.query(ReminderLog).filter_by(
        company_id=company.id, document_id=doc.id,
        offset_days=offset, channel=settings.channel)
        .with_for_update().first())
    if int(settings.max_reminders or 0) <= 0:
        return existing, False
    lang = doc.language if doc.language in (settings.templates or {}) else "en"
    template = (settings.templates or {}).get(lang) or DEFAULT_TEMPLATES["en"]
    try:
        message = render_template(template, company, doc)
    except (KeyError, IndexError):
        message = template
    recipient = doc.customer.email if doc.customer else ""
    if existing:
        # Retry an undelivered email at most once per 24 hours after SMTP is restored.
        retry_after = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=24)
        if (settings.channel == "email" and recipient and not existing.email_sent
                and existing.created_at and existing.created_at <= retry_after):
            result, _ = send_email(db, company.id, recipient,
                                   f"Payment reminder: {doc.number}", message, kind="reminder")
            existing.recipient = recipient
            existing.message = message
            existing.email_sent = bool(result["email_sent"])
            existing.status = "sent" if existing.email_sent else "failed"
            existing.created_at = datetime.now(timezone.utc).replace(tzinfo=None)
            return existing, True
        return existing, False
    sent_count = db.query(ReminderLog.id).filter_by(
        company_id=company.id, document_id=doc.id, channel=settings.channel).count()
    if sent_count >= int(settings.max_reminders or 0):
        return None, False
    # Reserve the unique reminder record before performing the external SMTP side effect.
    # The database unique constraint serializes competing workers/manual requests.
    log = ReminderLog(company_id=company.id, document_id=doc.id, offset_days=offset,
                      channel=settings.channel, recipient=recipient, message=message,
                      status="logged", email_sent=False)
    db.add(log)
    db.flush()
    if settings.channel == "email" and recipient:
        result, _ = send_email(db, company.id, recipient,
                               f"Payment reminder: {doc.number}", message, kind="reminder")
        log.email_sent = bool(result["email_sent"])
        log.status = "sent" if log.email_sent else "failed"
    return log, True


def process_due_reminders(db, user, today=None):
    today = today or company_today(db.get(Company, user.company_id))
    company = db.get(Company, user.company_id)
    settings = get_settings(db, user.company_id)
    created = []
    if settings.enabled and company:
        docs = db.query(Document).filter(
            Document.company_id == user.company_id, Document.doc_type == "invoice",
            Document.status.in_(["issued", "sent", "partially_paid"])).all()
        for doc in docs:
            if not doc.due_date or D(doc.total) - D(doc.paid_amount) <= 0:
                continue
            # If several reminder dates were missed while the worker was offline,
            # send only the most recent eligible reminder instead of a burst.
            eligible = [int(offset) for offset in (settings.offsets_days or [])
                        if doc.due_date + timedelta(days=int(offset)) <= today]
            if eligible:
                offset = max(eligible)
                log, was_created = create_reminder(db, company, doc, offset, settings)
                if was_created:
                    created.append(log_out(log))
    audit(db, user.company_id, user.id, "reminders.run", "reminders", None,
          f"created {len(created)}")
    return created


@router.post("/api/reminders/run")
def run_reminders(user: User = Depends(require_write), db: Session = Depends(get_db)):
    created = process_due_reminders(db, user)
    db.commit()
    return {"ok": True, "created": len(created), "logs": created}


@router.post("/api/documents/{doc_id}/remind")
def remind(doc_id: int, user: User = Depends(require_write), db: Session = Depends(get_db)):
    doc = get_tenant(db, Document, doc_id, user.company_id)
    if doc.status in ("draft", "cancelled", "paid"):
        raise HTTPException(409, f"Cannot remind for a {doc.status} document")
    company = db.get(Company, user.company_id)
    settings = get_settings(db, user.company_id)
    offset = (company_today(db.get(Company, user.company_id)) - doc.due_date).days if doc.due_date else 0
    # Manual reminders use a distinct offset bucket per day so repeats dedupe same-day.
    log, created = create_reminder(db, company, doc, offset, settings)
    db.commit()
    if not log:
        return {"ok": True, "created": False, "email_sent": False,
                "reason": "max_reminders_reached", "log": None}
    return {"ok": True, "created": created, "email_sent": bool(log.email_sent), "log": log_out(log)}


# ---------------- Recurring ----------------
RECURRING_FIELDS = ["customer_id", "name", "doc_type", "interval", "next_date", "active",
                    "auto_issue", "currency", "language", "lines", "discount_percent",
                    "shipping", "notes", "due_days"]


def validate_recurring_payload(db, user, body):
    if body.get("interval", "monthly") not in ("weekly", "monthly", "quarterly", "annual"):
        raise HTTPException(422, "interval must be weekly|monthly|quarterly|annual")
    if body.get("doc_type", "invoice") != "invoice":
        raise HTTPException(422, "Recurring schedules can only generate invoices")
    company = db.get(Company, user.company_id)
    name = body.get("name") or ""
    if not isinstance(name, str) or len(name) > 255:
        raise HTTPException(422, "name must be 255 characters or fewer")
    body["name"] = name.strip()
    currency = str(body.get("currency") or company.currency or "USD").upper()
    if len(currency) != 3 or not currency.isalpha():
        raise HTTPException(422, "currency must be a three-letter code")
    language = str(body.get("language") or company.language or "en").lower()
    if language not in {"en", "ar", "fr"}:
        raise HTTPException(422, "language must be en, ar, or fr")
    body["currency"], body["language"] = currency, language
    for field in ("active", "auto_issue"):
        if field in body and not isinstance(body[field], bool):
            raise HTTPException(422, f"{field} must be a boolean")
    due_days = body.get("due_days", 30)
    if isinstance(due_days, bool):
        raise HTTPException(422, "due_days must be an integer between 0 and 3650")
    try:
        due_days = int(due_days)
    except (TypeError, ValueError):
        raise HTTPException(422, "due_days must be an integer between 0 and 3650")
    if due_days < 0 or due_days > 3650:
        raise HTTPException(422, "due_days must be an integer between 0 and 3650")
    if "next_date" in body and body["next_date"] not in (None, ""):
        parse_date(body["next_date"])
    validate_parties(db, user.company_id, body)
    lines = body.get("lines")
    if not isinstance(lines, list) or not lines:
        raise HTTPException(422, "A recurring schedule must contain at least one invoice line")
    probe = Document(company_id=user.company_id)
    probe.discount_percent = body.get("discount_percent", 0)
    probe.shipping = body.get("shipping", 0)
    set_lines(db, probe, lines)
    return due_days


def recurring_out(r):
    return {"id": r.id, "company_id": r.company_id, "customer_id": r.customer_id,
            "name": r.name, "doc_type": r.doc_type, "interval": r.interval,
            "next_date": r.next_date.isoformat() if r.next_date else None,
            "anchor_day": r.anchor_day, "anchor_is_month_end": bool(r.anchor_is_month_end),
            "active": bool(r.active), "auto_issue": bool(r.auto_issue),
            "currency": r.currency, "language": r.language, "lines": r.lines or [],
            "discount_percent": float(D(r.discount_percent)), "shipping": float(D(r.shipping)),
            "notes": r.notes, "due_days": r.due_days,
            "last_document_id": r.last_document_id,
            "last_run_date": r.last_run_date.isoformat() if r.last_run_date else None}


@router.get("/api/recurring")
def list_recurring(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Recurring).filter_by(company_id=user.company_id).order_by(Recurring.id.desc()).all()
    return [recurring_out(r) for r in rows]


@router.post("/api/recurring", status_code=201)
async def create_recurring(request: Request, user: User = Depends(require_write),
                           db: Session = Depends(get_db)):
    body = await request.json()
    due_days = validate_recurring_payload(db, user, body)
    body["due_days"] = due_days
    r = Recurring(company_id=user.company_id,
                  currency=body.get("currency") or db.get(Company, user.company_id).currency)
    apply_fields(r, body, RECURRING_FIELDS, decimal_fields=("discount_percent", "shipping"),
                 date_fields=("next_date",))
    if not r.next_date:
        r.next_date = company_today(db.get(Company, user.company_id))
    import calendar
    r.anchor_day = r.next_date.day
    r.anchor_is_month_end = r.next_date.day == calendar.monthrange(r.next_date.year, r.next_date.month)[1]
    db.add(r); db.flush()
    audit(db, user.company_id, user.id, "recurring.create", "recurring", r.id)
    db.commit(); db.refresh(r)
    return recurring_out(r)


@router.get("/api/recurring/{rid}")
def get_recurring(rid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return recurring_out(get_tenant(db, Recurring, rid, user.company_id))


@router.patch("/api/recurring/{rid}")
async def patch_recurring(rid: int, request: Request, user: User = Depends(require_write),
                          db: Session = Depends(get_db)):
    r = get_tenant(db, Recurring, rid, user.company_id)
    body = await request.json()
    candidate = {field: getattr(r, field) for field in RECURRING_FIELDS}
    candidate.update(body)
    candidate["lines"] = candidate.get("lines") or []
    candidate["discount_percent"] = candidate.get("discount_percent") or 0
    candidate["shipping"] = candidate.get("shipping") or 0
    candidate["due_days"] = validate_recurring_payload(db, user, candidate)
    body["due_days"] = candidate["due_days"]
    if "customer_id" in body:
        body["customer_id"] = candidate["customer_id"]
    apply_fields(r, body, RECURRING_FIELDS, decimal_fields=("discount_percent", "shipping"),
                 date_fields=("next_date",))
    if "next_date" in body and r.next_date:
        import calendar
        r.anchor_day = r.next_date.day
        r.anchor_is_month_end = r.next_date.day == calendar.monthrange(r.next_date.year, r.next_date.month)[1]
    db.commit(); db.refresh(r)
    return recurring_out(r)


@router.delete("/api/recurring/{rid}")
def delete_recurring(rid: int, user: User = Depends(require_write), db: Session = Depends(get_db)):
    r = get_tenant(db, Recurring, rid, user.company_id)
    db.delete(r); db.commit()
    return {"ok": True}


def generate_recurring_document(db, user, r, today=None):
    today = today or company_today(db.get(Company, user.company_id))
    if not r.active:
        raise HTTPException(409, "Recurring schedule is inactive")
    # Idempotent retry: return the already-generated period when the schedule advanced.
    if r.last_document_id and r.next_date and r.next_date > today \
            and r.last_generated_for and r.last_generated_for <= today:
        existing = db.query(Document).filter_by(
            id=r.last_document_id, company_id=user.company_id).first()
        if existing:
            return existing, False
    scheduled_for = r.next_date or today
    if scheduled_for > today:
        return None, False
    body = {"doc_type": r.doc_type or "invoice", "customer_id": r.customer_id,
            "issue_date": scheduled_for.isoformat(),
            "due_date": (scheduled_for + timedelta(days=r.due_days or 30)).isoformat(),
            "currency": r.currency, "language": r.language, "lines": r.lines or [],
            "discount_percent": str(r.discount_percent), "shipping": str(r.shipping),
            "notes": r.notes}
    doc = build_document(db, user, body)
    doc.recurring_id = r.id
    doc.recurring_period = scheduled_for
    if r.auto_issue:
        issue_document(db, user, doc)
    r.last_document_id = doc.id
    r.last_run_date = today
    r.last_generated_for = scheduled_for
    r.next_date = add_interval(scheduled_for, r.interval, r.anchor_day, r.anchor_is_month_end)
    audit(db, user.company_id, user.id, "recurring.run", "recurring", r.id, f"doc {doc.id}")
    return doc, True


@router.post("/api/recurring/{rid}/run", status_code=201)
def run_recurring(rid: int, user: User = Depends(require_write), db: Session = Depends(get_db)):
    # Serialize concurrent scheduler/manual requests for the same schedule.
    r = db.query(Recurring).filter_by(id=rid, company_id=user.company_id).with_for_update().first()
    if not r:
        raise HTTPException(404, "Not found")
    doc, created = generate_recurring_document(db, user, r)
    if not doc:
        raise HTTPException(409, "Recurring schedule is not due yet")
    db.commit(); db.refresh(doc); db.refresh(r)
    return {"created": created, "document": document_out(doc), "recurring": recurring_out(r)}
