import re
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from decimal import Decimal, ROUND_HALF_UP
from threading import Lock
from xml.etree import ElementTree as ET
from .config import DOC_PREFIXES
from .models import AuditLog, EmailLog, Sequence
from .adapters import get_email_adapter

CENT = Decimal("0.01")
_PDF_FONT_LOCK = Lock()


def local_today(timezone_name, now=None):
    """Return the calendar date at an IANA timezone for a UTC-aware instant."""
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    try:
        zone = ZoneInfo(str(timezone_name or "UTC"))
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        zone = timezone.utc
    return instant.astimezone(zone).date()


def company_today(company, now=None):
    return local_today(getattr(company, "timezone", None), now)


def company_month_start_utc(company, today=None):
    """Return the UTC-naive timestamp for the start of the tenant's local month."""
    day = today or company_today(company)
    try:
        zone = ZoneInfo(str(getattr(company, "timezone", None) or "UTC"))
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        zone = timezone.utc
    return datetime(day.year, day.month, 1, tzinfo=zone).astimezone(timezone.utc).replace(tzinfo=None)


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
    year = (doc.issue_date or company_today(company)).year
    return f"{prefix}-{year}-{value:04d}"


def effective_status(doc):
    today = company_today(getattr(doc, "company", None))
    if doc.status in ("issued", "sent", "partially_paid") and doc.due_date \
            and doc.due_date < today and D(doc.total) - D(doc.paid_amount) > 0:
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


def add_interval(d: date, interval: str, anchor_day=None, anchor_is_month_end=False) -> date:
    if interval == "weekly":
        return d + timedelta(days=7)
    months = {"monthly": 1, "quarterly": 3, "annual": 12}.get(interval, 1)
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    import calendar
    last_day = calendar.monthrange(year, month)[1]
    target_day = last_day if anchor_is_month_end else min(anchor_day or d.day, last_day)
    return date(year, month, target_day)


# ---------------- Multilingual PDF rendering ----------------
def document_pdf(company, doc):
    """Render a multi-page, embedded-font invoice PDF with Arabic shaping and RTL layout."""
    from io import BytesIO
    from pathlib import Path
    from xml.sax.saxutils import escape

    import arabic_reshaper
    from bidi.algorithm import get_display
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    font_candidates = (
        Path("/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    )
    font_path = next((path for path in font_candidates if path.is_file()), None)
    if font_path is None:
        raise RuntimeError("A Unicode Arabic-capable font is required to render invoice PDFs")
    bold_candidates = (
        font_path.with_name("NotoSansArabic-Bold.ttf"),
        font_path.with_name("NotoNaskhArabic-Bold.ttf"),
        font_path.with_name("DejaVuSans-Bold.ttf"),
    )
    bold_path = next((path for path in bold_candidates if path.is_file()), font_path)
    with _PDF_FONT_LOCK:
        if "NOVAPDF" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("NOVAPDF", str(font_path)))
            pdfmetrics.registerFont(TTFont("NOVAPDF-Bold", str(bold_path)))
            pdfmetrics.registerFontFamily("NOVAPDF", normal="NOVAPDF", bold="NOVAPDF-Bold",
                                          italic="NOVAPDF", boldItalic="NOVAPDF-Bold")

    rtl = (doc.language or company.language or "en").lower().startswith("ar")
    align = TA_RIGHT if rtl else TA_LEFT
    labels = {
        "en": {
            "invoice": "Invoice", "credit_note": "Credit note", "debit_note": "Debit note", "quotation": "Quotation", "proforma": "Pro forma", "delivery_note": "Delivery note", "company": "Company", "supplier": "Supplier",
            "tax_id": "Tax ID", "registration": "Registration no.", "address": "Address",
            "bank_details": "Bank details", "number": "Document number", "issue": "Issue date",
            "due": "Due date", "status": "Status", "currency": "Currency",
            "customer": "Billed to", "description": "Description", "quantity": "Qty",
            "unit_price": "Unit price", "tax_rate": "Tax rate", "line_total": "Line total",
            "subtotal": "Subtotal", "discount": "Discount", "tax": "Tax",
            "shipping": "Shipping", "total": "Total", "paid": "Paid",
            "balance": "Balance due", "credit_balance": "Remaining customer credit", "refunded": "Refunded", "notes": "Notes", "draft": "Draft",
        },
        "ar": {
            "invoice": "فاتورة", "credit_note": "إشعار دائن", "debit_note": "إشعار مدين", "quotation": "عرض سعر", "proforma": "فاتورة مبدئية", "delivery_note": "إشعار تسليم", "company": "الشركة", "supplier": "المورد",
            "tax_id": "الرقم الضريبي", "registration": "رقم السجل التجاري", "address": "العنوان",
            "bank_details": "تفاصيل البنك", "number": "رقم المستند", "issue": "تاريخ الإصدار",
            "due": "تاريخ الاستحقاق", "status": "الحالة", "currency": "العملة",
            "customer": "فاتورة إلى", "description": "الوصف", "quantity": "الكمية",
            "unit_price": "سعر الوحدة", "tax_rate": "نسبة الضريبة", "line_total": "إجمالي السطر",
            "subtotal": "المجموع الفرعي", "discount": "الخصم", "tax": "الضريبة",
            "shipping": "الشحن", "total": "الإجمالي", "paid": "المدفوع",
            "balance": "الرصيد المستحق", "credit_balance": "الرصيد الدائن المتبقي", "refunded": "المبلغ المسترد", "notes": "ملاحظات", "draft": "مسودة",
        },
        "fr": {
            "invoice": "Facture", "credit_note": "Avoir", "debit_note": "Note de débit", "quotation": "Devis", "proforma": "Facture pro forma", "delivery_note": "Bon de livraison", "company": "Entreprise", "supplier": "Fournisseur",
            "tax_id": "Identifiant fiscal", "registration": "N° d’immatriculation", "address": "Adresse",
            "bank_details": "Coordonnées bancaires", "number": "Numéro du document", "issue": "Date d’émission",
            "due": "Date d’échéance", "status": "Statut", "currency": "Devise",
            "customer": "Facturé à", "description": "Description", "quantity": "Qté",
            "unit_price": "Prix unitaire", "tax_rate": "Taux de taxe", "line_total": "Total ligne",
            "subtotal": "Sous-total", "discount": "Remise", "tax": "Taxe",
            "shipping": "Livraison", "total": "Total", "paid": "Payé",
            "balance": "Solde dû", "credit_balance": "Crédit client restant", "refunded": "Remboursé", "notes": "Notes", "draft": "Brouillon",
        },
    }
    language = (doc.language or company.language or "en").lower()
    words = labels.get(language, labels["en"])

    def shaped(value):
        value = str(value if value is not None else "")
        if re.search(r"[\u0600-\u06FF]", value):
            value = get_display(arabic_reshaper.reshape(value))
        return escape(value).replace("\n", "<br/>")

    brand_hex = company.brand_color if re.fullmatch(r"#[0-9a-fA-F]{6}", company.brand_color or "") else "#203A5B"
    brand_color = colors.HexColor(brand_hex)
    base = ParagraphStyle("NOVA-PDF", fontName="NOVAPDF", fontSize=9, leading=14,
                          alignment=align, textColor=colors.HexColor("#243247"))
    small = ParagraphStyle("NOVA-PDF-Small", parent=base, fontSize=8, leading=11)
    heading = ParagraphStyle("NOVA-PDF-Heading", parent=base, fontName="NOVAPDF-Bold",
                             fontSize=18, leading=23, textColor=brand_color)
    section = ParagraphStyle("NOVA-PDF-Section", parent=base, fontName="NOVAPDF-Bold",
                             fontSize=11, leading=15)
    table_header = ParagraphStyle("NOVA-PDF-Table-Header", parent=small,
                                  fontName="NOVAPDF-Bold", textColor=colors.white)
    bold = ParagraphStyle("NOVA-PDF-Bold", parent=base, fontName="NOVAPDF-Bold")

    def para(value, style=base):
        return Paragraph(shaped(value), style)

    def display_date(value):
        return value.isoformat() if value else "—"

    title_key = doc.doc_type if doc.doc_type in words else "invoice"
    title = f"{words[title_key]} {doc.number or words['draft']}"
    purchase_document = bool(doc.supplier_id and not doc.customer_id)
    supplier = doc.supplier if purchase_document else None
    company_name = company.legal_name or company.name
    company_address = ", ".join(part for part in (company.address, company.city, company.country) if part)
    recipient_name = company_name if purchase_document else (doc.customer.name if doc.customer else "")
    recipient_tax_id = company.tax_id if purchase_document else (doc.customer.tax_id if doc.customer else "")
    recipient_address = company_address if purchase_document else (doc.customer.address if doc.customer else "")
    recipient_registration = company.registration_number if purchase_document else ""
    issuer_name = supplier.name if supplier else company_name
    issuer_tax_id = supplier.tax_id if supplier else company.tax_id
    issuer_address = supplier.address if supplier else company_address
    issuer_registration = "" if supplier else company.registration_number
    buffer = BytesIO()
    pdf = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=38, leftMargin=38,
                            topMargin=42, bottomMargin=42, title=title,
                            author=company.name or "NOVA E-Invoicing")
    story = [
        para(title, heading),
        Spacer(1, 12),
    ]

    metadata = [
        [para(words["supplier"] if purchase_document else words["company"], bold), para(issuer_name or "—")],
        [para(words["tax_id"], bold), para(issuer_tax_id or "—")],
        [para(words["address"], bold), para(issuer_address or "—")],
        [para(words["registration"], bold), para(issuer_registration or "—")],
        [para(words["number"], bold), para(doc.number or words["draft"])],
        [para(words["issue"], bold), para(display_date(doc.issue_date))],
        [para(words["due"], bold), para(display_date(doc.due_date))],
        [para(words["status"], bold), para(effective_status(doc))],
        [para(words["currency"], bold), para(doc.currency)],
    ]
    if rtl:
        metadata = [list(reversed(row)) for row in metadata]
    info = Table(metadata, colWidths=[105, 375] if not rtl else [375, 105])
    info.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, -2), 0.25, colors.HexColor("#E4E9F0")),
    ]))
    story.extend([info, Spacer(1, 14)])

    if recipient_name:
        story.extend([para(words["customer"], section), para(recipient_name), Spacer(1, 8)])
        customer_meta = []
        if recipient_tax_id:
            customer_meta.append([para(words["tax_id"], bold), para(recipient_tax_id)])
        if recipient_address:
            customer_meta.append([para(words["address"], bold), para(recipient_address)])
        if recipient_registration:
            customer_meta.append([para(words["registration"], bold), para(recipient_registration)])
        if rtl:
            customer_meta = [list(reversed(row)) for row in customer_meta]
        if customer_meta:
            story.extend([Table(customer_meta, colWidths=[105, 375] if not rtl else [375, 105]),
                          Spacer(1, 12)])

    headers = [words["description"], words["quantity"], words["unit_price"],
               words["tax_rate"], words["line_total"]]
    table_rows = [[para(value, table_header) for value in headers]]
    for line in doc.lines:
        cells = [
            para(line.description or "—", small),
            para(str(line.quantity), small),
            para(f"{money(line.unit_price):.2f} {doc.currency}", small),
            para(f"{money(line.tax_rate):.3f}%", small),
            para(f"{money(line.line_total):.2f} {doc.currency}", small),
        ]
        table_rows.append(list(reversed(cells)) if rtl else cells)
    if rtl:
        table_rows[0] = list(reversed(table_rows[0]))
    widths = [225, 48, 78, 55, 74]
    if rtl:
        widths.reverse()
    lines_table = LongTable(table_rows, colWidths=widths, repeatRows=1, hAlign="RIGHT" if rtl else "LEFT")
    lines_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#203A5B")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#DCE3EC")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "RIGHT" if rtl else "LEFT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#F6F8FB")]),
    ]))
    story.extend([lines_table, Spacer(1, 14)])

    discount = money(D(doc.subtotal) * D(doc.discount_percent) / Decimal("100"))
    paid_label = words["refunded"] if doc.doc_type == "credit_note" else words["paid"]
    balance_label = words["credit_balance"] if doc.doc_type == "credit_note" else words["balance"]
    totals = [
        [para(words["subtotal"], base), para(f"{money(doc.subtotal):.2f} {doc.currency}", base)],
        [para(words["discount"], base), para(f"-{discount:.2f} {doc.currency}", base)],
        [para(words["tax"], base), para(f"{money(doc.tax_total):.2f} {doc.currency}", base)],
        [para(words["shipping"], base), para(f"{money(doc.shipping):.2f} {doc.currency}", base)],
        [para(words["total"], bold), para(f"{money(doc.total):.2f} {doc.currency}", bold)],
    ]
    if doc.doc_type in ("invoice", "credit_note", "debit_note"):
        totals.extend([
            [para(paid_label, base), para(f"{money(doc.paid_amount):.2f} {doc.currency}", base)],
            [para(balance_label, bold),
             para(f"{money(D(doc.total) - D(doc.paid_amount)):.2f} {doc.currency}", bold)],
        ])
    if rtl:
        totals = [list(reversed(row)) for row in totals]
    total_table = Table(totals, colWidths=[375, 105] if not rtl else [105, 375], hAlign="RIGHT" if rtl else "LEFT")
    total_table.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "RIGHT" if rtl else "LEFT"),
        ("LINEABOVE", (0, 4), (-1, 4), 0.8, brand_color),
        ("BACKGROUND", (0, 4), (-1, 4), colors.HexColor("#EEF3F8")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E5EDF6")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(total_table)
    if doc.notes:
        story.extend([Spacer(1, 16), para(words["notes"], section), para(doc.notes, base)])
    if company.bank_details:
        story.extend([Spacer(1, 14), para(words["bank_details"], section), para(company.bank_details, base)])
    if company.footer_text:
        story.extend([Spacer(1, 10), para(company.footer_text, small)])

    def footer(canvas, _document):
        canvas.saveState()
        canvas.setFont("NOVAPDF", 8)
        canvas.setFillColor(colors.HexColor("#718096"))
        canvas.drawRightString(A4[0] - 38, 22, f"{canvas.getPageNumber()}")
        canvas.restoreState()

    pdf.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


# ---------------- UBL 2.1 XML ----------------
def document_ubl(company, doc, tax_inclusive=False, reverse_charge=False, source_document=None):
    """Build a standards-shaped UBL 2.1 Invoice or CreditNote document.

    Country-specific mandatory fields and authority profiles are deliberately
    not inferred here; those belong in jurisdiction-specific compliance adapters.
    """
    if doc.doc_type not in ("invoice", "credit_note"):
        raise ValueError("UBL export currently supports invoices and credit notes only")

    NS = {
        "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
        "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    }
    for prefix, uri in NS.items():
        ET.register_namespace(prefix, uri)
    root_tag = "CreditNote" if doc.doc_type == "credit_note" else "Invoice"
    root_ns = f"urn:oasis:names:specification:ubl:schema:xsd:{root_tag}-2"
    ET.register_namespace("", root_ns)
    root = ET.Element(f"{{{root_ns}}}{root_tag}")

    def el(parent, tag, text=None, **attrs):
        prefix, name = tag.split(":")
        element = ET.SubElement(parent, f"{{{NS[prefix]}}}{name}", attrs)
        if text is not None:
            element.text = str(text)
        return element

    def amount(parent, tag, value):
        return el(parent, tag, f"{money(value):.2f}", currencyID=doc.currency)

    el(root, "cbc:UBLVersionID", "2.1")
    el(root, "cbc:ID", doc.number or f"DRAFT-{doc.id}")
    el(root, "cbc:IssueDate", doc.issue_date.isoformat() if doc.issue_date else company_today(company).isoformat())
    if doc.due_date:
        el(root, "cbc:DueDate", doc.due_date.isoformat())
    if doc.doc_type == "credit_note":
        el(root, "cbc:CreditNoteTypeCode", "381")
    else:
        el(root, "cbc:InvoiceTypeCode", "380")
    el(root, "cbc:DocumentCurrencyCode", doc.currency)
    if source_document:
        billing_reference = el(root, "cac:BillingReference")
        invoice_reference = el(billing_reference, "cac:InvoiceDocumentReference")
        el(invoice_reference, "cbc:ID", source_document.number or f"DRAFT-{source_document.id}")
        if source_document.issue_date:
            el(invoice_reference, "cbc:IssueDate", source_document.issue_date.isoformat())

    def add_party(parent_tag, name, tax_id, address, *, legal_name=None,
                  registration_number=None, city=None, country=None,
                  email=None, phone=None, website=None):
        party = el(el(root, parent_tag), "cac:Party")
        if website and str(website).startswith(("https://", "http://")):
            el(party, "cbc:WebsiteURI", website)
        party_name = el(party, "cac:PartyName")
        el(party_name, "cbc:Name", name or "—")
        if address or city or country:
            postal = el(party, "cac:PostalAddress")
            if address:
                el(postal, "cbc:StreetName", address)
            if city:
                el(postal, "cbc:CityName", city)
            if country:
                country_node = el(postal, "cac:Country")
                el(country_node, "cbc:IdentificationCode", country)
        if tax_id:
            tax_scheme = el(party, "cac:PartyTaxScheme")
            el(tax_scheme, "cbc:CompanyID", tax_id)
            scheme = el(tax_scheme, "cac:TaxScheme")
            el(scheme, "cbc:ID", "VAT")
        legal = el(party, "cac:PartyLegalEntity")
        el(legal, "cbc:RegistrationName", legal_name or name or "—")
        if registration_number:
            el(legal, "cbc:CompanyID", registration_number)
        if email or phone:
            contact = el(party, "cac:Contact")
            if phone:
                el(contact, "cbc:Telephone", phone)
            if email:
                el(contact, "cbc:ElectronicMail", email)

    purchase_document = bool(doc.supplier_id and not doc.customer_id)
    company_party = {
        "legal_name": company.legal_name or company.name,
        "registration_number": company.registration_number,
        "city": company.city,
        "country": company.country,
        "email": company.email,
        "phone": company.phone,
        "website": company.website,
    }
    company_trade_name = company.name
    if purchase_document:
        supplier = doc.supplier
        add_party("cac:AccountingSupplierParty",
                  supplier.name if supplier else "Supplier",
                  supplier.tax_id if supplier else "",
                  supplier.address if supplier else "")
        add_party("cac:AccountingCustomerParty", company_trade_name, company.tax_id,
                  company.address, **company_party)
    else:
        customer = doc.customer
        add_party("cac:AccountingSupplierParty", company_trade_name, company.tax_id,
                  company.address, **company_party)
        add_party("cac:AccountingCustomerParty",
                  customer.name if customer else "Customer",
                  customer.tax_id if customer else "",
                  customer.address if customer else "")

    document_discount = D(doc.discount_percent) / Decimal("100")
    tax_groups = {}
    line_extension_total = Decimal("0")
    for index, line in enumerate(doc.lines, 1):
        quantity = D(line.quantity)
        rate = D(line.tax_rate)
        line_discount = D(line.discount_percent) / Decimal("100")
        gross = quantity * D(line.unit_price) * (Decimal("1") - line_discount)
        if tax_inclusive and rate > 0:
            taxable = gross / (Decimal("1") + rate / Decimal("100"))
            line_tax = gross - taxable
        else:
            taxable = gross
            line_tax = taxable * rate / Decimal("100")
        if reverse_charge:
            line_tax = Decimal("0")
        line_extension_total += taxable
        taxable_after_document_discount = taxable * (Decimal("1") - document_discount)
        tax_after_document_discount = line_tax * (Decimal("1") - document_discount)
        key = str(rate.normalize())
        group = tax_groups.setdefault(key, {
            "rate": rate, "taxable": Decimal("0"), "tax": Decimal("0"),
        })
        group["taxable"] += taxable_after_document_discount
        group["tax"] += tax_after_document_discount

        line_tag = "cac:CreditNoteLine" if doc.doc_type == "credit_note" else "cac:InvoiceLine"
        quantity_tag = "cbc:CreditedQuantity" if doc.doc_type == "credit_note" else "cbc:InvoicedQuantity"
        line_element = el(root, line_tag)
        el(line_element, "cbc:ID", index)
        el(line_element, quantity_tag, str(quantity), unitCode="C62")
        amount(line_element, "cbc:LineExtensionAmount", taxable)
        item = el(line_element, "cac:Item")
        el(item, "cbc:Name", line.description or "Item")
        category = el(item, "cac:ClassifiedTaxCategory")
        category_code = "AE" if reverse_charge else ("Z" if rate == 0 else "S")
        el(category, "cbc:ID", category_code)
        el(category, "cbc:Percent", f"{rate:.3f}")
        scheme = el(category, "cac:TaxScheme")
        el(scheme, "cbc:ID", "VAT")
        price = el(line_element, "cac:Price")
        amount(price, "cbc:PriceAmount", line.unit_price)
        el(price, "cbc:BaseQuantity", "1", unitCode="C62")

    discount_amount = line_extension_total * document_discount
    shipping = D(doc.shipping)
    if discount_amount > 0:
        allowance = el(root, "cac:AllowanceCharge")
        el(allowance, "cbc:ChargeIndicator", "false")
        el(allowance, "cbc:AllowanceChargeReason", "Document discount")
        amount(allowance, "cbc:Amount", discount_amount)
    if shipping > 0:
        charge = el(root, "cac:AllowanceCharge")
        el(charge, "cbc:ChargeIndicator", "true")
        el(charge, "cbc:AllowanceChargeReason", "Shipping")
        amount(charge, "cbc:Amount", shipping)

    tax_total = el(root, "cac:TaxTotal")
    amount(tax_total, "cbc:TaxAmount", doc.tax_total)
    for group in tax_groups.values():
        subtotal = el(tax_total, "cac:TaxSubtotal")
        amount(subtotal, "cbc:TaxableAmount", group["taxable"])
        amount(subtotal, "cbc:TaxAmount", group["tax"])
        category = el(subtotal, "cac:TaxCategory")
        code = "AE" if reverse_charge else ("Z" if group["rate"] == 0 else "S")
        el(category, "cbc:ID", code)
        el(category, "cbc:Percent", f"{group['rate']:.3f}")
        scheme = el(category, "cac:TaxScheme")
        el(scheme, "cbc:ID", "VAT")

    monetary = el(root, "cac:LegalMonetaryTotal")
    amount(monetary, "cbc:LineExtensionAmount", line_extension_total)
    amount(monetary, "cbc:TaxExclusiveAmount", D(doc.total) - D(doc.tax_total))
    amount(monetary, "cbc:TaxInclusiveAmount", doc.total)
    if discount_amount > 0:
        amount(monetary, "cbc:AllowanceTotalAmount", discount_amount)
    if shipping > 0:
        amount(monetary, "cbc:ChargeTotalAmount", shipping)
    if D(doc.paid_amount) > 0:
        amount(monetary, "cbc:PrepaidAmount", doc.paid_amount)
    amount(monetary, "cbc:PayableAmount", D(doc.total) - D(doc.paid_amount))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
