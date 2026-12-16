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
