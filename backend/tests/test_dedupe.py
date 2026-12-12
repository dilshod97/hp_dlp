"""Bir xil ma'lumot qayta saqlanmaydi: fayl mazmuni bir marta, aynan bir xil harakat/surat/bufer/Telegram xabari
qayta yozilmaydi, bir oyna/saytdagi uzluksiz vaqt bitta yozuvga qo'shiladi. Har xil harakat esa alohida dalil."""
from conftest import AGENT

UID = "dedupe-agent-00001"


def _setup(client):
    r = client.post("/api/v1/ingest/hello", headers=AGENT, json={"agent_uid": UID, "hostname": "PC-DEDUP", "os_user": "D\\\\d"})
    return r.json()["agent_id"]


def _file(client, name, channel, data=b"MAXFIY shartnoma AA1234567", **extra):
    return client.post("/api/v1/ingest/file", headers=AGENT,
                       data={"agent_uid": UID, "filename": name, "channel": channel, **extra},
                       files={"file": (name, data, "text/plain")}).json()


def _ev(client, *evs):
    return client.post("/api/v1/ingest/events", headers=AGENT, json={"agent_uid": UID, "events": list(evs)}).json()


def test_files_content_once_actions_separate(client, admin):
    aid = _setup(client)
    a = _file(client, "shartnoma.txt", "file")                     # yuklab olindi
    assert "saved" in a
    assert _file(client, "shartnoma.txt", "file").get("duplicate")             # aynan shu harakat — saqlanmaydi
    for _ in range(3):                                                         # bufer qayta-qayta sinxronlandi
        _file(client, "shartnoma.txt", "clipboard")
    _file(client, "shartnoma.txt", "telegram_out", context_title="Ali")        # Telegram'da yuborildi — alohida dalil
    _file(client, "shartnoma.txt", "telegram_out", context_title="Vali")       # boshqa chatga — alohida dalil
    _file(client, "shartnoma.txt", "usb", source_path="E:\\\\shartnoma.txt")    # USB'ga — alohida dalil
    rows = client.get(f"/api/v1/files?agent_id={aid}&limit=50", headers=admin).json()["items"]
    acts = sorted((r["channel"], r.get("context_title") or "") for r in rows)
    assert acts == [("clipboard", ""), ("file", ""), ("telegram_out", "Ali"), ("telegram_out", "Vali"), ("usb", "")]
    # fayl nusxasi diskda bitta: barcha yozuvlar bitta faylga ishora qiladi
    paths = {r["url"].split("?")[0] for r in rows}
    assert len(paths) == 1
    assert all(r["severity"] == "crit" for r in rows)                          # DLP har harakat uchun


def test_screenshot_same_image_once(client, admin):
    _setup(client)
    jpg = b"\xff\xd8\xff\xe0" + b"7" * 300
    up = lambda d: client.post("/api/v1/ingest/screenshot", headers=AGENT, data={"agent_uid": UID},  # noqa: E731
                               files={"file": ("s.jpg", d, "image/jpeg")}).json()
    assert "saved" in up(jpg)
    assert up(jpg).get("duplicate")
    assert "saved" in up(jpg + b"x")                                          # o'zgargan ekran — saqlanadi


def test_events_clipboard_telegram_and_merge(client, admin):
    aid = _setup(client)
    clip = {"type": "clipboard", "app": "WINWORD.EXE", "text": "DEDUP bufer matni", "occurred_at": "2026-12-12T05:00:00+00:00"}
    _ev(client, clip)
    _ev(client, {**clip, "occurred_at": "2026-12-12T05:05:00+00:00"})        # o'sha matn qayta — saqlanmaydi
    tg = {"type": "telegram", "app": "telegram_air.exe", "title": "Ali", "text": "salom",
          "occurred_at": "2026-12-12T05:00:00+00:00", "details": {"msg_id": "900", "direction": "in", "source": "weba"}}
    _ev(client, tg)
    _ev(client, tg)                                                           # agent holati o'chirilib qayta yuborildi
    # bir saytda uzluksiz: 05:10 gacha 60 s, keyin 05:11 gacha yana 60 s -> bitta yozuv, 120 s
    web = {"type": "web", "app": "msedge.exe", "title": "kun.uz", "details": {"url": "https://kun.uz", "duration_sec": 60}}
    r = _ev(client, {**web, "occurred_at": "2026-12-12T05:10:00+00:00"}, {**web, "occurred_at": "2026-12-12T05:11:00+00:00"})
    assert r["merged"] == 1
    _ev(client, {**web, "occurred_at": "2026-12-12T05:30:00+00:00"})        # 19 daqiqa tanaffusdan keyin — yangi tashrif
    get = lambda t: client.get(f"/api/v1/events?agent_id={aid}&type={t}&limit=50", headers=admin).json()["items"]  # noqa: E731
    assert len(get("clipboard")) == 1 and len(get("telegram")) == 1
    webs = sorted((e["occurred_at"][11:16], e["details"]["duration_sec"]) for e in get("web"))
    assert webs == [("05:11", 120), ("05:30", 60)]


def test_dedupe_window_from_policy(client, admin):
    """Oraliq siyosatdan: 5 daqiqa ichida takror saqlanmaydi, undan keyin — yana bir marta (yangi dalil)."""
    aid = _setup(client)
    assert client.get("/api/v1/policy", headers=admin).json()["dedupe_minutes"] == 5
    clip = {"type": "clipboard", "app": "notepad.exe", "text": "OYNA-SINOVI"}
    _ev(client, {**clip, "occurred_at": "2026-12-12T04:00:00+00:00"})
    _ev(client, {**clip, "occurred_at": "2026-12-12T04:04:00+00:00"})       # 4 daqiqa — takror
    _ev(client, {**clip, "occurred_at": "2026-12-12T04:10:00+00:00"})       # 10 daqiqa — yana saqlanadi
    n = lambda: len([e for e in client.get(f"/api/v1/events?agent_id={aid}&type=clipboard&q=OYNA-SINOVI&limit=50",  # noqa: E731
                                          headers=admin).json()["items"]])
    assert n() == 2
    assert client.put("/api/v1/policy", headers=admin, json={"dedupe_minutes": 2000}).status_code == 422
    assert client.put("/api/v1/policy", headers=admin, json={"dedupe_minutes": 0}).json()["dedupe_minutes"] == 0
    _ev(client, {**clip, "occurred_at": "2026-12-12T04:10:30+00:00"})       # 0 — o'chiq: saqlanadi
    assert n() == 3
    client.put("/api/v1/policy", headers=admin, json={"dedupe_minutes": 5})
    r = client.post("/api/v1/ingest/hello", headers=AGENT, json={"agent_uid": UID, "hostname": "PC-DEDUP"})
    assert r.json()["dedupe_sec"] == 300                                     # agent ham shu oraliqni oladi
