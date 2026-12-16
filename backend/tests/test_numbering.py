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
