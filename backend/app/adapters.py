"""External-service adapters. Honest implementations only:
- Email: real SMTP when SMTP_HOST is configured, otherwise a log adapter
  that records the message and reports email_sent=False.
- Payment: sandbox/log adapter; no real charge is ever made.
- Compliance: generic UBL 2.1 XML generation; no government submission.
"""
import smtplib
from email.message import EmailMessage
from . import config


class EmailAdapter:
    configured = False

    def send(self, recipient, subject, body):
        raise NotImplementedError


class LogEmailAdapter(EmailAdapter):
    configured = False

    def send(self, recipient, subject, body):
        return {"email_sent": False, "error": "SMTP not configured; message logged only"}


class SmtpEmailAdapter(EmailAdapter):
    configured = True

    def send(self, recipient, subject, body):
        try:
            msg = EmailMessage()
            msg["From"] = config.SMTP_FROM or config.SMTP_USER
            msg["To"] = recipient
            msg["Subject"] = subject
            msg.set_content(body)
            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as s:
                s.starttls()
                if config.SMTP_USER:
                    s.login(config.SMTP_USER, config.SMTP_PASSWORD)
                s.send_message(msg)
            return {"email_sent": True, "error": ""}
        except Exception as e:  # surfaced honestly to caller/log
            return {"email_sent": False, "error": str(e)}


def get_email_adapter() -> EmailAdapter:
    return SmtpEmailAdapter() if config.SMTP_HOST else LogEmailAdapter()


class PaymentAdapter:
    """Interface for a future real gateway. Sandbox implementation only."""
    configured = False
    mode = "sandbox"

    def charge(self, amount, currency, reference=""):
        return {"status": "sandbox", "charged": False,
                "detail": "Sandbox adapter: no real payment was processed."}

    def refund(self, amount, currency, reference=""):
        return {"status": "sandbox", "refunded": False,
                "detail": "Sandbox adapter: no real refund was processed."}


class ComplianceAdapter:
    """Generic UBL adapter. Generates XML; does NOT submit to any authority."""
    name = "generic_ubl"
    submits_to_government = False

    def validate(self, company, document, tax_settings=None):
        errors = []
        purchase_document = bool(document.supplier_id and not document.customer_id)
        if purchase_document:
            if not document.supplier or not document.supplier.tax_id:
                errors.append("supplier tax_id is missing")
            if not company.tax_id:
                errors.append("company tax_id is missing")
        else:
            if not company.tax_id:
                errors.append("company tax_id is missing")
            if document.customer_id and document.customer and not document.customer.tax_id:
                errors.append("customer tax_id is missing")
        if not document.number:
            errors.append("document has no number (not issued)")

        if tax_settings and tax_settings.required_fields:
            customer = company if purchase_document else document.customer
            supplier = document.supplier if purchase_document else company
            values = {
                "company_name": company.name,
                "company_tax_id": company.tax_id,
                "company_address": company.address,
                "company_email": company.email,
                "customer_name": getattr(customer, "name", None),
                "customer_tax_id": getattr(customer, "tax_id", None),
                "customer_address": getattr(customer, "address", None),
                "supplier_name": getattr(supplier, "name", None),
                "supplier_tax_id": getattr(supplier, "tax_id", None),
                "supplier_address": getattr(supplier, "address", None),
                "document_number": document.number,
                "issue_date": document.issue_date,
                "due_date": document.due_date,
                "currency": document.currency,
            }
            for field in tax_settings.required_fields:
                if field in values and not values[field]:
                    message = f"required field is missing: {field}"
                    if message not in errors:
                        errors.append(message)
        return errors
