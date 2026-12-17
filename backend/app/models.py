from datetime import date, datetime, timezone
from decimal import Decimal
from sqlalchemy import (Boolean, Column, Date, DateTime, ForeignKey, Integer,
                        JSON, Numeric, String, Text, UniqueConstraint)
from sqlalchemy.orm import relationship
from .db import Base


def now():
    return datetime.now(timezone.utc)


class Company(Base):
    __tablename__ = "companies"
    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    legal_name = Column(String(255), default="")
    slug = Column(String(100), unique=True, nullable=False, index=True)
    logo_url = Column(String(1000), default="")
    brand_color = Column(String(20), default="#2563eb")
    website = Column(String(500), default="")
    city = Column(String(120), default="")
    registration_number = Column(String(100), default="")
    bank_details = Column(Text, default="")
    footer_text = Column(Text, default="")
    country = Column(String(100), default="")
    currency = Column(String(10), default="USD")
    language = Column(String(10), default="ar")
    tax_id = Column(String(100), default="")
    address = Column(Text, default="")
    email = Column(String(255), default="")
    phone = Column(String(50), default="")
    invoice_prefix = Column(String(20), default="INV")
    default_tax_rate = Column(Numeric(8, 3), default=Decimal("0"))
    timezone = Column(String(100), default="Asia/Dubai")
    plan = Column(String(50), default="free")
    subscription_status = Column(String(50), default="trial")
    trial_ends = Column(Date, nullable=True)
    created_at = Column(DateTime, default=now)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(512), nullable=False)
    name = Column(String(255), default="")
    role = Column(String(50), default="owner")
    active = Column(Boolean, default=True)
    auth_version = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=now)
    company = relationship("Company")


class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), default="")
    phone = Column(String(50), default="")
    tax_id = Column(String(100), default="")
    address = Column(Text, default="")
    city = Column(String(120), default="")
    country = Column(String(100), default="")
    language = Column(String(10), default="ar")
    currency = Column(String(10), default="")
    payment_terms_days = Column(Integer, default=30)
    credit_limit = Column(Numeric(14, 2), default=Decimal("0"))
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=now)


class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), default="")
    phone = Column(String(50), default="")
    tax_id = Column(String(100), default="")
    address = Column(Text, default="")
    city = Column(String(120), default="")
    country = Column(String(100), default="")
    language = Column(String(10), default="ar")
    currency = Column(String(10), default="")
    payment_terms_days = Column(Integer, default=30)
    credit_limit = Column(Numeric(14, 2), default=Decimal("0"))
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=now)


class CatalogItem(Base):
    __tablename__ = "catalog_items"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    sku = Column(String(100), default="")
    description = Column(Text, default="")
    unit = Column(String(50), default="unit")
    price = Column(Numeric(14, 2), default=Decimal("0"))
    tax_rate = Column(Numeric(8, 3), default=Decimal("0"))
    category = Column(String(100), default="")
    active = Column(Boolean, default=True)
    type = Column(String(20), default="service")
    created_at = Column(DateTime, default=now)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("company_id", "number", name="uq_company_number"),
        UniqueConstraint("recurring_id", "recurring_period", name="uq_document_recurring_period"),
    )
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    doc_type = Column(String(30), default="invoice", index=True)
    number = Column(String(100), nullable=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True)
    source_document_id = Column(Integer, ForeignKey("documents.id"), nullable=True)
    recurring_id = Column(Integer, nullable=True)
    recurring_period = Column(Date, nullable=True)
    issue_date = Column(Date, default=date.today)
    due_date = Column(Date, nullable=True)
    currency = Column(String(10), default="USD")
    language = Column(String(10), default="ar")
    status = Column(String(30), default="draft", index=True)
    discount_percent = Column(Numeric(8, 3), default=Decimal("0"))
    shipping = Column(Numeric(14, 2), default=Decimal("0"))
    notes = Column(Text, default="")
    subtotal = Column(Numeric(14, 2), default=Decimal("0"))
    tax_total = Column(Numeric(14, 2), default=Decimal("0"))
    total = Column(Numeric(14, 2), default=Decimal("0"))
    paid_amount = Column(Numeric(14, 2), default=Decimal("0"))
    public_token = Column(String(100), unique=True, nullable=True, index=True)
    issued_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=now)
    updated_at = Column(DateTime, default=now, onupdate=now)
    lines = relationship("DocumentLine", cascade="all, delete-orphan", order_by="DocumentLine.id")
    company = relationship("Company")
    customer = relationship("Customer")
    supplier = relationship("Supplier")


class DocumentLine(Base):
    __tablename__ = "document_lines"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False, index=True)
    catalog_item_id = Column(Integer, nullable=True)
    description = Column(String(500), default="")
    quantity = Column(Numeric(14, 3), default=Decimal("1"))
    unit_price = Column(Numeric(14, 2), default=Decimal("0"))
    tax_rate = Column(Numeric(8, 3), default=Decimal("0"))
    discount_percent = Column(Numeric(8, 3), default=Decimal("0"))
    line_total = Column(Numeric(14, 2), default=Decimal("0"))


class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False, index=True)
    amount = Column(Numeric(14, 2), nullable=False)
    method = Column(String(50), default="bank_transfer")
    date = Column(Date, default=date.today)
    reference = Column(String(255), default="")
    notes = Column(Text, default="")
    status = Column(String(30), default="completed")  # completed | refunded
    document = relationship("Document")
    created_at = Column(DateTime, default=now)


class Purchase(Base):
    __tablename__ = "purchases"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True)
    number = Column(String(100), default="")
    date = Column(Date, default=date.today)
    due_date = Column(Date, nullable=True)
    amount = Column(Numeric(14, 2), default=Decimal("0"))
    tax_amount = Column(Numeric(14, 2), default=Decimal("0"))
    currency = Column(String(10), default="USD")
    category = Column(String(100), default="")
    status = Column(String(30), default="unpaid")  # unpaid | paid | partially_paid
    paid_amount = Column(Numeric(14, 2), default=Decimal("0"))
    notes = Column(Text, default="")
    supplier = relationship("Supplier")
    payments = relationship("PurchasePayment", back_populates="purchase", cascade="all, delete-orphan", order_by="PurchasePayment.id")
    created_at = Column(DateTime, default=now)


class PurchasePayment(Base):
    __tablename__ = "purchase_payments"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    purchase_id = Column(Integer, ForeignKey("purchases.id"), nullable=False, index=True)
    amount = Column(Numeric(14, 2), nullable=False)
    method = Column(String(50), default="bank_transfer")
    date = Column(Date, default=date.today)
    reference = Column(String(255), default="")
    notes = Column(Text, default="")
    status = Column(String(30), default="completed")  # completed | refunded
    created_at = Column(DateTime, default=now)
    purchase = relationship("Purchase", back_populates="payments")


class Sequence(Base):
    __tablename__ = "sequences"
    __table_args__ = (UniqueConstraint("company_id", "doc_type", name="uq_seq"),)
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    doc_type = Column(String(30), nullable=False)
    next_value = Column(Integer, default=1)


class ReminderSettings(Base):
    __tablename__ = "reminder_settings"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), unique=True, nullable=False)
    enabled = Column(Boolean, default=False)
    offsets_days = Column(JSON, default=list)
    channel = Column(String(30), default="email")
    max_reminders = Column(Integer, nullable=False, default=3)
    templates = Column(JSON, default=dict)


class ReminderLog(Base):
    __tablename__ = "reminder_logs"
    __table_args__ = (UniqueConstraint("company_id", "document_id", "offset_days", "channel", name="uq_reminder"),)
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False)
    offset_days = Column(Integer, default=0)
    channel = Column(String(30), default="email")
    recipient = Column(String(255), default="")
    message = Column(Text, default="")
    status = Column(String(30), default="logged")  # logged | sent | failed
    email_sent = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now)


class Recurring(Base):
    __tablename__ = "recurring_invoices"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    name = Column(String(255), default="")
    doc_type = Column(String(30), default="invoice")
    interval = Column(String(30), default="monthly")
    next_date = Column(Date, default=date.today)
    anchor_day = Column(Integer, nullable=False, default=1)
    anchor_is_month_end = Column(Boolean, nullable=False, default=False)
    active = Column(Boolean, default=True)
    auto_issue = Column(Boolean, default=False)
    currency = Column(String(10), default="USD")
    language = Column(String(10), default="ar")
    lines = Column(JSON, default=list)
    discount_percent = Column(Numeric(8, 3), default=Decimal("0"))
    shipping = Column(Numeric(14, 2), default=Decimal("0"))
    notes = Column(Text, default="")
    due_days = Column(Integer, default=30)
    last_document_id = Column(Integer, nullable=True)
    last_run_date = Column(Date, nullable=True)
    last_generated_for = Column(Date, nullable=True)
    created_at = Column(DateTime, default=now)


class TaxSettings(Base):
    __tablename__ = "tax_settings"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), unique=True, nullable=False)
    country = Column(String(100), default="")
    tax_id = Column(String(100), default="")
    rates = Column(JSON, default=list)
    tax_inclusive = Column(Boolean, default=False)
    reverse_charge = Column(Boolean, default=False)
    required_fields = Column(JSON, default=list)


class EmailLog(Base):
    __tablename__ = "email_logs"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, nullable=True, index=True)
    recipient = Column(String(255), default="")
    subject = Column(String(500), default="")
    body = Column(Text, default="")
    kind = Column(String(50), default="general")
    email_sent = Column(Boolean, default=False)
    error = Column(Text, default="")
    created_at = Column(DateTime, default=now)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now)


class TeamInvite(Base):
    __tablename__ = "team_invites"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    email = Column(String(255), nullable=False)
    role = Column(String(50), default="read_only")
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, nullable=True, index=True)
    user_id = Column(Integer, nullable=True)
    action = Column(String(100), nullable=False)
    entity = Column(String(100), default="")
    entity_id = Column(Integer, nullable=True)
    detail = Column(Text, default="")
    created_at = Column(DateTime, default=now)


class ComplianceSubmission(Base):
    __tablename__ = "compliance_submissions"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    document_id = Column(Integer, nullable=True)
    adapter = Column(String(100), default="generic_ubl")
    status = Column(String(50), default="not_submitted")
    detail = Column(Text, default="")
    created_at = Column(DateTime, default=now)
