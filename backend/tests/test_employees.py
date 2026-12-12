"""Xodim va qurilma ajratilgan: kompyuter boshqa xodimga o'tsa, eski ishlar eski xodimda qoladi."""
from conftest import AGENT


def _hello(client, uid, host, os_user):
    r = client.post("/api/v1/ingest/hello", headers=AGENT, json={
        "agent_uid": uid, "hostname": host, "os_name": "Windows 11", "agent_version": "0.6.3", "os_user": os_user})
    assert r.status_code == 200, r.text
    return r.json()["agent_id"]


def _send(client, uid, os_user, text, when):
    r = client.post("/api/v1/ingest/events", headers=AGENT, json={"agent_uid": uid, "os_user": os_user, "events": [
        {"type": "keyboard", "app": "WINWORD.EXE", "title": "Hisobot.docx", "text": text, "occurred_at": when}]})
    assert r.status_code == 200, r.text


def _emp_by_device(client, admin, aid):
    for e in client.get("/api/v1/employees", headers=admin).json():
        if any(d["agent_id"] == aid for d in e["devices"]):
            return e
    return None


def test_device_handover_keeps_history(client, admin, users):
    uid = "handover-agent-0001"
    aid = _hello(client, uid, "PC-BUXGALTER", "PC-BUXGALTER\\ali")
    ali = _emp_by_device(client, admin, aid)
    assert ali and ali["auto"] is True and ali["full_name"] == "ali"     # yangi qurilma -> avtomatik xodim
    # admin ismini to'g'rilaydi
    r = client.patch(f"/api/v1/employees/{ali['id']}", headers=admin, json={"full_name": "Ali Valiyev", "position": "Buxgalter"})
    assert r.status_code == 200 and r.json()["auto"] is False
    _send(client, uid, "PC-BUXGALTER\\ali", "ALI-ESKI-ISH maxfiy hisobot", "2026-12-01T09:00:00+00:00")

    # auditor o'tkaza olmaydi; kelajakka o'tkazib bo'lmaydi
    assert client.post(f"/api/v1/agents/{aid}/transfer", headers=users["auditor"],
                       json={"new_employee": {"full_name": "X"}}).status_code == 403
    assert client.post(f"/api/v1/agents/{aid}/transfer", headers=admin,
                       json={"new_employee": {"full_name": "X"}, "at": "2099-01-01T00:00:00Z"}).status_code == 400

    # Ali ishdan ketdi, kompyuter Valiga o'tdi (o'sha Windows akkaunti bilan ham)
    r = client.post(f"/api/v1/agents/{aid}/transfer", headers=admin, json={
        "new_employee": {"full_name": "Vali Aliyev", "position": "Buxgalter"},
        "reason": "Ali ishdan bo'shadi", "deactivate_previous": True})
    assert r.status_code == 200, r.text
    vali_id = r.json()["employee_id"]
    assert r.json()["previous"] == [ali["id"]]
    _send(client, uid, "PC-BUXGALTER\\ali", "VALI-YANGI-ISH", None)

    ev = lambda eid: [e["text"] for e in client.get(f"/api/v1/events?employee_id={eid}&limit=50", headers=admin).json()["items"]]  # noqa: E731
    assert ev(ali["id"]) == ["ALI-ESKI-ISH maxfiy hisobot"]          # eski ish Alida qoldi
    assert ev(vali_id) == ["VALI-YANGI-ISH"]                         # yangi ish Valida
    dets = client.get(f"/api/v1/detections?employee_id={ali['id']}", headers=admin).json()["items"]
    assert dets and all(d["employee_id"] == ali["id"] for d in dets)  # aniqlash ham Alida

    emps = {e["id"]: e for e in client.get("/api/v1/employees", headers=admin).json()}
    assert emps[ali["id"]]["active"] is False and emps[ali["id"]]["devices"] == []
    assert [d["agent_id"] for d in emps[vali_id]["devices"]] == [aid]
    hist = client.get(f"/api/v1/agents/{aid}/assignments", headers=admin).json()
    assert [h["employee_id"] for h in hist] == [vali_id, ali["id"]] and hist[1]["to"] is not None
    audit = client.get("/api/v1/audit?limit=50", headers=admin).json()["items"]
    assert any(a["action"] == "agent_transfer" and "PC-BUXGALTER" in a["target"] and a.get("ip") for a in audit)


def test_new_windows_account_is_separate_employee(client, admin):
    """Bitta kompyuterga ikkinchi Windows akkaunti bilan kirilsa — alohida xodim (avtomatik)."""
    uid = "shared-pc-agent-0001"
    aid = _hello(client, uid, "PC-SMENA", "DOMEN\\karim")
    _send(client, uid, "DOMEN\\karim", "KARIM-ISHI", None)
    _hello(client, uid, "PC-SMENA", "DOMEN\\salim")
    _send(client, uid, "DOMEN\\salim", "SALIM-ISHI", None)
    emps = [e for e in client.get("/api/v1/employees", headers=admin).json()
            if any(d["agent_id"] == aid for d in e["devices"])]
    assert sorted(e["full_name"] for e in emps) == ["karim", "salim"]
    for e in emps:
        texts = [x["text"] for x in client.get(f"/api/v1/events?employee_id={e['id']}", headers=admin).json()["items"]]
        assert texts == [f"{e['full_name'].upper()}-ISHI"]


def test_timeline_has_every_trace(client, admin):
    """Faoliyat tasmasi: xodimning barcha izlari (dastur, seans, chop etish, klaviatura, fayl) bitta joyda."""
    uid = "timeline-agent-0001"
    aid = _hello(client, uid, "PC-TASMA", "D\\\\tasma")
    evs = [{"type": "process", "app": "Taskmgr.exe", "title": "Dastur ishga tushirildi: Taskmgr.exe", "severity": "warn",
            "occurred_at": "2026-12-12T08:00:00+00:00", "details": {"action": "started"}},
           {"type": "session", "title": "Kompyuter qulflandi", "occurred_at": "2026-12-12T08:01:00+00:00",
            "details": {"action": "locked"}},
           {"type": "print", "channel": "print", "app": "spooler", "title": "Chop etildi: Hisobot.docx",
            "text": "Hisobot.docx", "occurred_at": "2026-12-12T08:02:00+00:00",
            "details": {"action": "printed", "printer": "HP LaserJet", "pages": 3}}]
    # guard os_user bermaydi — qurilmaning oxirgi akkaunti xodimiga tushishi kerak
    assert client.post("/api/v1/ingest/events", headers=AGENT, json={"agent_uid": uid, "events": evs}).status_code == 200
    client.post("/api/v1/ingest/file", headers=AGENT, data={"agent_uid": uid, "filename": "f.txt", "channel": "usb",
                                                            "os_user": "D\\\\tasma"},
                files={"file": ("f.txt", b"oddiy", "text/plain")})
    emp = _emp_by_device(client, admin, aid)
    tl = client.get(f"/api/v1/timeline?employee_id={emp['id']}", headers=admin).json()["items"]
    kinds = [(x["kind"], x["type"]) for x in tl]
    assert ("event", "print") in kinds and ("event", "session") in kinds and ("event", "process") in kinds
    assert ("file", "file") in kinds
    pr = next(x for x in tl if x["type"] == "print")
    assert pr["details"]["printer"] == "HP LaserJet" and pr["details"]["pages"] == 3
    assert client.get("/api/v1/timeline", headers=admin).status_code == 400
