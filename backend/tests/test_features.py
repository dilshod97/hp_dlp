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


def test_messenger_structured_dedup_and_sent_file(client, agent, admin):
    """Web A (Telegram Air) xabarlari: yo'nalish, yuboruvchi; klaviatura takrori va fayl takrori yashiriladi."""
    chat = "Sinov chati WEBA"
    ev = [
        {"type": "telegram", "channel": "telegram", "app": "telegram_air.exe", "title": chat, "text": "Salom qalaysiz",
         "occurred_at": "2026-12-12T05:00:00+00:00",
         "details": {"chat": chat, "direction": "in", "msg_id": "1", "sender": "Ali", "source": "weba"}},
        {"type": "telegram", "channel": "telegram", "app": "telegram_air.exe", "title": chat, "text": "Yaxshi rahmat",
         "occurred_at": "2026-12-12T05:01:00+00:00",
         "details": {"chat": chat, "direction": "out", "msg_id": "2", "source": "weba"}},
        # xodim o'zi yozgan matn klaviaturadan ham keladi — panelda bir marta ko'rinishi kerak
        {"type": "keyboard", "app": "telegram_air.exe", "title": chat, "text": "Yaxshi  rahmat",
         "occurred_at": "2026-12-12T05:01:01+00:00", "details": {}},
        {"type": "telegram", "channel": "telegram", "app": "telegram_air.exe", "title": chat, "text": "hisobot.txt",
         "occurred_at": "2026-12-12T05:02:00+00:00",
         "details": {"chat": chat, "direction": "out", "msg_id": "3", "kind": "file", "source": "weba",
                     "files": [{"name": "hisobot.txt", "size": "1 KB"}]}},
    ]
    r = client.post("/api/v1/ingest/events", headers=AGENT, json={"agent_uid": agent, "events": ev})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/ingest/file", headers=AGENT,
                    data={"agent_uid": agent, "filename": "hisobot.txt", "channel": "telegram_out",
                          "context_app": "telegram_air.exe", "context_title": chat},
                    files={"file": ("hisobot.txt", b"oddiy hisobot matni", "text/plain")})
    assert r.status_code == 200, r.text
    aid = next(a["id"] for a in client.get("/api/v1/agents?limit=200", headers=admin).json()["items"] if a["hostname"] == "PC-TEST")
    msgs = client.get(f"/api/v1/messenger/messages?agent_id={aid}&chat={chat}", headers=admin).json()
    texts = [(m["kind"], m["direction"], m.get("text") or m.get("file", {}).get("filename")) for m in msgs]
    assert texts == [("text", "in", "Salom qalaysiz"), ("text", "out", "Yaxshi rahmat"), ("file", "out", "hisobot.txt")], texts
    assert msgs[0]["sender"] == "Ali"



def test_messenger_never_shows_unconfirmed_as_sent(client, agent, admin):
    """Nohaq ayblovga qarshi: bufer fayli chatga "yuborildi" bo'lib tushmaydi; tuzilmali chatda terilgan
    (yuborilmagan) matn xabar sifatida ko'rinmaydi."""
    chat = "Dalil chati"
    ev = [{"type": "telegram", "channel": "telegram", "app": "telegram_air.exe", "title": chat, "text": "salom",
           "occurred_at": "2026-12-12T06:00:00+00:00",
           "details": {"chat": chat, "direction": "in", "msg_id": "77", "source": "weba"}},
          # xodim terdi, lekin YUBORMADI (o'chirdi) — bu xabar emas
          {"type": "keyboard", "app": "telegram_air.exe", "title": chat, "text": "maxfiy narsa yozib o'chirdim",
           "occurred_at": "2026-12-12T06:01:00+00:00", "details": {}}]
    assert client.post("/api/v1/ingest/events", headers=AGENT, json={"agent_uid": agent, "events": ev}).status_code == 200
    # fayl buferga nusxalandi, o'sha payt shu chat ochiq edi — bu YUBORISH EMAS
    r = client.post("/api/v1/ingest/file", headers=AGENT,
                    data={"agent_uid": agent, "filename": "nusxa.docx", "channel": "clipboard",
                          "context_app": "telegram_air.exe", "context_title": chat},
                    files={"file": ("nusxa.docx", b"x", "application/octet-stream")})
    assert r.status_code == 200
    aid = next(a["id"] for a in client.get("/api/v1/agents?limit=200", headers=admin).json()["items"] if a["hostname"] == "PC-TEST")
    msgs = client.get(f"/api/v1/messenger/messages?agent_id={aid}&chat={chat}", headers=admin).json()
    assert [(m["kind"], m.get("text")) for m in msgs] == [("text", "salom")], msgs
    assert msgs[0]["confirmed"] is True and "ID 77" in msgs[0]["evidence"]


def test_queue_seq_dedupe_gap_and_reset(client, admin):
    """Agent navbati: qayta yuborilgan (javob yo'qolgan) yozuv takrorlanmaydi; yo'qolgan va o'chirilgan navbat sezildi."""
    uid = "queue-agent-000001"
    client.post("/api/v1/ingest/hello", headers=AGENT, json={"agent_uid": uid, "hostname": "PC-Q", "os_user": "D\\\\q"})
    ev = lambda t: {"type": "keyboard", "app": "notepad.exe", "title": "x", "text": t}  # noqa: E731
    post = lambda evs, seqs, ep="EPOCH1": client.post("/api/v1/ingest/events", headers=AGENT, json={  # noqa: E731
        "agent_uid": uid, "events": evs, "q_epoch": ep, "q_seqs": seqs}).json()
    assert post([ev("Q-1"), ev("Q-2")], [1, 2])["accepted"] == 2
    r = post([ev("Q-1"), ev("Q-2")], [1, 2])                       # javob yo'qolib qayta yuborildi
    assert r["accepted"] == 0 and r["duplicates"] == 2
    assert post([ev("Q-6")], [6])["accepted"] == 1                  # 3..5 yo'q (navbatdan o'chirilgan)
    # fayl ham shu raqamlash bilan; takror fayl saqlanmaydi
    f = lambda s: client.post("/api/v1/ingest/file", headers=AGENT, data={  # noqa: E731
        "agent_uid": uid, "filename": "q.txt", "channel": "file", "q_epoch": "EPOCH1", "q_seq": str(s)},
        files={"file": ("q.txt", b"q", "text/plain")}).json()
    assert "saved" in f(7) and f(7) == {"duplicate": True}
    assert post([ev("Q-new")], [1], ep="EPOCH2")["accepted"] == 1   # navbat papkasi o'chirildi -> yangi davr
    aid = next(a["id"] for a in client.get("/api/v1/agents?limit=200", headers=admin).json()["items"] if a["hostname"] == "PC-Q")
    texts = [e["text"] for e in client.get(f"/api/v1/events?agent_id={aid}&type=keyboard&limit=50", headers=admin).json()["items"]]
    assert sorted(texts) == ["Q-1", "Q-2", "Q-6", "Q-new"]
    warns = [e for e in client.get(f"/api/v1/events?agent_id={aid}&type=agent&limit=50", headers=admin).json()["items"]]
    acts = {e["details"]["action"] for e in warns}
    assert {"queue_gap", "queue_reset"} <= acts
    gap = next(e for e in warns if e["details"]["action"] == "queue_gap")
    assert gap["details"]["from"] == 3 and gap["details"]["to"] == 5


def test_hello_sysinfo_and_latest_version(client, admin):
    """Agent 0.6.4: qurilma ma'lumotlari saqlanadi (faqat ruxsat etilgan kalitlar, cheklangan); hello yangi versiyani aytadi."""
    uid = "sysinfo-agent-0001"
    r = client.post("/api/v1/ingest/hello", headers=AGENT, json={
        "agent_uid": uid, "hostname": "PC-INV", "agent_version": "0.6.4",
        "sysinfo": {"cpu": "Intel Core i7", "cores": 8, "ram_gb": 15.8, "disk_total_gb": 256, "disk_free_gb": 120,
                    "ips": ["10.0.0.5"], "serial": "X" * 500, "evil": "<script>", "uptime_h": True}})
    assert r.status_code == 200
    assert "latest_version" in r.json()
    a = next(x for x in client.get("/api/v1/agents?limit=200", headers=admin).json()["items"] if x["hostname"] == "PC-INV")
    si = a["sysinfo"]
    assert si["cpu"] == "Intel Core i7" and si["cores"] == 8 and si["ips"] == ["10.0.0.5"]
    assert "evil" not in si and len(si["serial"]) == 200 and "uptime_h" not in si


def test_policy_watermark_in_hello(client, admin):
    """DLP siyosati watermark -> hello javobida (agent shunga qarab suv belgisini yoqadi)."""
    r = client.post("/api/v1/ingest/hello", headers=AGENT, json={"agent_uid": "wm-agent-0001", "hostname": "PC-WM"})
    assert r.json().get("watermark") is False
    assert client.put("/api/v1/policy", headers=admin, json={"watermark": True}).status_code == 200
    assert client.get("/api/v1/policy", headers=admin).json()["watermark"] is True
    r = client.post("/api/v1/ingest/hello", headers=AGENT, json={"agent_uid": "wm-agent-0001", "hostname": "PC-WM"})
    assert r.json().get("watermark") is True
    client.put("/api/v1/policy", headers=admin, json={"watermark": False})


def test_policy_ocr_max_mb(client, admin):
    """OCR hajm chegarasi siyosatda saqlanadi va chegaradan tashqari qiymat rad etiladi."""
    assert client.get("/api/v1/policy", headers=admin).json()["ocr_max_mb"] == 2   # standart
    assert client.put("/api/v1/policy", headers=admin, json={"ocr_max_mb": 5}).status_code == 200
    assert client.get("/api/v1/policy", headers=admin).json()["ocr_max_mb"] == 5
    assert client.put("/api/v1/policy", headers=admin, json={"ocr_max_mb": 0}).status_code == 200   # 0 = OCR o'chiq
    assert client.put("/api/v1/policy", headers=admin, json={"ocr_max_mb": 999}).status_code == 422  # chegaradan tashqari
    client.put("/api/v1/policy", headers=admin, json={"ocr_max_mb": 2})


def test_extract_respects_ocr_limit():
    """extract_document: hajm chegarasidan katta rasm OCR qilinmaydi, matnli fayl har doim o'qiladi."""
    from app.extract import extract_document
    jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 2000
    assert extract_document(jpeg, "a.jpg", "image/jpeg", 10) == ("", "")          # 2KB > 10B -> OCR yo'q
    assert extract_document(b"maxfiy", "a.txt", "text/plain", 0)[0] == "maxfiy"   # matn limitdan qat'i nazar
