import re
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from xml.etree import ElementTree as ET
from .config import DOC_PREFIXES
from .models import AuditLog, EmailLog, Sequence
from .adapters import get_email_adapter

CENT = Decimal("0.01")


def D(v) -> Decimal:
    if v is None or v == "":
        return Decimal("0")
    return Decimal(str(v))


def money(v) -> Decimal:
    return D(v).quantize(CENT, rounding=ROUND_HALF_UP)


def num(v):
    return float(money(v)) if v is not None else 0.0


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:60] or "company"


def audit(db, company_id, user_id, action, entity="", entity_id=None, detail=""):
    db.add(AuditLog(company_id=company_id, user_id=user_id, action=action,
                    entity=entity, entity_id=entity_id, detail=str(detail)[:500]))


def send_email(db, company_id, recipient, subject, body, kind="general"):
    result = get_email_adapter().send(recipient, subject, body)
    # One-time credentials must never be persisted in application email logs.
    stored_body = "[REDACTED: one-time credential email]" if kind in {"password_reset", "team_invite"} else body
    log = EmailLog(company_id=company_id, recipient=recipient or "", subject=subject,
                   body=stored_body, kind=kind, email_sent=result["email_sent"], error=result.get("error", ""))
    db.add(log)
    db.flush()
    return result, log


def calculate(lines, discount_percent=0, shipping=0, tax_inclusive=False, reverse_charge=False):
    """Returns (subtotal, tax_total, total, [line_totals]).
    subtotal = sum of line amounts after line discounts (ex-tax when inclusive).
    Document discount applies proportionally before tax. Shipping is untaxed."""
    doc_disc = D(discount_percent) / Decimal("100")
    subtotal = Decimal("0")
    tax_total = Decimal("0")
    line_totals = []
    for ln in lines:
        qty, price = D(ln.get("quantity", 1)), D(ln.get("unit_price", 0))
        rate = Decimal("0") if reverse_charge else D(ln.get("tax_rate", 0)) / Decimal("100")
        gross = qty * price * (Decimal("1") - D(ln.get("discount_percent", 0)) / Decimal("100"))
        if tax_inclusive and rate > 0:
            taxable = gross / (Decimal("1") + rate)
            tax = gross - taxable
        else:
            taxable = gross
            tax = taxable * rate
        taxable_after = taxable * (Decimal("1") - doc_disc)
        tax_after = tax * (Decimal("1") - doc_disc)
        subtotal += taxable
        tax_total += tax_after
        line_totals.append(money(taxable_after + tax_after))
    subtotal = money(subtotal)
    tax_total = money(tax_total)
    total = money(subtotal * (Decimal("1") - doc_disc) + tax_total + D(shipping))
    return subtotal, tax_total, total, line_totals


def assign_number(db, company, doc):
    """Allocate a tenant/document-type sequence value under a database row lock."""
    dialect = db.get_bind().dialect.name
    values = {"company_id": company.id, "doc_type": doc.doc_type, "next_value": 1}
    if dialect == "postgresql":
        statement = pg_insert(Sequence).values(**values).on_conflict_do_nothing(
            index_elements=["company_id", "doc_type"])
        db.execute(statement)
    elif dialect == "sqlite":
        statement = sqlite_insert(Sequence).values(**values).on_conflict_do_nothing(
            index_elements=["company_id", "doc_type"])
        db.execute(statement)
    else:
        seq = db.query(Sequence).filter_by(company_id=company.id, doc_type=doc.doc_type).with_for_update().first()
        if not seq:
            seq = Sequence(**values)
            db.add(seq)
            db.flush()

    seq = db.execute(
        select(Sequence).where(
            Sequence.company_id == company.id,
            Sequence.doc_type == doc.doc_type,
        ).with_for_update()
    ).scalar_one()
    value = seq.next_value
    seq.next_value += 1
    db.flush()
    prefix = DOC_PREFIXES.get(doc.doc_type) or company.invoice_prefix or "INV"
    year = (doc.issue_date or date.today()).year
    return f"{prefix}-{year}-{value:04d}"


def effective_status(doc):
    if doc.status in ("issued", "sent", "partially_paid") and doc.due_date \
            and doc.due_date < date.today() and D(doc.total) - D(doc.paid_amount) > 0:
        return "overdue"
    return doc.status


def refresh_payment_status(doc):
    paid, total = D(doc.paid_amount), D(doc.total)
    if doc.status in ("cancelled", "draft"):
        return
    if total > 0 and paid >= total:
        doc.status = "paid"
    elif paid > 0:
        doc.status = "partially_paid"
    elif doc.status in ("paid", "partially_paid"):
        doc.status = "issued"


def add_interval(d: date, interval: str) -> date:
    if interval == "weekly":
        return d + timedelta(days=7)
    months = {"monthly": 1, "quarterly": 3, "annual": 12}.get(interval, 1)
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    # clamp day to month length
    import calendar
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


# ---------------- PDF (minimal, dependency-free, real PDF bytes) ----------------
def _pdf_escape(s):
    return str(s).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(title, lines):
    content = ["BT /F1 18 Tf 50 800 Td (%s) Tj ET" % _pdf_escape(title)]
    y = 765
    for line in lines:
        size = 12 if line.startswith("## ") else 10
        text = line[3:] if line.startswith("## ") else line
        content.append("BT /F1 %d Tf 50 %d Td (%s) Tj ET" % (size, y, _pdf_escape(text)))
        y -= 18 if size == 12 else 15
        if y < 50:
            break
    stream = "\n".join(content).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, obj)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def document_pdf(company, doc):
    lines = [f"## {company.name}", f"Tax ID: {company.tax_id or '-'}",
             f"Document: {doc.number or '(draft)'}  Type: {doc.doc_type}",
             f"Issue date: {doc.issue_date}  Due date: {doc.due_date or '-'}",
             f"Status: {effective_status(doc)}  Currency: {doc.currency}", ""]
    if doc.customer:
        lines += [f"## Billed to: {doc.customer.name}", f"Tax ID: {doc.customer.tax_id or '-'}", ""]
    for ln in doc.lines:
        lines.append(f"{ln.description}  x{ln.quantity} @ {money(ln.unit_price)}"
                     f"  tax {ln.tax_rate}%  = {money(ln.line_total)}")
    lines += ["", f"Subtotal: {money(doc.subtotal)} {doc.currency}",
              f"Tax: {money(doc.tax_total)} {doc.currency}",
              f"Shipping: {money(doc.shipping)} {doc.currency}",
              f"## Total: {money(doc.total)} {doc.currency}",
              f"Paid: {money(doc.paid_amount)}  Balance due: {money(D(doc.total)-D(doc.paid_amount))}"]
    if doc.notes:
        lines += ["", f"Notes: {doc.notes}"]
    return make_pdf(f"{doc.doc_type.replace('_', ' ').title()} {doc.number or ''}", lines)


# ---------------- UBL 2.1 XML ----------------
def document_ubl(company, doc):
    NS = {"cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
          "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"}
    for prefix, uri in NS.items():
        ET.register_namespace(prefix, uri)
    root_tag = "CreditNote" if doc.doc_type == "credit_note" else "Invoice"
    root_ns = f"urn:oasis:names:specification:ubl:schema:xsd:{root_tag}-2"
    ET.register_namespace("", root_ns)
    root = ET.Element(f"{{{root_ns}}}{root_tag}")

    def el(parent, tag, text=None, **attrs):
        prefix, name = tag.split(":")
        e = ET.SubElement(parent, f"{{{NS[prefix]}}}{name}", attrs)
        if text is not None:
            e.text = str(text)
        return e

    el(root, "cbc:UBLVersionID", "2.1")
    el(root, "cbc:ID", doc.number or f"DRAFT-{doc.id}")
    el(root, "cbc:IssueDate", doc.issue_date.isoformat() if doc.issue_date else date.today().isoformat())
    if doc.due_date:
        el(root, "cbc:DueDate", doc.due_date.isoformat())
    el(root, "cbc:DocumentCurrencyCode", doc.currency)
    for party_tag, name, tax_id in (
            ("cac:AccountingSupplierParty", company.name, company.tax_id),
            ("cac:AccountingCustomerParty",
             doc.customer.name if doc.customer else "", doc.customer.tax_id if doc.customer else "")):
        party = el(el(root, party_tag), "cac:Party")
        el(el(party, "cac:PartyName"), "cbc:Name", name)
        if tax_id:
            scheme = el(el(party, "cac:PartyTaxScheme"), "cac:TaxScheme")
            el(scheme, "cbc:ID", "VAT")
            # CompanyID must precede TaxScheme in strict UBL; keep simple & well-formed.
    tax_total = el(root, "cac:TaxTotal")
    el(tax_total, "cbc:TaxAmount", f"{money(doc.tax_total):.2f}", currencyID=doc.currency)
    monetary = el(root, "cac:LegalMonetaryTotal")
    el(monetary, "cbc:LineExtensionAmount", f"{money(doc.subtotal):.2f}", currencyID=doc.currency)
    el(monetary, "cbc:TaxExclusiveAmount", f"{money(doc.subtotal):.2f}", currencyID=doc.currency)
    el(monetary, "cbc:TaxInclusiveAmount", f"{money(doc.total):.2f}", currencyID=doc.currency)
    el(monetary, "cbc:PayableAmount",
       f"{money(D(doc.total) - D(doc.paid_amount)):.2f}", currencyID=doc.currency)
    line_tag = "cac:CreditNoteLine" if doc.doc_type == "credit_note" else "cac:InvoiceLine"
    qty_tag = "cbc:CreditedQuantity" if doc.doc_type == "credit_note" else "cbc:InvoicedQuantity"
    for i, ln in enumerate(doc.lines, 1):
        line = el(root, line_tag)
        el(line, "cbc:ID", i)
        el(line, qty_tag, str(ln.quantity))
        el(line, "cbc:LineExtensionAmount", f"{money(ln.line_total):.2f}", currencyID=doc.currency)
        item = el(line, "cac:Item")
        el(item, "cbc:Name", ln.description or "Item")
        price = el(line, "cac:Price")
        el(price, "cbc:PriceAmount", f"{money(ln.unit_price):.2f}", currencyID=doc.currency)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
