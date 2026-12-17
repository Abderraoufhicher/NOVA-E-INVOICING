from conftest import make_invoice, register


def test_document_numbers_are_sequential_and_tenant_scoped(client):
    first_tenant = register(client)
    second_tenant = register(client)

    first = make_invoice(client, first_tenant["headers"])
    second = make_invoice(client, first_tenant["headers"])
    other = make_invoice(client, second_tenant["headers"])

    assert first["number"].endswith("-0001")
    assert second["number"].endswith("-0002")
    assert other["number"] == first["number"]

def test_document_number_allocation_is_concurrent_safe_on_postgresql(client, owner):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date

    import pytest
    from app.db import SessionLocal, engine
    from app.models import Company, Document
    from app.services import assign_number

    if engine.dialect.name != "postgresql":
        pytest.skip("Row-lock concurrency is validated on PostgreSQL")

    company_id = owner["company"]["id"]

    def allocate(_):
        with SessionLocal() as session:
            company = session.get(Company, company_id)
            doc = Document(company_id=company_id, doc_type="invoice",
                           issue_date=date(2026, 1, 1))
            number = assign_number(session, company, doc)
            session.commit()
            return number

    with ThreadPoolExecutor(max_workers=8) as pool:
        numbers = list(pool.map(allocate, range(24)))

    assert len(numbers) == 24
    assert len(set(numbers)) == 24
    assert sorted(int(number.rsplit("-", 1)[1]) for number in numbers) == list(range(1, 25))
