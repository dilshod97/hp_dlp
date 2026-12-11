"""Funksional testlar: hujjat ichini o'qish, DLP, global qidiruv, litsenziya, seat limiti, Telegram."""
import base64
import json
import os
import shutil
import sys

import pytest

from conftest import AGENT

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests", "smoke"))
import make_fixtures  # noqa: E402

from app.extract import extract_document  # noqa: E402
from app.detection import scan_text  # noqa: E402
from app import licensing  # noqa: E402

HAS_TESSERACT = shutil.which("tesseract") is not None


@pytest.mark.parametrize("builder,name,method", [
    (lambda m: make_fixtures.docx([f"ARIZA {m}", "Maxfiy", "Pasport AA1234567"]), "a.docx", "docx"),
    (lambda m: make_fixtures.xlsx([f"Xarita {m}", "karta 8600 1234 5678 9012"]), "a.xlsx", "xlsx"),
    (lambda m: make_fixtures.text_pdf(f"Buyruq {m} maxfiy"), "a.pdf", "pdf"),
])
def test_extract_office_and_pdf(builder, name, method):
    text, m = extract_document(builder("MRK1"), name)
    assert m == method and "MRK1" in text


@pytest.mark.skipif(not HAS_TESSERACT, reason="tesseract o'rnatilmagan")
def test_extract_scanned_pdf_ocr():
    text, m = extract_document(make_fixtures.scanned_pdf(["BUYRUQ 4455", "Maxfiy hujjat"]), "skan.pdf")
    assert m == "ocr-pdf" and "4455" in text


def test_zip_bomb_like_member_is_skipped():
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<w:t>" + "A" * (31 * 1024 * 1024) + "</w:t>")
    text, m = extract_document(b.getvalue(), "bomb.docx")
    assert len(text) == 0          # 30 MB dan katta XML o'qilmaydi


def test_dlp_detection():
    hits = scan_text("Pasport AA1234567, karta 4111 1111 1111 1111, maxfiy", ["maxfiy"], True, True)
    kinds = {h["kind"] for h in hits}
    assert kinds == {"passport", "card", "keyword"}
    assert all("1234567" not in h["sample"] for h in hits)    # niqoblangan


def test_ingest_docx_detects_and_searchable(client, agent, admin):
    data = make_fixtures.docx(["ARIZA QIDIRUVTEST77", "Maxfiy hujjat", "Pasport AA7654321"])
    r = client.post("/api/v1/ingest/file", headers=AGENT,
                    data={"agent_uid": agent, "filename": "ariza.docx", "channel": "telegram",
                          "context_app": "Telegram.exe", "context_title": "Rahbariyat — Telegram"},
                    files={"file": ("ariza.docx", data, "application/octet-stream")})
    assert r.status_code == 200 and r.json()["extracted"] == "docx" and r.json()["detections"] >= 1
    s = client.get("/api/v1/search?q=QIDIRUVTEST77", headers=admin).json()
    hit = next(x for x in s["items"] if x["source"] == "file")
    assert "QIDIRUVTEST77" in (hit["snippet"] or "")
    # Telegram chatida fayl ko'rinadi
    chats = client.get("/api/v1/messenger/chats", headers=admin).json()
    assert any(c["chat"] == "Rahbariyat" and c["files"] >= 1 for c in chats)


def test_license_tamper_detected(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = Ed25519PrivateKey.generate()
    pub = base64.b64encode(k.public_key().public_bytes_raw()).decode()
    payload = {"license_id": "T-1", "org_name": "Test", "max_agents": 10, "features": [],
               "issued_at": "2026-01-01", "expires_at": "2099-01-01", "grace_days": 0, "hw_fingerprint": None}
    canon = json.dumps({k2: payload[k2] for k2 in licensing._SIGNED_FIELDS}, sort_keys=True,
                       separators=(",", ":"), ensure_ascii=False).encode()
    payload["sig"] = base64.b64encode(k.sign(canon)).decode()
    f = tmp_path / "l.key"
    f.write_text(json.dumps(payload))
    assert licensing.evaluate(str(f), pub).mode == "licensed"
    payload["max_agents"] = 9999
    f.write_text(json.dumps(payload))
    assert licensing.evaluate(str(f), pub).mode == "invalid"
