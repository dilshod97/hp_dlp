"""Xavfsizlik regress-testlari — audit topilmalari (C1, C2, H1-H5, M1-M3, L1-L4) tuzatilganini tasdiqlaydi."""
import base64
import hashlib
import io
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import pytest

from conftest import AGENT, login
from app.config import Settings, settings
from app import auth

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ---------- C1: standart sirlar bilan production'da ishga tushmaydi ----------
def test_production_refuses_default_secrets():
    s = Settings(hp_env="production", secret_key="dev-secret-change-me",
                 agent_api_key="dev-agent-key-change-me", admin_password="admin123")
    assert len(s.security_problems()) >= 3
    with pytest.raises(RuntimeError):
        s.enforce()


def test_production_accepts_strong_secrets():
    s = Settings(hp_env="production", secret_key="x" * 40, agent_api_key="y" * 32, admin_password="StrongAdmin2026")
    assert s.security_problems() == []
    s.enforce()


def test_dev_mode_only_warns():
    Settings(hp_env="dev", secret_key="dev-secret-change-me").enforce()   # xato bermaydi


# ---------- H2: /media ochiq emas, faqat imzolangan havola ----------
def _upload(client, agent_uid, name="hujjat.txt", data=b"maxfiy matn AA1234567", channel="usb"):
    r = client.post("/api/v1/ingest/file", headers=AGENT,
                    data={"agent_uid": agent_uid, "filename": name, "channel": channel},
                    files={"file": (name, data, "text/plain")})
    assert r.status_code == 200, r.text
    return r.json()


def test_media_not_public(client, agent, admin):
    saved = _upload(client, agent)["saved"]
    assert client.get(f"/media/files/{saved}").status_code == 404           # eski ochiq mount yo'q
    assert client.get(f"/api/v1/media/files/{saved}").status_code == 403    # imzosiz rad


def test_media_signed_url_and_tamper(client, agent, admin):
    _upload(client, agent, name="signed.txt")
    items = client.get("/api/v1/files?limit=5", headers=admin).json()["items"]
    f = next(x for x in items if x["filename"] == "signed.txt")
    assert f["url"].startswith("/api/v1/media/") and "&s=" in f["url"]
    r = client.get(f["url"])
    assert r.status_code == 200
    assert "attachment" in r.headers.get("content-disposition", "")         # matn/HTML brauzerda ochilmaydi
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert client.get(f["url"][:-3] + "AAA").status_code == 403              # imzo buzilgan
    path = f["url"].split("/api/v1/media/")[1].split("?")[0]
    sig_other = auth.sign_media("../../etc/passwd").split("?")[1]
    assert client.get(f"/api/v1/media/../../etc/passwd?{sig_other}").status_code in (403, 404)
    assert path


def test_media_expired_signature_rejected():
    assert not auth.verify_media("files/x", int(time.time()) - 10, "whatever")


# ---------- H4: rollar bo'yicha ruxsat ----------
CONTENT = ["/api/v1/events?limit=1", "/api/v1/files?limit=1", "/api/v1/screenshots?limit=1",
           "/api/v1/detections?limit=1", "/api/v1/search?q=x", "/api/v1/messenger/chats",
           "/api/v1/stats/app-usage", "/api/v1/stats/site-usage"]


@pytest.mark.parametrize("path", CONTENT)
def test_auditor_cannot_read_personal_content(client, users, path):
    assert client.get(path, headers=users["auditor"]).status_code == 403


@pytest.mark.parametrize("path", CONTENT)
def test_operator_can_read_content(client, users, path):
    assert client.get(path, headers=users["operator"]).status_code == 200


def test_auditor_reads_audit_operator_does_not(client, users):
    assert client.get("/api/v1/audit", headers=users["auditor"]).status_code == 200
    assert client.get("/api/v1/stats/overview", headers=users["auditor"]).status_code == 200
    assert client.get("/api/v1/audit", headers=users["operator"]).status_code == 403
    assert client.put("/api/v1/policy", headers=users["operator"], json={"keywords": "x"}).status_code == 403


def test_unauthenticated_api_closed(client):
    for p in ["/api/v1/events", "/api/v1/files", "/api/v1/messenger/chats", "/api/v1/audit"]:
        assert client.get(p).status_code == 401


# ---------- M1: token bekor qilinadi (o'chirilgan foydalanuvchi, parol almashishi) ----------
def test_deactivated_user_token_revoked(client, admin):
    client.post("/api/v1/users", headers=admin, json={"username": "t_revoke", "password": "StrongPass123", "role": "operator"})
    h = login(client, "t_revoke", "StrongPass123")
    assert client.get("/api/v1/events?limit=1", headers=h).status_code == 200
    uid = next(u["id"] for u in client.get("/api/v1/users", headers=admin).json() if u["username"] == "t_revoke")
    client.patch(f"/api/v1/users/{uid}", headers=admin, json={"active": False})
    assert client.get("/api/v1/events?limit=1", headers=h).status_code == 401


def test_password_change_revokes_old_token(client, admin):
    client.post("/api/v1/users", headers=admin, json={"username": "t_pwchg", "password": "StrongPass123", "role": "operator"})
    h = login(client, "t_pwchg", "StrongPass123")
    uid = next(u["id"] for u in client.get("/api/v1/users", headers=admin).json() if u["username"] == "t_pwchg")
    client.patch(f"/api/v1/users/{uid}", headers=admin, json={"password": "NewStrongPass456"})
    assert client.get("/api/v1/events?limit=1", headers=h).status_code == 401
    assert client.get("/api/v1/events?limit=1", headers=login(client, "t_pwchg", "NewStrongPass456")).status_code == 200


def test_role_change_takes_effect_immediately(client, admin):
    client.post("/api/v1/users", headers=admin, json={"username": "t_demote", "password": "StrongPass123", "role": "operator"})
    h = login(client, "t_demote", "StrongPass123")
    uid = next(u["id"] for u in client.get("/api/v1/users", headers=admin).json() if u["username"] == "t_demote")
    client.patch(f"/api/v1/users/{uid}", headers=admin, json={"role": "auditor"})
    assert client.get("/api/v1/events?limit=1", headers=h).status_code == 403


def test_forged_token_rejected(client):
    body = base64.urlsafe_b64encode(b'{"u":"admin","r":"superadmin","exp":9999999999}').decode().rstrip("=")
    assert client.get("/api/v1/events", headers={"Authorization": f"Bearer {body}.fakesig"}).status_code == 401


# ---------- M2: login cheklovi, audit, parol siyosati, xesh ----------
def test_login_rate_limited_and_audited(client, admin):
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "AdminPass12345"})
    assert r.status_code == 429 and "Retry-After" in r.headers
    audit = client.get("/api/v1/audit?limit=20", headers=admin).json()["items"]
    assert any(a["action"] == "login_failed" for a in audit)


def test_weak_password_rejected(client, admin):
    r = client.post("/api/v1/users", headers=admin, json={"username": "t_weak", "password": "123", "role": "operator"})
    assert r.status_code == 400 and "Parol" in r.json()["detail"]


def test_password_hash_strength_and_legacy():
    h = auth.hash_password("StrongPass123")
    assert h.startswith("pbkdf2_sha256$600000$") and auth.verify_password("StrongPass123", h)
    salt = os.urandom(16)
    legacy = salt.hex() + "$" + hashlib.pbkdf2_hmac("sha256", b"OldPass12345", salt, 200_000).hex()
    assert auth.verify_password("OldPass12345", legacy) and auth.needs_rehash(legacy)


# ---------- M3: saqlash muddati chegaralari ----------
def test_retention_bounds(client, admin):
    assert client.put("/api/v1/policy", headers=admin, json={"retention_days": 0}).status_code == 422
    assert client.put("/api/v1/policy", headers=admin, json={"retention_days": -100}).status_code == 422
    assert client.post("/api/v1/maintenance/cleanup?days=-1", headers=admin).status_code == 422


# ---------- H5 / H3: yuklama chegarasi, agent kaliti, kelajak sanasi ----------
def test_upload_size_limit(client, agent, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    r = client.post("/api/v1/ingest/file", headers=AGENT, data={"agent_uid": agent, "filename": "big.bin"},
                    files={"file": ("big.bin", b"0" * (2 * 1024 * 1024), "application/octet-stream")})
    assert r.status_code == 413


def test_wrong_agent_key_rejected(client):
    r = client.post("/api/v1/ingest/hello", headers={"X-API-Key": "wrong"},
                    json={"agent_uid": "zzzzzzzz-1", "hostname": "x"})
    assert r.status_code == 401


def test_future_timestamp_clamped(client, agent, admin):
    future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    client.post("/api/v1/ingest/events", headers=AGENT,
                json={"agent_uid": agent, "events": [{"type": "keyboard", "text": "kelajak-test-xyz", "occurred_at": future}]})
    ev = client.get("/api/v1/events?q=kelajak-test-xyz&limit=1", headers=admin).json()["items"][0]
    when = datetime.fromisoformat(ev["occurred_at"].replace("Z", "+00:00"))
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    assert when < datetime.now(timezone.utc) + timedelta(minutes=6)


# ---------- C2: imzolangan reliz ----------
def _keypair():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = Ed25519PrivateKey.generate()
    return k, base64.b64encode(k.public_key().public_bytes_raw()).decode()


def test_release_requires_valid_signature(client, admin, monkeypatch):
    priv, pub = _keypair()
    monkeypatch.setattr(settings, "release_pubkey", pub)
    exe = b"MZ" + os.urandom(2000)
    sha = hashlib.sha256(exe).hexdigest()
    up = lambda ver, sig, data=exe: client.post(  # noqa: E731
        "/api/v1/agent/releases", headers=admin, data={"version": ver, "signature": sig},
        files={"file": ("a.exe", data, "application/octet-stream")})
    assert up("1.0.0", "").status_code == 400                                       # imzosiz
    assert up("1.0.0", base64.b64encode(b"x" * 64).decode()).status_code == 400     # soxta imzo
    assert up("latest", "").status_code == 400                                      # noto'g'ri versiya
    assert up("1.0.1", "", data=b"<html>").status_code == 400                       # exe emas
    good = base64.b64encode(priv.sign(sha.encode())).decode()
    assert up("1.0.0", good).status_code == 200
    v = client.get("/api/v1/agent/version", headers=AGENT).json()
    assert v["signature"] == good and v["sha256"] == sha


def test_agent_updater_verifies_signature():
    sys.path.insert(0, os.path.join(ROOT, "agent"))
    from core import updater
    priv, pub = _keypair()
    sha = "ab" * 32
    good = base64.b64encode(priv.sign(sha.encode())).decode()
    assert updater.verify_signature(sha, good, pub)
    assert not updater.verify_signature("cd" * 32, good, pub)          # boshqa fayl
    _, other_pub = _keypair()
    assert not updater.verify_signature(sha, good, other_pub)           # boshqa kalit

    class FakeClient:
        def __init__(self, info): self.info, self.downloaded = info, False
        def get_latest_version(self): return self.info
        def download_update(self, url): self.downloaded = True; return b"x"
    # Kalit joylanmagan -> yangilanmaydi
    c = FakeClient({"version": "9.9.9", "sha256": sha, "signature": good, "url": "/api/v1/agent/download/9.9.9"})
    os.environ.pop("HP_RELEASE_PUBKEY", None)
    assert updater.check_and_update(c, "0.1.0") is False and not c.downloaded
    # Imzo noto'g'ri -> yuklab ham olinmaydi
    os.environ["HP_RELEASE_PUBKEY"] = pub
    c = FakeClient({"version": "9.9.9", "sha256": sha, "signature": base64.b64encode(b"y" * 64).decode(), "url": "/x"})
    assert updater.check_and_update(c, "0.1.0") is False and not c.downloaded
    os.environ.pop("HP_RELEASE_PUBKEY", None)


# ---------- L1/L2: headerlar ----------
def test_security_headers(client):
    r = client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"


def test_oversized_event_is_clipped_not_rejected(client, agent, admin):
    """Bitta juda uzun xabar butun paketni rad ettirmasligi (agent navbati tiqilmasligi) kerak."""
    r = client.post("/api/v1/ingest/events", headers=AGENT, json={"agent_uid": agent, "events": [
        {"type": "telegram", "text": "UZUNXABAR " + "x" * 80000, "severity": "high"},
        {"type": "keyboard", "text": "oddiy-xabar-778"}]})
    assert r.status_code == 200 and r.json()["accepted"] == 2
    ev = client.get("/api/v1/events?q=UZUNXABAR&limit=1", headers=admin).json()["items"][0]
    assert len(ev["text"]) == 50000 and ev["severity"] == "info"
