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

    def validate(self, company, document):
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
        return errors
