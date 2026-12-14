"""Jonli kuzatuv: faqat kuzatuv huquqli rollar, audit, kadr faqat kuzatuv paytida qabul qilinadi."""
from conftest import AGENT

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200


def _agent_id(client, admin):
    items = client.get("/api/v1/agents?limit=200", headers=admin).json()["items"]
    return next(a["id"] for a in items if a["hostname"] == "PC-TEST")


def test_live_flow(client, agent, admin, users):
    aid = _agent_id(client, admin)
    cfg = lambda: client.get(f"/api/v1/ingest/live?agent_uid={agent}", headers=AGENT).json()  # noqa: E731
    # hech kim kuzatmayapti — agent kadr olmaydi, yuborsa ham saqlanmaydi
    assert cfg()["active"] is False
    r = client.post("/api/v1/ingest/live/frame", headers=AGENT, data={"agent_uid": agent},
                    files={"file": ("f.jpg", JPEG, "image/jpeg")})
    assert r.json() == {"active": False}
    assert client.get(f"/api/v1/live/{aid}/frame", headers=admin).status_code == 204

    # auditor va tokensiz — taqiqlangan
    assert client.post(f"/api/v1/live/{aid}/start", headers=users["auditor"]).status_code == 403
    assert client.post(f"/api/v1/live/{aid}/start").status_code == 401
    assert client.get(f"/api/v1/live/{aid}/frame").status_code == 401

    # admin kuzatuvni boshlaydi -> agent faol, kadr qabul qilinadi va panelda ko'rinadi
    assert client.post(f"/api/v1/live/{aid}/start", headers=admin).status_code == 200
    assert cfg()["active"] is True
    r = client.post("/api/v1/ingest/live/frame", headers=AGENT, data={"agent_uid": agent},
                    files={"file": ("f.jpg", JPEG, "image/jpeg")})
    assert r.json() == {"active": True}
    f = client.get(f"/api/v1/live/{aid}/frame?after=0", headers=admin)
    assert f.status_code == 200 and f.content == JPEG and f.headers["x-frame-seq"] == "1"
    assert client.get(f"/api/v1/live/{aid}/frame?after=1", headers=admin).status_code == 204

    # JPEG bo'lmagan va agent kalitisiz kadr rad etiladi
    assert client.post("/api/v1/ingest/live/frame", headers=AGENT, data={"agent_uid": agent},
                       files={"file": ("f.png", b"\x89PNG....", "image/png")}).status_code == 400
    assert client.post("/api/v1/ingest/live/frame", data={"agent_uid": agent},
                       files={"file": ("f.jpg", JPEG, "image/jpeg")}).status_code == 401

    # audit: seans boshlanishi IP bilan yozilgan
    audit = client.get("/api/v1/audit?limit=20", headers=admin).json()["items"]
    assert any(a["action"] == "live_view" and a.get("ip") for a in audit)

    # to'xtatish -> agent yana nofaol, kadr o'chirilgan
    assert client.post(f"/api/v1/live/{aid}/stop", headers=admin).status_code == 200
    assert cfg()["active"] is False
    assert client.get(f"/api/v1/live/{aid}/frame", headers=admin).status_code == 204


def test_live_block_usb_policy(client, agent, admin):
    """DLP siyosati block_usb -> live javobidagi control.block_usb (guard shuni o'qiydi)."""
    cfg = lambda: client.get(f"/api/v1/ingest/live?agent_uid={agent}", headers=AGENT).json()  # noqa: E731
    assert cfg()["control"]["block_usb"] is False            # standart: o'chiq
    assert client.put("/api/v1/policy", headers=admin, json={"block_usb": True}).status_code == 200
    assert cfg()["control"]["block_usb"] is True             # yoqildi -> guard bloklaydi
    client.put("/api/v1/policy", headers=admin, json={"block_usb": False})
    assert cfg()["control"]["block_usb"] is False            # o'chirildi -> blok olinadi
