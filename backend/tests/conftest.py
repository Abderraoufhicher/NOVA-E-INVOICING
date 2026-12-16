import os, sys, itertools
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_nova.db")
os.environ.setdefault("PLATFORM_ADMIN_EMAILS", "platform@test.com")
os.environ.setdefault("JWT_SECRET", "test-secret")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi.testclient import TestClient
from app.db import Base, engine, SessionLocal
from app.main import app

_counter = itertools.count(1)


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db():
    session = SessionLocal()
    yield session
    session.close()


def register(client, email=None, company="Acme Co", **kw):
    n = next(_counter)
    email = email or f"user{n}@test.com"
    payload = {"email": email, "password": "password123", "name": "Owner",
               "company_name": f"{company} {n}", "currency": "USD", "language": "en"}
    payload.update(kw)
    r = client.post("/api/auth/register", json=payload)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"email": email, "headers": {"Authorization": f"Bearer {data['access_token']}"},
            "user": data["user"], "company": data["company"], "token": data["access_token"]}


@pytest.fixture()
def owner(client):
    return register(client)


def make_customer(client, headers, name="Client A", **kw):
    r = client.post("/api/customers", headers=headers,
                    json={"name": name, "email": "client@example.com", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def make_invoice(client, headers, customer_id=None, lines=None, issue=True, **kw):
    payload = {"doc_type": "invoice", "customer_id": customer_id,
               "lines": lines or [{"description": "Work", "quantity": 1,
                                   "unit_price": 100, "tax_rate": 10}], **kw}
    r = client.post("/api/documents", headers=headers, json=payload)
    assert r.status_code == 201, r.text
    doc = r.json()
    if issue:
        r = client.post(f"/api/documents/{doc['id']}/issue", headers=headers)
        assert r.status_code == 200, r.text
        doc = r.json()
    return doc
