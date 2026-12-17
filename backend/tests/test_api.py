from datetime import date, datetime, timedelta, timezone
from xml.etree import ElementTree as ET
from conftest import make_customer, make_invoice, register


def test_health(client):
    response = client.get("/health")
    assert response.json() == {"status": "ok", "service": "nova-e-invoicing", "database": "ok"}
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_register_login_me_and_slug(client):
    o = register(client, slug="my-shop", company_name="My Shop")
    assert o["company"]["slug"] == "my-shop"
    assert o["user"]["role"] == "owner"
    r = client.post("/api/auth/login", json={"email": o["email"], "password": "password123"})
    assert r.status_code == 200 and r.json()["access_token"]
    assert client.post("/api/auth/login",
                       json={"email": o["email"], "password": "wrong-pass"}).status_code == 401
    me = client.get("/api/auth/me", headers=o["headers"]).json()
    assert me["company"]["slug"] == "my-shop"
    check = client.get("/api/workspaces/check-slug", params={"slug": "my-shop"}).json()
    assert check["available"] is False
    assert client.get("/api/workspaces/check-slug",
                      params={"slug": "admin"}).json()["available"] is False
    assert client.get("/api/workspaces/check-slug",
                      params={"slug": "free-slug"}).json()["available"] is True
    dup = client.post("/api/auth/register", json={
        "email": o["email"], "password": "password123", "name": "X", "company_name": "Y"})
    assert dup.status_code == 409
    assert client.get("/api/auth/me").status_code == 401


def test_password_reset_flow(client, db, monkeypatch):
    from app import services
    from app.models import EmailLog

    captured = {}

    class CaptureEmailAdapter:
        def send(self, recipient, subject, body):
            captured["body"] = body
            return {"email_sent": False, "error": "test adapter"}

    monkeypatch.setattr(services, "get_email_adapter", lambda: CaptureEmailAdapter())
    o = register(client)
    r = client.post("/api/auth/forgot-password", json={"email": o["email"]})
    assert r.status_code == 200 and r.json() == {"ok": True, "message": "If the account exists, password reset instructions will be sent."}
    token = captured["body"].split(": ")[-1].strip()
    log = db.query(EmailLog).filter_by(kind="password_reset").first()
    assert token not in log.body and "REDACTED" in log.body

    assert client.post("/api/auth/reset-password",
                       json={"token": token, "password": "newpassword1"}).status_code == 200
    # Password changes revoke previously issued sessions.
    assert client.get("/api/auth/me", headers=o["headers"]).status_code == 401
    # token single-use
    assert client.post("/api/auth/reset-password",
                       json={"token": token, "password": "newpassword2"}).status_code == 400
    assert client.post("/api/auth/login",
                       json={"email": o["email"], "password": "newpassword1"}).status_code == 200
    unknown = client.post("/api/auth/forgot-password", json={"email": "not-registered@test.com"})
    assert unknown.status_code == 200
    assert unknown.json() == r.json()



def test_logout_revokes_all_existing_access_tokens(client):
    owner = register(client)
    assert client.get("/api/auth/me", headers=owner["headers"]).status_code == 200
    response = client.post("/api/auth/logout", headers=owner["headers"])
    assert response.status_code == 200 and response.json() == {"ok": True}
    assert client.get("/api/auth/me", headers=owner["headers"]).status_code == 401
    login = client.post("/api/auth/login", json={"email": owner["email"], "password": "password123"})
    assert login.status_code == 200
    fresh = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=fresh).status_code == 200

def test_tenant_isolation_idor(client):
    a, b = register(client), register(client)
    cust = make_customer(client, a["headers"])
    doc = make_invoice(client, a["headers"], cust["id"])
    for path in (f"/api/customers/{cust['id']}", f"/api/documents/{doc['id']}",
                 f"/api/documents/{doc['id']}/pdf", f"/api/documents/{doc['id']}/ubl"):
        assert client.get(path, headers=b["headers"]).status_code == 404, path
    assert client.patch(f"/api/customers/{cust['id']}", headers=b["headers"],
                        json={"name": "Hacked"}).status_code == 404
    assert client.delete(f"/api/customers/{cust['id']}", headers=b["headers"]).status_code == 404
    assert client.get("/api/customers", headers=b["headers"]).json() == []
    # cannot attach another tenant's customer to a document
    r = client.post("/api/documents", headers=b["headers"], json={
        "doc_type": "invoice", "customer_id": cust["id"],
        "lines": [{"description": "x", "quantity": 1, "unit_price": 1}]})
    assert r.status_code == 404
    # payment against other tenant's document
    assert client.post("/api/payments", headers=b["headers"],
                       json={"document_id": doc["id"], "amount": 1}).status_code == 404


def test_company_and_branding(client, owner):
    invalid_profiles = [
        {"email": "not-an-email"},
        {"brand_color": "red"},
        {"website": "javascript:alert(1)"},
        {"logo_url": "javascript:alert(1)"},
        {"currency": "US"},
        {"default_tax_rate": 101},
        {"unsupported_field": "value"},
        {"brand_color": ""},
        {"currency": ""},
        {"slug": ""},
    ]
    for payload in invalid_profiles:
        assert client.patch("/api/company", headers=owner["headers"],
                            json=payload).status_code == 422
    r = client.patch("/api/company", headers=owner["headers"], json={
        "brand_color": "#ff0000", "tax_id": "TAX1", "invoice_prefix": "ACME", "default_tax_rate": 7.5,
        "legal_name": "Acme Legal LLC", "website": "https://acme.example",
        "city": "Dubai", "country": "AE", "address": "Business Bay",
        "registration_number": "REG-100",
        "bank_details": "IBAN AE000000000000", "footer_text": "Thank you for your business",
    })
    assert r.status_code == 200 and r.json()["invoice_prefix"] == "ACME"
    assert r.json()["legal_name"] == "Acme Legal LLC"
    assert r.json()["website"] == "https://acme.example" and r.json()["city"] == "Dubai"
    assert r.json()["registration_number"] == "REG-100"
    assert r.json()["bank_details"] == "IBAN AE000000000000"
    assert r.json()["footer_text"] == "Thank you for your business"
    assert r.json()["default_tax_rate"] == 7.5
    default_tax_customer = make_customer(client, owner["headers"], name="Default VAT customer")
    default_tax_doc = client.post("/api/documents", headers=owner["headers"], json={
        "doc_type": "invoice", "customer_id": default_tax_customer["id"],
        "lines": [{"description": "Default VAT line", "quantity": 1, "unit_price": 100}],
    })
    assert default_tax_doc.status_code == 201
    assert default_tax_doc.json()["tax_total"] == 7.5
    branding = client.get("/api/company/branding", headers=owner["headers"]).json()
    assert branding["brand_color"] == "#ff0000"
    tax_settings = client.get("/api/tax/settings", headers=owner["headers"]).json()
    assert tax_settings["tax_id"] == "TAX1" and tax_settings["country"] == "AE"
    customer = make_customer(client, owner["headers"])
    invoice = make_invoice(client, owner["headers"], customer["id"])
    xml = ET.fromstring(client.get(f"/api/documents/{invoice['id']}/ubl",
                                   headers=owner["headers"]).content)
    ns = {"cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
          "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"}
    supplier_party = xml.find("cac:AccountingSupplierParty/cac:Party", ns)
    assert supplier_party.find("cac:PartyLegalEntity/cbc:RegistrationName", ns).text == "Acme Legal LLC"
    assert supplier_party.find("cac:PartyLegalEntity/cbc:CompanyID", ns).text == "REG-100"
    assert supplier_party.find("cac:PostalAddress/cbc:CityName", ns).text == "Dubai"
    assert supplier_party.find("cac:Country/cbc:IdentificationCode", ns) is None
    assert supplier_party.find("cac:PostalAddress/cac:Country/cbc:IdentificationCode", ns).text == "AE"
    assert supplier_party.find("cbc:WebsiteURI", ns).text == "https://acme.example"
    pdf = client.get(f"/api/documents/{invoice['id']}/pdf", headers=owner["headers"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert b"/FontFile2" in pdf.content


def test_crud_customers_suppliers_catalog(client, owner):
    h = owner["headers"]
    cust = make_customer(client, h, credit_limit=5000, payment_terms_days=14)
    assert cust["balance"] == 0 and cust["credit_limit"] == 5000
    r = client.patch(f"/api/customers/{cust['id']}", headers=h, json={"notes": "vip"})
    assert r.json()["notes"] == "vip"
    sup = client.post("/api/suppliers", headers=h, json={"name": "Supplier 1"}).json()
    assert client.get(f"/api/suppliers/{sup['id']}", headers=h).status_code == 200
    item = client.post("/api/catalog", headers=h, json={
        "name": "Consulting", "sku": "C1", "price": 50, "tax_rate": 5, "type": "service"})
    assert item.status_code == 201 and item.json()["price"] == 50
    assert client.delete(f"/api/catalog/{item.json()['id']}", headers=h).json()["ok"]
    assert client.delete(f"/api/suppliers/{sup['id']}", headers=h).json()["ok"]



def test_rejects_invalid_invoice_amounts_and_cross_tenant_catalog_items(client):
    a, b = register(client), register(client)
    item = client.post("/api/catalog", headers=a["headers"],
                       json={"name": "Private item", "price": 10}).json()
    foreign = client.post("/api/documents", headers=b["headers"], json={
        "doc_type": "invoice",
        "lines": [{"description": "x", "quantity": 1, "unit_price": 10,
                   "catalog_item_id": item["id"]}]})
    assert foreign.status_code == 404
    other_invoice = make_invoice(client, a["headers"])
    foreign_source = client.post("/api/documents", headers=b["headers"], json={
        "doc_type": "invoice", "source_document_id": other_invoice["id"],
        "lines": [{"description": "x", "quantity": 1, "unit_price": 10}]})
    assert foreign_source.status_code == 404
    for field in ("customer_id", "supplier_id"):
        for invalid_id in (0, "not-an-id"):
            response = client.post("/api/documents", headers=b["headers"], json={
                "doc_type": "invoice", field: invalid_id,
                "lines": [{"description": "x", "quantity": 1, "unit_price": 10}]})
            assert response.status_code == 422, (field, invalid_id, response.text)

    invalid_payloads = [
        {"currency": "US", "lines": [{"description": "x", "quantity": 1, "unit_price": 10}]},
        {"language": "de", "lines": [{"description": "x", "quantity": 1, "unit_price": 10}]},
        {"lines": [{"description": "x", "quantity": 0, "unit_price": 10}]},
        {"lines": [{"description": "x", "quantity": -1, "unit_price": 10}]},
        {"lines": [{"description": "x", "quantity": "NaN", "unit_price": 10}]},
        {"lines": [{"description": "x", "quantity": 1, "unit_price": -1}]},
        {"lines": [{"description": "x", "quantity": 1, "unit_price": "Infinity"}]},
        {"lines": [{"description": "x", "quantity": 1, "unit_price": 10, "tax_rate": 101}]},
        {"lines": [{"description": "x", "quantity": 1, "unit_price": 10, "discount_percent": 101}]},
        {"discount_percent": -1, "lines": [{"description": "x", "quantity": 1, "unit_price": 10}]},
        {"discount_percent": 100.01, "lines": [{"description": "x", "quantity": 1, "unit_price": 10}]},
        {"shipping": -1, "lines": [{"description": "x", "quantity": 1, "unit_price": 10}]},
        {"shipping": "NaN", "lines": [{"description": "x", "quantity": 1, "unit_price": 10}]},
    ]
    for payload in invalid_payloads:
        response = client.post("/api/documents", headers=b["headers"],
                               json={"doc_type": "invoice", **payload})
        assert response.status_code == 422, (payload, response.text)

def test_calculations_tax_discount_shipping(client, owner):
    h = owner["headers"]
    doc = make_invoice(client, h, issue=False, discount_percent=10, shipping=20, lines=[
        {"description": "A", "quantity": 2, "unit_price": 100, "tax_rate": 10,
         "discount_percent": 0},
        {"description": "B", "quantity": 1, "unit_price": 50, "tax_rate": 0,
         "discount_percent": 20}])
    # subtotal 200+40=240; doc discount 10% -> 216; tax 200*.9*.10=18; total 216+18+20=254
    assert doc["subtotal"] == 240 and doc["tax_total"] == 18 and doc["total"] == 254
    xml = ET.fromstring(client.get(f"/api/documents/{doc['id']}/ubl", headers=h).content)
    ns = {"cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
          "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"}
    monetary = xml.find("cac:LegalMonetaryTotal", ns)
    assert monetary.find("cbc:LineExtensionAmount", ns).text == "240.00"
    assert monetary.find("cbc:AllowanceTotalAmount", ns).text == "24.00"
    assert monetary.find("cbc:ChargeTotalAmount", ns).text == "20.00"
    assert monetary.find("cbc:TaxExclusiveAmount", ns).text == "236.00"
    assert monetary.find("cbc:TaxInclusiveAmount", ns).text == "254.00"
    assert monetary.find("cbc:PayableAmount", ns).text == "254.00"


def test_tax_inclusive_and_reverse_charge(client, owner):
    h = owner["headers"]
    client.put("/api/tax/settings", headers=h,
               json={"tax_inclusive": True, "rates": [{"name": "VAT", "rate": 10}]})
    doc = make_invoice(client, h, issue=False, lines=[
        {"description": "A", "quantity": 1, "unit_price": 110, "tax_rate": 10}])
    assert doc["subtotal"] == 100 and doc["tax_total"] == 10 and doc["total"] == 110
    inclusive_xml = ET.fromstring(client.get(
        f"/api/documents/{doc['id']}/ubl", headers=h).content)
    ns = {"cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
          "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"}
    assert inclusive_xml.find("cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount", ns).text == "100.00"
    assert inclusive_xml.find("cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount", ns).text == "10.00"
    client.put("/api/tax/settings", headers=h,
               json={"tax_inclusive": False, "reverse_charge": True})
    doc2 = make_invoice(client, h, issue=False, lines=[
        {"description": "A", "quantity": 1, "unit_price": 100, "tax_rate": 10}])
    assert doc2["tax_total"] == 0 and doc2["total"] == 100
    reverse_xml = ET.fromstring(client.get(
        f"/api/documents/{doc2['id']}/ubl", headers=h).content)
    reverse_category = reverse_xml.find("cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID", ns)
    assert reverse_category is not None and reverse_category.text == "AE"


def test_numbering_sequences_per_type_and_company(client):
    a, b = register(client), register(client)
    i1 = make_invoice(client, a["headers"])
    i2 = make_invoice(client, a["headers"])
    q = client.post("/api/documents", headers=a["headers"], json={
        "doc_type": "quotation", "lines": [{"description": "x", "quantity": 1, "unit_price": 1}]})
    q = client.post(f"/api/documents/{q.json()['id']}/issue", headers=a["headers"]).json()
    other = make_invoice(client, b["headers"])
    assert i1["number"].endswith("-0001") and i2["number"].endswith("-0002")
    assert q["number"].startswith("QUO-") and q["number"].endswith("-0001")
    assert other["number"].endswith("-0001")  # independent sequence per company
    # issue is idempotent
    again = client.post(f"/api/documents/{i1['id']}/issue", headers=a["headers"]).json()
    assert again["number"] == i1["number"]


def test_issued_immutable_and_credit_note_path(client, owner):
    h = owner["headers"]
    cust = make_customer(client, h)
    doc = make_invoice(client, h, cust["id"])
    r = client.patch(f"/api/documents/{doc['id']}", headers=h, json={"shipping": 99})
    assert r.status_code == 409
    r = client.patch(f"/api/documents/{doc['id']}", headers=h, json={"notes": "ok"})
    assert r.status_code == 200
    assert client.delete(f"/api/documents/{doc['id']}", headers=h).status_code == 409
    cn = client.post(f"/api/documents/{doc['id']}/convert", headers=h,
                     json={"target_type": "credit_note"})
    assert cn.status_code == 201 and cn.json()["doc_type"] == "credit_note"
    assert cn.json()["source_document_id"] == doc["id"]







def test_customer_balances_are_separated_by_currency(client, owner):
    h = owner["headers"]
    customer = make_customer(client, h, name="Multi currency customer")
    make_invoice(client, h, customer["id"])
    euro = client.post("/api/documents", headers=h, json={
        "doc_type": "invoice", "customer_id": customer["id"], "currency": "EUR",
        "lines": [{"description": "Euro service", "quantity": 1, "unit_price": 50, "tax_rate": 0}]})
    assert euro.status_code == 201
    assert client.post(f"/api/documents/{euro.json()['id']}/issue", headers=h).status_code == 200
    result = client.get(f"/api/customers/{customer['id']}", headers=h).json()
    assert result["outstanding"] == 110
    assert result["balances_by_currency"]["USD"]["outstanding"] == 110
    assert result["balances_by_currency"]["EUR"]["outstanding"] == 50


def test_supplier_balances_include_purchase_payments_without_mixing_currencies(client, owner):
    h = owner["headers"]
    supplier = client.post("/api/suppliers", headers=h,
                           json={"name": "Currency supplier"}).json()
    usd_purchase = client.post("/api/purchases", headers=h, json={
        "supplier_id": supplier["id"], "amount": 100, "tax_amount": 10,
        "currency": "USD"}).json()
    assert client.post(f"/api/purchases/{usd_purchase['id']}/pay", headers=h,
                       json={"amount": 20}).status_code == 200
    client.post("/api/purchases", headers=h, json={
        "supplier_id": supplier["id"], "amount": 50, "tax_amount": 0,
        "currency": "EUR"})
    result = client.get(f"/api/suppliers/{supplier['id']}", headers=h).json()
    assert result["currency"] == "USD" and result["outstanding"] == 90
    assert result["balances_by_currency"]["USD"]["outstanding"] == 90
    assert result["balances_by_currency"]["EUR"]["outstanding"] == 50


def test_supplier_invoice_ubl_party_orientation_and_payment_boundary(client, owner):
    h = owner["headers"]
    supplier = client.post("/api/suppliers", headers=h, json={
        "name": "Northwind Supplies", "tax_id": "SUP-001", "address": "Warehouse Road"}).json()
    customer = make_customer(client, h, name="Ambiguous customer")
    ambiguous = client.post("/api/documents", headers=h, json={
        "doc_type": "invoice", "supplier_id": supplier["id"],
        "customer_id": customer["id"],
        "lines": [{"description": "x", "quantity": 1, "unit_price": 1}]})
    assert ambiguous.status_code == 422
    invoice = client.post("/api/documents", headers=h, json={
        "doc_type": "invoice", "supplier_id": supplier["id"],
        "lines": [{"description": "Materials", "quantity": 1, "unit_price": 100, "tax_rate": 5}]})
    assert invoice.status_code == 201
    issued = client.post(f"/api/documents/{invoice.json()['id']}/issue", headers=h)
    assert issued.status_code == 200
    xml = ET.fromstring(client.get(
        f"/api/documents/{invoice.json()['id']}/ubl", headers=h).content)
    ns = {"cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
          "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"}
    supplier_name = xml.find(
        "cac:AccountingSupplierParty/cac:Party/cac:PartyName/cbc:Name", ns).text
    company = client.get("/api/company", headers=h).json()
    customer_name = xml.find(
        "cac:AccountingCustomerParty/cac:Party/cac:PartyName/cbc:Name", ns).text
    assert supplier_name == "Northwind Supplies" and customer_name == company["name"]
    assert client.post("/api/payments", headers=h, json={
        "document_id": invoice.json()["id"], "amount": 1}).status_code == 409
    customer = make_customer(client, h, name="Output tax customer")
    make_invoice(client, h, customer["id"])
    euro_supplier_invoice = client.post("/api/documents", headers=h, json={
        "doc_type": "invoice", "supplier_id": supplier["id"], "currency": "EUR",
        "lines": [{"description": "Imported goods", "quantity": 1, "unit_price": 100, "tax_rate": 10}]})
    assert euro_supplier_invoice.status_code == 201
    assert client.post(f"/api/documents/{euro_supplier_invoice.json()['id']}/issue",
                       headers=h).status_code == 200
    tax_report = client.get("/api/reports/tax", headers=h).json()
    assert tax_report["totals"]["USD"]["output_tax"] == 10
    assert tax_report["totals"]["USD"]["input_tax"] == 5
    assert tax_report["totals"]["USD"]["net_tax"] == 5
    assert tax_report["totals"]["EUR"]["output_tax"] == 0
    assert tax_report["totals"]["EUR"]["input_tax"] == 10
    assert tax_report["totals"]["EUR"]["net_tax"] == -10


def test_credit_and_debit_notes_adjust_receivables_and_aging_reports(client, owner):
    h = owner["headers"]
    customer = make_customer(client, h, name="Balance customer")
    due_date = (date.today() - timedelta(days=40)).isoformat()
    invoice = make_invoice(client, h, customer["id"], due_date=due_date)
    incoming_payment = client.post("/api/payments", headers=h, json={
        "document_id": invoice["id"], "amount": 50})
    assert incoming_payment.status_code == 201

    credit = client.post("/api/documents", headers=h, json={
        "doc_type": "credit_note", "source_document_id": invoice["id"],
        "lines": [{"description": "Credit", "quantity": 1, "unit_price": 40, "tax_rate": 0}]})
    assert credit.status_code == 201
    assert client.post(f"/api/documents/{credit.json()['id']}/issue", headers=h).status_code == 200

    debit = client.post("/api/documents", headers=h, json={
        "doc_type": "debit_note", "source_document_id": invoice["id"],
        "lines": [{"description": "Debit", "quantity": 1, "unit_price": 20, "tax_rate": 0}]})
    assert debit.status_code == 201
    assert client.post(f"/api/documents/{debit.json()['id']}/issue", headers=h).status_code == 200

    customer_out = client.get(f"/api/customers/{customer['id']}", headers=h).json()
    assert customer_out["outstanding"] == 40 and customer_out["overdue"] == 20
    aging = client.get("/api/reports/aging", headers=h).json()
    row = next(item for item in aging["rows"] if item["customer_id"] == customer["id"])
    assert row["total"] == 40 and row["days_31_60"] == 20 and row["current"] == 20
    summary = client.get("/api/analytics/summary", headers=h).json()
    assert summary["currencies"]["USD"]["outstanding"] == 40
    assert summary["currencies"]["USD"]["overdue"] == 20
    sales = client.get("/api/reports/sales", headers=h).json()
    assert sales["totals"]["USD"]["total"] == 90

    customer_payment_attempt = client.post("/api/payments", headers=h, json={
        "document_id": credit.json()["id"], "amount": 1})
    assert customer_payment_attempt.status_code == 409
    partial_refund = client.post(f"/api/credit-notes/{credit.json()['id']}/refund",
                                 headers=h, json={"amount": 10, "method": "bank_transfer"})
    assert partial_refund.status_code == 200
    assert partial_refund.json()["document"]["status"] == "partially_refunded"
    assert partial_refund.json()["payment"]["status"] == "refunded"
    updated_customer = client.get(f"/api/customers/{customer['id']}", headers=h).json()
    assert updated_customer["outstanding"] == 50 and updated_customer["overdue"] == 30
    final_refund = client.post(f"/api/credit-notes/{credit.json()['id']}/refund",
                               headers=h, json={"amount": 30})
    assert final_refund.status_code == 200
    assert final_refund.json()["document"]["status"] == "refunded"
    fully_refunded_customer = client.get(f"/api/customers/{customer['id']}", headers=h).json()
    assert fully_refunded_customer["outstanding"] == 80
    net_summary = client.get("/api/analytics/summary", headers=h).json()
    assert net_summary["currencies"]["USD"]["collected"] == 10
    collections = client.get("/api/reports/collections", headers=h).json()
    assert collections["totals"]["USD"]["collected"] == 10


def test_credit_notes_require_source_invoice_and_cannot_overcredit(client, owner):
    h = owner["headers"]
    source_customer = make_customer(client, h, name="Source customer")
    invoice = make_invoice(client, h, source_customer["id"])
    no_source = client.post("/api/documents", headers=h, json={
        "doc_type": "credit_note",
        "lines": [{"description": "Credit", "quantity": 1, "unit_price": 10}]})
    assert no_source.status_code == 422
    other_customer = make_customer(client, h, name="Different customer")
    mismatched_customer = client.post("/api/documents", headers=h, json={
        "doc_type": "credit_note", "source_document_id": invoice["id"],
        "customer_id": other_customer["id"],
        "lines": [{"description": "Credit", "quantity": 1, "unit_price": 10}]})
    assert mismatched_customer.status_code == 422
    mismatched_currency = client.post("/api/documents", headers=h, json={
        "doc_type": "credit_note", "source_document_id": invoice["id"], "currency": "EUR",
        "lines": [{"description": "Credit", "quantity": 1, "unit_price": 10}]})
    assert mismatched_currency.status_code == 422
    foreign = register(client)
    foreign_invoice = make_invoice(client, foreign["headers"])
    cross_tenant = client.post("/api/documents", headers=h, json={
        "doc_type": "credit_note", "source_document_id": foreign_invoice["id"],
        "lines": [{"description": "Credit", "quantity": 1, "unit_price": 10}]})
    assert cross_tenant.status_code == 404

    credit = client.post(f"/api/documents/{invoice['id']}/convert", headers=h,
                         json={"target_type": "credit_note"}).json()
    issued = client.post(f"/api/documents/{credit['id']}/issue", headers=h)
    assert issued.status_code == 200
    assert client.patch(f"/api/documents/{invoice['id']}", headers=h,
                        json={"status": "cancelled"}).status_code == 409
    assert client.post(f"/api/credit-notes/{credit['id']}/refund", headers=h,
                       json={"amount": 1}).status_code == 409  # No source invoice payment was received.
    second = client.post(f"/api/documents/{invoice['id']}/convert", headers=h,
                         json={"target_type": "credit_note"}).json()
    over_credit = client.post(f"/api/documents/{second['id']}/issue", headers=h)
    assert over_credit.status_code == 422


def test_duplicate_and_convert_quotation(client, owner):
    h = owner["headers"]
    q = client.post("/api/documents", headers=h, json={
        "doc_type": "quotation",
        "lines": [{"description": "x", "quantity": 3, "unit_price": 10}]}).json()
    inv = client.post(f"/api/documents/{q['id']}/convert", headers=h,
                      json={"target_type": "invoice"}).json()
    assert inv["doc_type"] == "invoice" and inv["total"] == 30 and inv["status"] == "draft"
    dup = client.post(f"/api/documents/{inv['id']}/duplicate", headers=h).json()
    assert dup["id"] != inv["id"] and dup["total"] == 30




def test_payment_list_includes_document_and_customer_context(client, owner):
    h = owner["headers"]
    customer = make_customer(client, h, name="Payment customer")
    invoice = make_invoice(client, h, customer["id"])
    payment = client.post("/api/payments", headers=h, json={
        "document_id": invoice["id"], "amount": 25, "method": "bank_transfer"})
    assert payment.status_code == 201
    rows = client.get("/api/payments", headers=h).json()
    row = next(item for item in rows if item["id"] == payment.json()["id"])
    assert row["document_number"] == invoice["number"]
    assert row["customer_name"] == "Payment customer"


def test_purchase_validation_and_paid_record_protection(client, owner):
    h = owner["headers"]
    foreign = register(client)
    foreign_supplier = client.post("/api/suppliers", headers=foreign["headers"],
                                   json={"name": "Foreign supplier"}).json()
    invalid = [
        {"amount": -1},
        {"amount": "NaN"},
        {"amount": "Infinity"},
        {"amount": "1000000000000"},
        {"amount": 100, "tax_amount": -1},
        {"amount": 100, "tax_amount": "Infinity"},
        {"amount": 100, "tax_amount": 999999999999},
        {"amount": 100, "supplier_id": foreign_supplier["id"]},
    ]
    for payload in invalid:
        response = client.post("/api/purchases", headers=h, json=payload)
        assert response.status_code in (404, 422), (payload, response.text)

    created = client.post("/api/purchases", headers=h, json={
        "number": "PUR-001", "amount": 100, "tax_amount": 10,
        "status": "paid"}).json()
    assert created["status"] == "unpaid" and created["total"] == 110
    assert created["supplier_name"] is None
    for invalid_amount in ("NaN", "Infinity", "not-a-number", -1):
        invalid_payment = client.post(
            f"/api/purchases/{created['id']}/pay", headers=h,
            json={"amount": invalid_amount})
        assert invalid_payment.status_code == 422
    assert client.post(f"/api/purchases/{created['id']}/pay", headers=h,
                       json={"amount": 1, "method": "crypto"}).status_code == 422
    paid = client.post(f"/api/purchases/{created['id']}/pay", headers=h,
                       json={"amount": 20, "method": "bank_transfer", "reference": "BANK-001"})
    assert paid.status_code == 200 and paid.json()["balance_due"] == 90
    payment = paid.json()["payment"]
    assert payment["method"] == "bank_transfer" and payment["reference"] == "BANK-001"
    history = client.get(f"/api/purchases/{created['id']}/payments", headers=h).json()
    assert len(history) == 1 and history[0]["id"] == payment["id"]
    assert client.patch(f"/api/purchases/{created['id']}", headers=h,
                        json={"amount": 80}).status_code == 409
    note = client.patch(f"/api/purchases/{created['id']}", headers=h,
                        json={"notes": "Payment receipt attached"})
    assert note.status_code == 200 and note.json()["notes"] == "Payment receipt attached"
    refund = client.post(
        f"/api/purchases/{created['id']}/payments/{payment['id']}/refund", headers=h)
    assert refund.status_code == 200 and refund.json()["status"] == "unpaid"
    assert refund.json()["balance_due"] == 110
    assert client.post(
        f"/api/purchases/{created['id']}/payments/{payment['id']}/refund",
        headers=h).status_code == 409
    assert client.delete(f"/api/purchases/{created['id']}", headers=h).status_code == 409


def test_payments_partial_overpay_refund(client, owner):
    h = owner["headers"]
    cust = make_customer(client, h)
    doc = make_invoice(client, h, cust["id"])  # total 110
    assert client.post("/api/payments", headers=h,
                       json={"document_id": doc["id"], "amount": 200}).status_code == 422
    assert client.post("/api/payments", headers=h,
                       json={"document_id": doc["id"], "amount": "not-a-number"}).status_code == 422
    assert client.post("/api/payments", headers=h,
                       json={"document_id": doc["id"], "amount": "NaN"}).status_code == 422
    assert client.post("/api/payments", headers=h,
                       json={"document_id": doc["id"], "amount": 1, "method": "crypto"}).status_code == 422
    assert client.post("/api/payments", headers=h,
                       json={"document_id": doc["id"], "amount": 1, "reference": "R" * 256}).status_code == 422
    p = client.post("/api/payments", headers=h,
                    json={"document_id": doc["id"], "amount": 40, "method": "cash"})
    assert p.status_code == 201
    assert p.json()["document"]["status"] == "partially_paid"
    assert p.json()["document"]["balance_due"] == 70
    detail = client.get(f"/api/customers/{cust['id']}", headers=h).json()
    assert detail["outstanding"] == 70
    p2 = client.post("/api/payments", headers=h,
                     json={"document_id": doc["id"], "amount": 70}).json()
    assert p2["document"]["status"] == "paid"
    refund = client.post(f"/api/payments/{p2['id']}/refund", headers=h)
    assert refund.json()["status"] == "refunded"
    assert refund.json()["document"]["status"] == "partially_paid"
    assert client.post(f"/api/payments/{p2['id']}/refund", headers=h).status_code == 409


def test_send_records_log_honest_email(client, owner):
    h = owner["headers"]
    cust = make_customer(client, h)
    doc = make_invoice(client, h, cust["id"], issue=False)
    r = client.post(f"/api/documents/{doc['id']}/send", headers=h, json={})
    assert r.status_code == 200
    assert r.json()["email_sent"] is False  # SMTP unconfigured
    assert r.json()["document"]["status"] == "sent"
    assert r.json()["document"]["number"]  # auto-issued on send


def test_pdf_and_ubl_and_public_portal(client, owner):
    h = owner["headers"]
    cust = make_customer(client, h, tax_id="CUST-TAX")
    doc = make_invoice(client, h, cust["id"], notes="CUSTOMER VISIBLE NOTE")
    pdf = client.get(f"/api/documents/{doc['id']}/pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert b"/FontFile2" in pdf.content  # Unicode font is embedded, not replaced with Latin-1 question marks.
    client.patch("/api/company", headers=h, json={"name": "شركة النور"})
    arabic_customer = make_customer(client, h, name="عميل تجريبي")
    long_lines = [{"description": "خدمات استشارية ودعم فني", "quantity": 1,
                   "unit_price": 25, "tax_rate": 5} for _ in range(80)]
    arabic_doc = make_invoice(client, h, arabic_customer["id"], lines=long_lines,
                              language="ar")
    arabic_pdf = client.get(f"/api/documents/{arabic_doc['id']}/pdf", headers=h)
    assert arabic_pdf.status_code == 200 and b"/FontFile2" in arabic_pdf.content
    from io import BytesIO
    from pypdf import PdfReader
    assert len(PdfReader(BytesIO(arabic_pdf.content)).pages) >= 2  # Long invoices paginate.
    ubl = client.get(f"/api/documents/{doc['id']}/ubl", headers=h)
    root = ET.fromstring(ubl.content)
    assert root.tag.endswith("Invoice")
    ns = {"cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
          "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"}
    assert root.find("cbc:InvoiceTypeCode", ns).text == "380"
    assert root.find("cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount", ns) is not None
    assert root.find("cac:AccountingCustomerParty/cac:Party/cac:PartyTaxScheme", ns) is not None
    quotation = client.post("/api/documents", headers=h, json={
        "doc_type": "quotation",
        "lines": [{"description": "Quote", "quantity": 1, "unit_price": 10}]}).json()
    assert client.get(f"/api/documents/{quotation['id']}/ubl", headers=h).status_code == 422
    credit_note = client.post(f"/api/documents/{doc['id']}/convert", headers=h,
                              json={"target_type": "credit_note"}).json()
    credit_xml = client.get(f"/api/documents/{credit_note['id']}/ubl", headers=h)
    credit_root = ET.fromstring(credit_xml.content)
    assert credit_root.tag.endswith("CreditNote")
    source_reference = credit_root.find(
        "cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID", ns)
    assert source_reference is not None and source_reference.text == doc["number"]
    pub = client.get(f"/api/public/invoices/{doc['public_token']}")
    assert pub.status_code == 200 and pub.json()["document"]["number"] == doc["number"]
    public_document = pub.json()["document"]
    assert "public_token" not in public_document
    assert public_document["notes"] == "CUSTOMER VISIBLE NOTE"
    assert "CUSTOMER VISIBLE NOTE" in pub.text
    assert not {"id", "company_id", "customer_id", "supplier_id", "source_document_id", "recurring_id"} & set(public_document)
    assert "catalog_item_id" not in public_document["lines"][0]
    assert client.get(f"/api/public/invoices/{doc['public_token']}/pdf").content.startswith(b"%PDF")
    assert client.get("/api/public/invoices/not-a-token").status_code == 404
    draft = make_invoice(client, h, cust["id"], issue=False)
    assert client.get(f"/api/public/invoices/{draft['public_token']}").status_code == 404
    supplier = client.post("/api/suppliers", headers=h, json={"name": "Private Supplier"}).json()
    supplier_doc = client.post("/api/documents", headers=h, json={
        "doc_type": "invoice", "supplier_id": supplier["id"],
        "lines": [{"description": "Confidential purchase", "quantity": 1, "unit_price": 50}],
    }).json()
    assert client.post(f"/api/documents/{supplier_doc['id']}/issue", headers=h).status_code == 200
    assert client.get(f"/api/public/invoices/{supplier_doc['public_token']}").status_code == 404


def test_public_invoice_and_pdf_share_ip_rate_limit(client, owner, monkeypatch):
    import app.routers.admin as admin_router

    h = owner["headers"]
    customer = make_customer(client, h)
    doc = make_invoice(client, h, customer["id"], notes="Visible to customer")
    # Isolate this test from the process-wide limiter state populated by other tests.
    # The local counter still exercises the real shared key used by both endpoints.
    attempts = {}
    keys = []
    def isolated_rate_limit(key, limit=20, window=60):
        keys.append(key)
        attempts[key] = attempts.get(key, 0) + 1
        if attempts[key] > 1:
            from fastapi import HTTPException
            raise HTTPException(429, "Too many attempts; try again later")
    monkeypatch.setattr(admin_router, "rate_limit", isolated_rate_limit)
    public = client.get(f"/api/public/invoices/{doc['public_token']}")
    assert public.status_code == 200
    blocked_pdf = client.get(f"/api/public/invoices/{doc['public_token']}/pdf")
    assert blocked_pdf.status_code == 429
    assert keys[0] == keys[1] == f"public-invoice:{client.app.state.test_client_ip}" if hasattr(client.app.state, "test_client_ip") else keys[0] == keys[1]

def test_purchases_and_pay(client, owner):
    h = owner["headers"]
    sup = client.post("/api/suppliers", headers=h, json={"name": "S"}).json()
    p = client.post("/api/purchases", headers=h, json={
        "supplier_id": sup["id"], "number": "P1", "amount": 100, "tax_amount": 10,
        "category": "rent"}).json()
    assert p["total"] == 110 and p["status"] == "unpaid"
    paid = client.post(f"/api/purchases/{p['id']}/pay", headers=h, json={"amount": 50}).json()
    assert paid["status"] == "partially_paid" and paid["balance_due"] == 60
    paid = client.post(f"/api/purchases/{p['id']}/pay", headers=h, json={}).json()
    assert paid["status"] == "paid"



def test_automated_reminders_are_opt_in_for_new_tenants(client, owner):
    h = owner["headers"]
    settings = client.get("/api/reminders/settings", headers=h).json()
    assert settings["enabled"] is False and settings["max_reminders"] == 3
    customer = make_customer(client, h)
    make_invoice(client, h, customer["id"], due_date=date.today().isoformat())
    result = client.post("/api/reminders/run", headers=h).json()
    assert result["created"] == 0
    assert client.get("/api/reminders/logs", headers=h).json() == []


def test_reminders_dedupe(client, owner):
    h = owner["headers"]
    cust = make_customer(client, h)
    today = date.today()
    make_invoice(client, h, cust["id"], due_date=today.isoformat())
    client.put("/api/reminders/settings", headers=h,
               json={"enabled": True, "offsets_days": [0], "channel": "email",
                     "templates": {"en": "Pay {number} {amount} by {due_date}"}})
    first = client.post("/api/reminders/run", headers=h).json()
    second = client.post("/api/reminders/run", headers=h).json()
    assert first["created"] == 1 and second["created"] == 0
    logs = client.get("/api/reminders/logs", headers=h).json()
    assert len(logs) == 1 and logs[0]["email_sent"] is False
    # manual remind same day also dedupes against offset 0
    doc_id = logs[0]["document_id"]
    r = client.post(f"/api/documents/{doc_id}/remind", headers=h).json()
    assert r["created"] is False





def test_reminder_maximum_per_invoice_setting_is_enforced(client, owner):
    h = owner["headers"]
    customer = make_customer(client, h)
    make_invoice(client, h, customer["id"], due_date=date.today().isoformat())
    saved = client.put("/api/reminders/settings", headers=h, json={
        "enabled": True, "offsets_days": [0], "max_reminders": 0, "channel": "email"})
    assert saved.status_code == 200 and saved.json()["max_reminders"] == 0
    assert client.post("/api/reminders/run", headers=h).json()["created"] == 0
    assert client.get("/api/reminders/logs", headers=h).json() == []
    enabled = client.put("/api/reminders/settings", headers=h, json={"max_reminders": 1})
    assert enabled.status_code == 200 and enabled.json()["max_reminders"] == 1
    assert client.post("/api/reminders/run", headers=h).json()["created"] == 1
    assert client.post("/api/reminders/run", headers=h).json()["created"] == 0
    assert client.put("/api/reminders/settings", headers=h,
                      json={"max_reminders": 21}).status_code == 422
    assert client.put("/api/reminders/settings", headers=h,
                      json={"max_reminders": 1.5}).status_code == 422
    assert client.put("/api/reminders/settings", headers=h,
                      json={"enabled": "false"}).status_code == 422
    assert client.put("/api/reminders/settings", headers=h,
                      json={"offsets_days": [0, 1.5]}).status_code == 422
    assert client.put("/api/reminders/settings", headers=h,
                      json={"offsets_days": [366]}).status_code == 422


def test_reminder_catchup_sends_only_latest_missed_offset(client, owner):
    h = owner["headers"]
    customer = make_customer(client, h)
    due = (date.today() - timedelta(days=10)).isoformat()
    make_invoice(client, h, customer["id"], due_date=due)
    client.put("/api/reminders/settings", headers=h,
               json={"enabled": True, "offsets_days": [-3, 0, 7, 14], "channel": "email"})
    result = client.post("/api/reminders/run", headers=h).json()
    assert result["created"] == 1
    logs = client.get("/api/reminders/logs", headers=h).json()
    assert len(logs) == 1 and logs[0]["offset_days"] == 7


def test_failed_reminder_delivery_retries_after_24_hours(client, owner, db):
    h = owner["headers"]
    customer = make_customer(client, h)
    make_invoice(client, h, customer["id"], due_date=date.today().isoformat())
    client.put("/api/reminders/settings", headers=h,
               json={"enabled": True, "offsets_days": [0], "channel": "email"})
    first = client.post("/api/reminders/run", headers=h).json()
    assert first["created"] == 1
    from app.models import ReminderLog
    log = db.query(ReminderLog).filter_by(company_id=owner["company"]["id"]).one()
    log.created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=2)
    db.commit()
    retry = client.post("/api/reminders/run", headers=h).json()
    assert retry["created"] == 1
    logs = client.get("/api/reminders/logs", headers=h).json()
    assert len(logs) == 1 and logs[0]["status"] == "failed"
    immediate = client.post("/api/reminders/run", headers=h).json()
    assert immediate["created"] == 0



def test_recurring_monthly_anchor_preserves_end_of_month_and_day():
    from app.services import add_interval
    jan_31 = date(2024, 1, 31)
    feb_29 = add_interval(jan_31, "monthly", anchor_day=31, anchor_is_month_end=True)
    mar_31 = add_interval(feb_29, "monthly", anchor_day=31, anchor_is_month_end=True)
    assert feb_29 == date(2024, 2, 29) and mar_31 == date(2024, 3, 31)

    jan_30 = date(2024, 1, 30)
    feb_28 = add_interval(jan_30, "monthly", anchor_day=30, anchor_is_month_end=False)
    mar_30 = add_interval(feb_28, "monthly", anchor_day=30, anchor_is_month_end=False)
    assert feb_28 == date(2024, 2, 29) and mar_30 == date(2024, 3, 30)


def test_recurring_schedule_rejects_invalid_data_and_foreign_customers(client, owner):
    foreign = register(client)
    foreign_customer = make_customer(client, foreign["headers"])
    base = {"interval": "monthly", "lines": [
        {"description": "Subscription", "quantity": 1, "unit_price": 20}]}
    invalid = [
        {**base, "interval": "daily"},
        {**base, "doc_type": "not-a-document"},
        {**base, "doc_type": "credit_note"},
        {**base, "currency": "US"},
        {**base, "language": "de"},
        {**base, "name": "x" * 256},
        {**base, "due_days": -1},
        {**base, "due_days": 3651},
        {**base, "auto_issue": "false"},
        {**base, "lines": []},
        {**base, "lines": [{"description": "x", "quantity": 0, "unit_price": 20}]},
        {**base, "discount_percent": 101},
        {**base, "shipping": -1},
        {**base, "customer_id": foreign_customer["id"]},
    ]
    for payload in invalid:
        response = client.post("/api/recurring", headers=owner["headers"], json=payload)
        assert response.status_code in (404, 422), (payload, response.text)

    created = client.post("/api/recurring", headers=owner["headers"], json=base)
    assert created.status_code == 201, created.text
    invalid_patch = client.patch(
        f"/api/recurring/{created.json()['id']}", headers=owner["headers"],
        json={"lines": [{"description": "Bad", "quantity": -2, "unit_price": 10}]})
    assert invalid_patch.status_code == 422
    unchanged = client.get(
        f"/api/recurring/{created.json()['id']}", headers=owner["headers"]).json()
    assert unchanged["lines"][0]["quantity"] == 1


def test_recurring_run_idempotent(client, owner, db):
    h = owner["headers"]
    cust = make_customer(client, h)
    rec = client.post("/api/recurring", headers=h, json={
        "customer_id": cust["id"], "interval": "monthly",
        "next_date": date.today().isoformat(), "auto_issue": True,
        "lines": [{"description": "Subscription", "quantity": 1, "unit_price": 30,
                   "tax_rate": 0}]}).json()
    first = client.post(f"/api/recurring/{rec['id']}/run", headers=h)
    assert first.status_code == 201 and first.json()["created"] is True
    assert first.json()["document"]["status"] == "issued"
    generated = client.get(
        f"/api/documents/{first.json()['document']['id']}", headers=h).json()
    assert generated["issue_date"] == date.today().isoformat()
    from app.models import Document
    stored = db.query(Document).filter_by(id=generated["id"]).one()
    assert stored.recurring_id == rec["id"] and stored.recurring_period == date.today()
    second = client.post(f"/api/recurring/{rec['id']}/run", headers=h).json()
    assert second["created"] is False
    assert second["document"]["id"] == first.json()["document"]["id"]
    assert len(client.get("/api/documents", headers=h).json()) == 1


def invite_and_accept(client, owner_headers, email, role):
    inv = client.post("/api/team/invite", headers=owner_headers,
                      json={"email": email, "role": role})
    assert inv.status_code == 201, inv.text
    acc = client.post("/api/team/accept", json={
        "token": inv.json()["invite_token"], "password": "password123", "name": role})
    assert acc.status_code == 201, acc.text
    return {"Authorization": f"Bearer {acc.json()['access_token']}"}


def test_rbac_roles(client, owner, db):
    h = owner["headers"]
    from app.models import Company
    db.query(Company).filter_by(id=owner["company"]["id"]).update({"plan": "pro"})
    db.commit()
    cust = make_customer(client, h)
    doc = make_invoice(client, h, cust["id"])
    ro = invite_and_accept(client, h, "ro@test.com", "read_only")
    assert client.get("/api/documents", headers=ro).status_code == 200
    assert client.post("/api/customers", headers=ro, json={"name": "X"}).status_code == 403
    assert client.post("/api/payments", headers=ro,
                       json={"document_id": doc["id"], "amount": 1}).status_code == 403
    sales = invite_and_accept(client, h, "sales@test.com", "sales")
    assert client.get("/api/purchases", headers=sales).status_code == 403
    assert client.post("/api/purchases", headers=sales, json={"amount": 1}).status_code == 403
    assert client.get("/api/reports/tax", headers=sales).status_code == 403
    assert client.get("/api/tax/settings", headers=sales).status_code == 403
    calculation_settings = client.get("/api/tax/calculation-settings", headers=sales)
    assert calculation_settings.status_code == 200
    assert set(calculation_settings.json()) == {"rates", "tax_inclusive", "reverse_charge"}
    assert client.post("/api/customers", headers=sales, json={"name": "Lead"}).status_code == 201
    acct = invite_and_accept(client, h, "acct@test.com", "accountant")
    assert client.get("/api/purchases", headers=acct).status_code == 200
    assert client.get("/api/reports/tax", headers=acct).status_code == 200
    # non-admin cannot invite
    assert client.post("/api/team/invite", headers=sales,
                       json={"email": "x@test.com", "role": "sales"}).status_code == 403
    team = client.get("/api/team", headers=h).json()
    assert len(team["members"]) == 4

    admin_headers = invite_and_accept(client, h, "admin-role@test.com", "admin")
    invite_and_accept(client, h, "member-role@test.com", "accountant")
    updated_team = client.get("/api/team", headers=h).json()
    member = next(m for m in updated_team["members"] if m["email"] == "member-role@test.com")
    assert client.patch(f"/api/team/{member['id']}", headers=admin_headers,
                        json={"role": "owner"}).status_code == 403
    assert client.patch(f"/api/team/{member['id']}", headers=h,
                        json={"role": "owner"}).status_code == 200


def test_analytics_per_currency(client, owner):
    h = owner["headers"]
    cust = make_customer(client, h)
    usd = make_invoice(client, h, cust["id"], currency="USD")  # 110
    eur = make_invoice(client, h, cust["id"], currency="EUR",
                       lines=[{"description": "x", "quantity": 1, "unit_price": 50,
                               "tax_rate": 0}],
                       due_date=(date.today() - timedelta(days=5)).isoformat())
    client.post("/api/payments", headers=h, json={"document_id": usd["id"], "amount": 110})
    s = client.get("/api/analytics/summary", headers=h).json()
    assert s["currencies"]["USD"]["invoiced"] == 110
    assert s["currencies"]["USD"]["collected"] == 110
    assert s["currencies"]["USD"]["collection_rate"] == 100
    assert s["currencies"]["EUR"]["outstanding"] == 50
    assert s["currencies"]["EUR"]["overdue"] == 50
    assert s["top_customers"] and s["trend"] and s["recent_invoices"]
    assert "reminder_activity" in s
    # overdue status surfaces on the document itself
    assert client.get(f"/api/documents/{eur['id']}", headers=h).json()["status"] == "overdue"


def test_reports_and_csv(client, owner):
    h = owner["headers"]
    cust = make_customer(client, h, name='=HYPERLINK("https://example.invalid","Open")')
    doc = make_invoice(client, h, cust["id"],
                       due_date=(date.today() - timedelta(days=40)).isoformat())
    client.post("/api/payments", headers=h, json={"document_id": doc["id"], "amount": 10})
    credit_response = client.post("/api/documents", headers=h, json={
        "doc_type": "credit_note", "source_document_id": doc["id"], "customer_id": cust["id"],
        "lines": [{"description": "Partial credit", "quantity": 1, "unit_price": 20, "tax_rate": 0}],
    })
    assert credit_response.status_code == 201
    credit = credit_response.json()
    assert client.post(f"/api/documents/{credit['id']}/issue", headers=h).status_code == 200
    refund = client.post(f"/api/credit-notes/{credit['id']}/refund", headers=h,
                         json={"amount": 10})
    assert refund.status_code == 200
    client.post("/api/purchases", headers=h,
                json={"amount": 20, "tax_amount": 2, "category": "rent", "currency": "USD"})
    client.post("/api/purchases", headers=h,
                json={"amount": 5, "tax_amount": 0.5, "category": "rent", "currency": "EUR"})
    for name in ("sales", "purchases", "aging", "customer-balances",
                 "collections", "tax", "expenses"):
        r = client.get(f"/api/reports/{name}", headers=h)
        assert r.status_code == 200, name
        assert "rows" in r.json() and "totals" in r.json()
    sales = client.get("/api/reports/sales", headers=h).json()
    credit_row = next(row for row in sales["rows"] if row["doc_type"] == "credit_note")
    assert credit_row["total"] == -20 and credit_row["paid"] == -10
    assert credit_row["balance_due"] == -10
    assert sales["totals"]["USD"]["paid"] == 0
    collections = client.get("/api/reports/collections", headers=h).json()
    assert collections["totals"]["USD"]["collected"] == 0
    aging = client.get("/api/reports/aging", headers=h).json()
    assert aging["rows"][0]["days_31_60"] == 90
    assert aging["totals"]["USD"]["total"] == 90
    balances = client.get("/api/reports/customer-balances", headers=h).json()
    assert balances["totals"]["USD"]["total"] == 90
    expenses = client.get("/api/reports/expenses", headers=h).json()
    assert expenses["totals"]["USD"]["total"] == 22
    assert expenses["totals"]["EUR"]["total"] == 5.5
    tax = client.get("/api/reports/tax", headers=h).json()
    assert tax["totals"]["USD"]["output_tax"] == 10
    assert tax["totals"]["USD"]["input_tax"] == 2
    assert tax["totals"]["USD"]["net_tax"] == 8
    csv_r = client.get("/api/reports/sales", headers=h, params={"format": "csv"})
    assert "text/csv" in csv_r.headers["content-type"] and doc["number"] in csv_r.text
    assert csv_r.text.startswith("\ufeff")
    assert "'=HYPERLINK" in csv_r.text
    assert client.get("/api/reports/nope", headers=h).status_code == 404
    assert client.get("/api/reports/sales", headers=h,
                      params={"from": "2026-12-20", "to": "2026-12-01"}).status_code == 422
    assert client.get("/api/reports/sales", headers=h,
                      params={"format": "xml"}).status_code == 422
    assert client.get("/api/reports/sales", headers=h,
                      params={"from": "not-a-date"}).status_code == 422


def test_tax_compliance_status(client, owner):
    h = owner["headers"]
    status = client.get("/api/compliance/status", headers=h).json()
    assert status["completeness"] < 100 and "company_tax_id" in status["missing"]
    assert status["submissions"] == []
    assert status["adapters"][0]["submits_to_government"] is False
    invalid_settings = [
        {"rates": "VAT"},
        {"rates": [{"name": "VAT", "rate": 101}]},
        {"rates": [{"name": "VAT", "rate": "NaN"}]},
        {"rates": [{"name": "VAT", "rate": 5}, {"name": "vat", "rate": 7}]},
        {"required_fields": [""]},
        {"required_fields": ["unknown_field"]},
        {"tax_inclusive": "false"},
    ]
    for payload in invalid_settings:
        assert client.put("/api/tax/settings", headers=h, json=payload).status_code == 422
    client.patch("/api/company", headers=h,
                 json={"tax_id": "T1", "address": "Street", "country": "AE"})
    client.put("/api/tax/settings", headers=h,
               json={"country": "AE", "tax_id": "T1", "rates": [{"name": "VAT", "rate": 5}],
                     "required_fields": ["due_date"]})
    customer = make_customer(client, h, name="Tax validation customer")
    document = make_invoice(client, h, customer["id"], issue=False)
    assert client.post(f"/api/documents/{document['id']}/issue", headers=h).status_code == 200
    compliance = client.get("/api/compliance/status", headers=h).json()
    assert compliance["completeness"] == 100
    assert any("required field is missing: due_date" in item["error"]
               for item in compliance["validation_errors"])


def test_subscription_limits_and_change(client, owner):
    h = owner["headers"]
    sub = client.get("/api/subscription", headers=h).json()
    assert sub["plan"] == "free" and sub["limits"]["customers"] == 20
    assert sub["billing_configured"] is False
    plans = client.get("/api/plans").json()
    assert {p["id"] for p in plans} >= {"free", "pro"}
    for i in range(20):
        make_customer(client, h, name=f"C{i}")
    r = client.post("/api/customers", headers=h, json={"name": "One too many"})
    assert r.status_code == 402
    changed = client.post("/api/subscription/change", headers=h, json={"plan": "pro"})
    assert changed.status_code == 503
    assert client.get("/api/subscription", headers=h).json()["plan"] == "free"
    assert client.post("/api/customers", headers=h, json={"name": "Still over limit"}).status_code == 402


def test_invoice_monthly_limit(client, owner):
    h = owner["headers"]
    for _ in range(10):
        make_invoice(client, h, issue=False)
    r = client.post("/api/documents", headers=h, json={
        "doc_type": "invoice", "lines": [{"description": "x", "quantity": 1, "unit_price": 1}]})
    assert r.status_code == 402


def test_platform_admin(client):
    admin = register(client, email="platform@test.com")
    register(client)
    r = client.get("/api/platform/tenants", headers=admin["headers"])
    assert r.status_code == 200 and r.json()["count"] == 2
    assert "total" not in str(r.json()["tenants"][0])  # no tenant financial detail
    normal = register(client)
    assert client.get("/api/platform/tenants", headers=normal["headers"]).status_code == 403


def test_audit_logs(client, owner):
    h = owner["headers"]
    make_customer(client, h)
    logs = client.get("/api/audit-logs", headers=h).json()
    actions = {l["action"] for l in logs}
    assert "auth.register" in actions and "customers.create" in actions


def test_hostname_tenant_resolution(client):
    o = register(client, slug="acme-workspace")
    slug = o["company"]["slug"]
    ok = client.get("/api/auth/me", headers={**o["headers"], "Host": f"{slug}.localhost"})
    assert ok.status_code == 200
    missing = client.get("/api/auth/me",
                         headers={**o["headers"], "Host": "no-such-tenant.localhost"})
    assert missing.status_code == 404
    other = register(client)
    mismatch = client.get("/api/auth/me",
                          headers={**other["headers"], "Host": f"{slug}.localhost"})
    assert mismatch.status_code == 403


def test_team_member_updates_reject_coerced_booleans_and_self_lockout(client, owner):
    h = owner["headers"]
    owner_id = owner["user"]["id"]
    endpoint = f"/api/team/{owner_id}"

    # JSON values that Python would otherwise coerce to bool must not bypass
    # the company-owner protection.
    for invalid in (0, 1, "false", "true", None, [], {}):
        response = client.patch(endpoint, headers=h, json={"active": invalid})
        assert response.status_code == 422, (invalid, response.text)

    assert client.patch(endpoint, headers=h, json={"active": False}).status_code == 409
    assert client.patch(endpoint, headers=h, json={"unknown": "value"}).status_code == 422
    assert client.patch(endpoint, headers=h, json={}).status_code == 422

    admin_headers = invite_and_accept(client, h, "self-disable-admin@test.com", "admin")
    team = client.get("/api/team", headers=h).json()
    admin = next(m for m in team["members"] if m["email"] == "self-disable-admin@test.com")
    response = client.patch(f"/api/team/{admin['id']}", headers=admin_headers,
                            json={"active": False})
    assert response.status_code == 409
    assert client.get("/api/auth/me", headers=admin_headers).status_code == 200


def test_password_reset_endpoint_applies_ip_rate_limit(client, monkeypatch):
    from app.routers import auth

    calls = []

    def capture_rate_limit(key, limit=20, window=60):
        calls.append((key, limit, window))

    monkeypatch.setattr(auth, "rate_limit", capture_rate_limit)
    response = client.post("/api/auth/reset-password",
                           json={"token": "invalid-token", "password": "newpassword1"})
    assert response.status_code == 400
    assert calls == [("reset-password:testclient", 10, 60)]

def test_concurrent_refund_of_same_payment_is_idempotent_on_postgresql(client, owner):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    import pytest
    from fastapi.testclient import TestClient
    from app.db import engine
    from app.main import app

    if engine.dialect.name != "postgresql":
        pytest.skip("Row-lock concurrency is validated on PostgreSQL")

    headers = owner["headers"]
    customer = make_customer(client, headers)
    invoice = make_invoice(client, headers, customer["id"],
                           lines=[{"description": "Service", "quantity": 1,
                                   "unit_price": 100, "tax_rate": 0}])
    payment = client.post("/api/payments", headers=headers,
                          json={"document_id": invoice["id"], "amount": 40}).json()
    barrier = Barrier(2)

    def refund(_):
        with TestClient(app) as concurrent_client:
            barrier.wait(timeout=10)
            return concurrent_client.post(
                f"/api/payments/{payment['id']}/refund", headers=headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(refund, range(2)))

    assert sorted(response.status_code for response in responses) == [200, 409]
    final_invoice = client.get(f"/api/documents/{invoice['id']}", headers=headers).json()
    assert final_invoice["paid_amount"] == 0
    history = client.get("/api/payments", headers=headers,
                         params={"document_id": invoice["id"]}).json()
    assert len(history) == 1 and history[0]["status"] == "refunded"


def test_concurrent_credit_note_refunds_cannot_exceed_source_payments_on_postgresql(client, owner):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    import pytest
    from fastapi.testclient import TestClient
    from app.db import engine
    from app.main import app

    if engine.dialect.name != "postgresql":
        pytest.skip("Row-lock concurrency is validated on PostgreSQL")

    headers = owner["headers"]
    customer = make_customer(client, headers)
    invoice = make_invoice(client, headers, customer["id"],
                           lines=[{"description": "Service", "quantity": 1,
                                   "unit_price": 100, "tax_rate": 0}])
    payment = client.post("/api/payments", headers=headers,
                          json={"document_id": invoice["id"], "amount": 50})
    assert payment.status_code == 201

    credit_ids = []
    for description in ("Credit A", "Credit B"):
        created = client.post("/api/documents", headers=headers, json={
            "doc_type": "credit_note", "source_document_id": invoice["id"],
            "customer_id": customer["id"],
            "lines": [{"description": description, "quantity": 1,
                       "unit_price": 30, "tax_rate": 0}],
        })
        assert created.status_code == 201, created.text
        credit_id = created.json()["id"]
        issued = client.post(f"/api/documents/{credit_id}/issue", headers=headers)
        assert issued.status_code == 200, issued.text
        credit_ids.append(credit_id)

    barrier = Barrier(2)
    def refund(credit_id):
        with TestClient(app) as concurrent_client:
            barrier.wait(timeout=10)
            return concurrent_client.post(
                f"/api/credit-notes/{credit_id}/refund", headers=headers,
                json={"amount": 30})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(refund, credit_ids))

    assert sorted(response.status_code for response in responses) == [200, 409]
    refunded_amount = 0
    for credit_id in credit_ids:
        rows = client.get("/api/payments", headers=headers,
                          params={"document_id": credit_id}).json()
        refunded_amount += sum(float(row["amount"]) for row in rows
                               if row["status"] == "refunded")
    assert refunded_amount == 30
    source = client.get(f"/api/documents/{invoice['id']}", headers=headers).json()
    assert source["paid_amount"] == 50

def test_concurrent_recurring_manual_runs_create_one_invoice_on_postgresql(client, owner):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    import pytest
    from fastapi.testclient import TestClient
    from app.db import engine
    from app.main import app

    if engine.dialect.name != "postgresql":
        pytest.skip("Row-lock concurrency is validated on PostgreSQL")

    headers = owner["headers"]
    customer = make_customer(client, headers)
    schedule = client.post("/api/recurring", headers=headers, json={
        "customer_id": customer["id"], "interval": "monthly",
        "next_date": date.today().isoformat(), "auto_issue": True,
        "lines": [{"description": "Monthly service", "quantity": 1,
                   "unit_price": 25, "tax_rate": 0}],
    })
    assert schedule.status_code == 201, schedule.text
    recurring_id = schedule.json()["id"]
    barrier = Barrier(2)

    def run(_):
        with TestClient(app) as concurrent_client:
            barrier.wait(timeout=10)
            return concurrent_client.post(
                f"/api/recurring/{recurring_id}/run", headers=headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(run, range(2)))

    assert [response.status_code for response in responses] == [201, 201]
    payloads = [response.json() for response in responses]
    assert sorted(item["created"] for item in payloads) == [False, True]
    assert len({item["document"]["id"] for item in payloads}) == 1
    documents = client.get("/api/documents", headers=headers).json()
    generated = [doc for doc in documents if doc.get("recurring_id") == recurring_id]
    assert len(generated) == 1

def test_concurrent_purchase_payment_refund_is_idempotent_on_postgresql(client, owner):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    import pytest
    from fastapi.testclient import TestClient
    from app.db import engine
    from app.main import app

    if engine.dialect.name != "postgresql":
        pytest.skip("Row-lock concurrency is validated on PostgreSQL")

    headers = owner["headers"]
    purchase = client.post("/api/purchases", headers=headers, json={
        "amount": 100, "tax_amount": 0, "category": "services"})
    assert purchase.status_code == 201, purchase.text
    purchase_id = purchase.json()["id"]
    paid = client.post(f"/api/purchases/{purchase_id}/pay", headers=headers,
                       json={"amount": 40})
    assert paid.status_code == 200, paid.text
    payment_id = paid.json()["payment"]["id"]
    barrier = Barrier(2)

    def refund(_):
        with TestClient(app) as concurrent_client:
            barrier.wait(timeout=10)
            return concurrent_client.post(
                f"/api/purchases/{purchase_id}/payments/{payment_id}/refund",
                headers=headers, json={})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(refund, range(2)))

    assert sorted(response.status_code for response in responses) == [200, 409]
    final_purchase = client.get(f"/api/purchases/{purchase_id}", headers=headers).json()
    assert final_purchase["paid_amount"] == 0
    history = client.get(f"/api/purchases/{purchase_id}/payments", headers=headers).json()
    assert len(history) == 1 and history[0]["status"] == "refunded"
