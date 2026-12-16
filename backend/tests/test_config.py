import os
import re
import subprocess
import sys
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def run_config(overrides):
    env = os.environ.copy()
    env.update({
        "APP_ENV": "production",
        "DATABASE_URL": "postgresql+psycopg://nova:secret@localhost/nova",
        "REDIS_URL": "redis://localhost:6379/0",
        "JWT_SECRET": "test-production-secret-that-is-long-enough-123456789",
        "JWT_EXPIRE_MINUTES": "30",
        "BASE_DOMAIN": "example.com",
        "CORS_ORIGINS": "https://app.example.com",
    })
    env.pop("CORS_ORIGIN_REGEX", None)
    env.update(overrides)
    return subprocess.run(
        [sys.executable, "-c", "import app.config; print(app.config.CORS_ORIGIN_REGEX)"],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_production_rejects_sqlite_database():
    result = run_config({"DATABASE_URL": "sqlite:///./nova.db"})
    assert result.returncode != 0
    assert "Production requires PostgreSQL" in result.stderr


def test_production_requires_public_parent_domain():
    result = run_config({"BASE_DOMAIN": "localhost"})
    assert result.returncode != 0
    assert "public parent domain" in result.stderr


def test_production_cors_is_limited_to_https_tenant_subdomains():
    result = run_config({})
    assert result.returncode == 0, result.stderr
    origin_pattern = re.compile(result.stdout.strip().splitlines()[-1])
    assert origin_pattern.fullmatch("https://app.example.com")
    assert origin_pattern.fullmatch("https://tenant.example.com")
    assert not origin_pattern.fullmatch("http://tenant.example.com")
    assert not origin_pattern.fullmatch("https://tenant.untrusted.invalid")
