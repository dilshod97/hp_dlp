"""Masofadan bloklash: faqat admin, sabab majburiy, holat agentga yetadi, oflayn kod bilan ochish, audit."""
from conftest import AGENT


def _ctl(client, uid):
    return client.get(f"/api/v1/ingest/live?agent_uid={uid}", headers=AGENT).json()["control"]


def test_lock_unlock_flow(client, admin, users):
    uid = "lock-agent-000001"
    r = client.post("/api/v1/ingest/hello", headers=AGENT, json={"agent_uid": uid, "hostname": "PC-LOCK", "os_user": "D\\u"})
    aid = r.json()["agent_id"]
    assert _ctl(client, uid)["screen"] is False

    # ruxsatlar va validatsiya
    assert client.post(f"/api/v1/agents/{aid}/lock", headers=users["operator"], json={"reason": "test"}).status_code == 403
    assert client.post(f"/api/v1/agents/{aid}/lock", headers=admin, json={"reason": ""}).status_code == 422
    assert client.post(f"/api/v1/agents/{aid}/lock", headers=admin,
                       json={"screen": False, "isolate": False, "reason": "xxx"}).status_code == 400

    r = client.post(f"/api/v1/agents/{aid}/lock", headers=admin, json={"screen": True, "isolate": True, "reason": "USB orqali maxfiy hujjat"})
    assert r.status_code == 200
    code, seq = r.json()["unlock_code"], r.json()["seq"]
    assert len(code) == 8 and code.isdigit()
    c = _ctl(client, uid)
    assert c["screen"] and c["isolate"] and c["seq"] == seq and c["code_hash"] and code not in str(c)

    # agent tasdiqladi -> panelda "qo'llandi"
    assert client.post("/api/v1/ingest/lock-report", headers=AGENT, json={"agent_uid": uid, "seq": seq, "state": "applied"}).status_code == 200
    ag = next(a for a in client.get("/api/v1/agents?limit=200", headers=admin).json()["items"] if a["id"] == aid)
    assert ag["lock_screen"] and ag["lock_isolate"] and ag["lock_applied_at"] and ag["lock_by"]

    # noto'g'ri kod rad etiladi, to'g'risi ochadi
    bad = client.post("/api/v1/ingest/lock-report", headers=AGENT, json={"agent_uid": uid, "seq": seq, "state": "unlocked_by_code", "code": "00000000"})
    assert bad.status_code == 403 or code == "00000000"
    ok = client.post("/api/v1/ingest/lock-report", headers=AGENT, json={"agent_uid": uid, "seq": seq, "state": "unlocked_by_code", "code": code})
    assert ok.status_code == 200
    assert _ctl(client, uid)["screen"] is False

    # paneldan qayta bloklash va ochish
    client.post(f"/api/v1/agents/{aid}/lock", headers=admin, json={"reason": "qayta"})
    assert _ctl(client, uid)["screen"] is True
    assert client.post(f"/api/v1/agents/{aid}/unlock", headers=admin).status_code == 200
    assert _ctl(client, uid)["screen"] is False

    acts = [a["action"] for a in client.get("/api/v1/audit?limit=100", headers=admin).json()["items"]]
    assert {"agent_lock", "agent_unlock", "agent_unlock_code"} <= set(acts)


def test_per_agent_usb_block(client, admin, users):
    """Per-agent USB blok: faqat admin, live control.block_usb ga ta'sir, global siyosatdan mustaqil."""
    uid = "usb-agent-000001"
    aid = client.post("/api/v1/ingest/hello", headers=AGENT,
                      json={"agent_uid": uid, "hostname": "PC-USB", "os_user": "D\\u"}).json()["agent_id"]
    assert _ctl(client, uid)["block_usb"] is False
    # auditor bloklay olmaydi
    assert client.post(f"/api/v1/agents/{aid}/usb-block", headers=users["auditor"], json={"on": True}).status_code == 403
    # admin shu kompyuterni bloklaydi -> live'da yoqiladi (global siyosat o'chiq bo'lsa ham)
    assert client.post(f"/api/v1/agents/{aid}/usb-block", headers=admin, json={"on": True}).status_code == 200
    assert _ctl(client, uid)["block_usb"] is True
    # panelda holat ko'rinadi
    ag = next(a for a in client.get("/api/v1/agents?limit=200", headers=admin).json()["items"] if a["id"] == aid)
    assert ag["lock_usb"] is True
    # ochish
    client.post(f"/api/v1/agents/{aid}/usb-block", headers=admin, json={"on": False})
    assert _ctl(client, uid)["block_usb"] is False
