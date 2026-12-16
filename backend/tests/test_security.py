import base64
import json

from app.security import create_jwt, decode_jwt, hash_password, verify_password


def test_jwt_round_trip_and_rejects_malformed_tokens():
    token = create_jwt(7, 3, "owner")
    payload = decode_jwt(token)
    assert payload is not None
    assert payload["sub"] == "7"
    assert payload["company_id"] == 3
    assert decode_jwt("not-a-jwt") is None
    assert decode_jwt(token + "tampered") is None
    assert decode_jwt("") is None


def test_jwt_rejects_invalid_claim_types():
    token = create_jwt(7, 3, "owner")
    head, payload, signature = token.split(".")
    data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    data["company_id"] = "3"
    forged_payload = base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()
    assert decode_jwt(f"{head}.{forged_payload}.{signature}") is None


def test_password_hash_verification():
    stored = hash_password("correct horse battery staple")
    assert verify_password("correct horse battery staple", stored)
    assert not verify_password("incorrect", stored)
    assert not verify_password("password", "malformed")

import pytest
from fastapi import HTTPException

from app import deps
from conftest import register


def test_token_company_claim_must_match_database_user(client):
    owner = register(client)
    other_company = register(client)
    token = create_jwt(owner["user"]["id"], other_company["company"]["id"], "owner")
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_local_rate_limiter_enforces_limits_and_bounds_keys():
    original_redis = deps._redis
    deps._redis = None
    key = "test-rate-limit-security-suite"
    deps._rate.pop(key, None)
    try:
        deps.rate_limit(key, limit=2, window=60)
        deps.rate_limit(key, limit=2, window=60)
        with pytest.raises(HTTPException) as error:
            deps.rate_limit(key, limit=2, window=60)
        assert error.value.status_code == 429
    finally:
        deps._rate.pop(key, None)
        deps._redis = original_redis
