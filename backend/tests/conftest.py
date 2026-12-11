"""Test muhiti: vaqtinchalik SQLite + media papka, dev rejimi, ma'lum test kalitlari."""
import os
import sys
import tempfile

import pytest

_TMP = tempfile.mkdtemp(prefix="hpdlp-test-")
os.environ.update({
    "HP_ENV": "dev",
    "DATABASE_URL": f"sqlite:///{_TMP}/test.db",
    "MEDIA_DIR": f"{_TMP}/media",
    "AGENT_API_KEY": "test-agent-key-0123456789abcdef",
    "SECRET_KEY": "test-secret-0123456789abcdef0123456789",
    "ADMIN_USERNAME": "admin",
    "ADMIN_PASSWORD": "AdminPass12345",
    "LICENSE_FILE": f"{_TMP}/none.key",
    "LICENSE_DEV_MAX_AGENTS": "50",
})
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.auth import login_limiter  # noqa: E402

AGENT = {"X-API-Key": os.environ["AGENT_API_KEY"]}


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _reset_limiter():
    login_limiter.reset()
    yield
    login_limiter.reset()


def login(client, user, pw):
    r = client.post("/api/v1/auth/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


@pytest.fixture(scope="session")
def admin(client):
    return login(client, "admin", "AdminPass12345")


@pytest.fixture(scope="session")
def users(client, admin):
    """Har rol uchun foydalanuvchi va token."""
    out = {}
    for role in ("operator", "auditor", "admin"):
        name = f"t_{role}"
        r = client.post("/api/v1/users", headers=admin, json={"username": name, "password": "StrongPass123", "role": role})
        assert r.status_code in (200, 400), r.text
        out[role] = login(client, name, "StrongPass123")
    out["superadmin"] = admin
    return out


@pytest.fixture(scope="session")
def agent(client):
    r = client.post("/api/v1/ingest/hello", headers=AGENT,
                    json={"agent_uid": "test-agent-uid-0001", "hostname": "PC-TEST", "os_name": "Windows 11", "agent_version": "0.6.3"})
    assert r.status_code == 200, r.text
    return "test-agent-uid-0001"
