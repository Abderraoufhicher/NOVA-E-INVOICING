import base64, hashlib, hmac, json, secrets, time
from .config import JWT_SECRET, JWT_EXPIRE_MINUTES


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return "pbkdf2_sha256$200000$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iters, salt_b64, dk_b64 = stored.split("$")
        if algorithm != "pbkdf2_sha256" or not 100_000 <= int(iters) <= 2_000_000:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(base64.b64encode(dk).decode(), dk_b64)
    except (ValueError, TypeError):
        return False


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def create_jwt(user_id: int, company_id: int, role: str, auth_version: int = 0) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    now = int(time.time())
    payload = {"sub": str(user_id), "company_id": company_id, "role": role,
               "iat": now, "exp": now + JWT_EXPIRE_MINUTES * 60, "auth_version": auth_version}
    signing = f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}.{_b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    sig = hmac.new(JWT_SECRET.encode(), signing.encode(), hashlib.sha256).digest()
    return f"{signing}.{_b64url(sig)}"


def decode_jwt(token: str):
    try:
        if not isinstance(token, str) or len(token) > 8192:
            return None
        head, payload, sig = token.split(".")
        signing = f"{head}.{payload}"
        expected = _b64url(hmac.new(JWT_SECRET.encode(), signing.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(expected, sig):
            return None

        header = json.loads(base64.urlsafe_b64decode(head + "=" * (-len(head) % 4)))
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if not isinstance(header, dict) or header.get("alg") != "HS256" or header.get("typ") != "JWT":
            return None
        if not isinstance(data, dict):
            return None

        subject = data.get("sub")
        company_id = data.get("company_id")
        issued_at = data.get("iat")
        expires_at = data.get("exp")
        role = data.get("role")
        auth_version = data.get("auth_version")
        now = int(time.time())
        if not isinstance(subject, str) or not subject.isdecimal() or int(subject) <= 0:
            return None
        if type(company_id) is not int or company_id <= 0:
            return None
        if type(issued_at) is not int or type(expires_at) is not int:
            return None
        if issued_at > now + 60 or expires_at <= now or expires_at <= issued_at:
            return None
        if not isinstance(role, str) or not role:
            return None
        if type(auth_version) is not int or auth_version < 0:
            return None
        return data
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)
