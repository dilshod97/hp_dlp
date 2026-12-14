"""Jonli kuzatuv — admin paneldan xodim ekranini real vaqtda ko'rish.

Oqim (WebSocket'siz, oddiy HTTP — nginx/proksi va oflayn tarmoqda muammosiz):
  panel  POST /api/v1/live/{agent_id}/start   (har ~10 s yangilaydi; to'xtatsa 20 s da o'chadi)
  agent  GET  /api/v1/ingest/live?agent_uid=  (har 3 s, faol bo'lsa har kadrdan keyin)
  agent  POST /api/v1/ingest/live/frame       (JPEG kadr)
  panel  GET  /api/v1/live/{agent_id}/frame?after=<seq>   (yangi kadr bo'lsa — rasm, aks holda 204)

Kadrlar FAQAT xotirada (diskka/DB'ga yozilmaydi) va faqat kimdir kuzatayotganda olinadi.
Har kuzatuv seansining boshlanishi audit jurnaliga (kim, qaysi xodim, IP) yoziladi.
Eslatma: holat bitta backend jarayonida saqlanadi (Dockerfile'da bitta uvicorn worker).
"""
import threading
import time

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from sqlmodel import Session, select

from ..audit import record
from ..auth import client_ip, require_agent_key, require_content
from ..database import get_session
from ..models import Agent

WATCH_TTL = 20          # panel shuncha soniya ichida yangilamasa — kuzatuv to'xtaydi
FRAME_INTERVAL_MS = 1000
MAX_WIDTH = 1280
QUALITY = 55
MAX_FRAME_BYTES = 3 * 1024 * 1024
FRAME_STALE = 15        # shundan eski kadr "agent javob bermayapti" hisoblanadi

_lock = threading.Lock()
_watch: dict[int, dict] = {}     # agent_id -> {"until": ts, "viewers": {user: ts}}
_frames: dict[int, dict] = {}    # agent_id -> {"data": bytes, "seq": int, "at": ts}
_uid_cache: dict[str, int] = {}


def _agent(session: Session, agent_uid: str) -> Agent:
    agent = session.exec(select(Agent).where(Agent.agent_uid == agent_uid)).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Avval /hello orqali ro'yxatdan o'ting")
    return agent


def _agent_id(session: Session, agent_uid: str) -> int:
    aid = _uid_cache.get(agent_uid)
    if aid is None:
        agent = session.exec(select(Agent).where(Agent.agent_uid == agent_uid)).first()
        if agent is None:
            raise HTTPException(status_code=404, detail="Avval /hello orqali ro'yxatdan o'ting")
        aid = _uid_cache[agent_uid] = agent.id
    return aid


def _active(agent_id: int) -> bool:
    w = _watch.get(agent_id)
    return bool(w and w["until"] > time.time())


# --- agent tomoni ---
agent_router = APIRouter(prefix="/api/v1/ingest/live", tags=["live"], dependencies=[Depends(require_agent_key)])


@agent_router.get("")
def live_config(agent_uid: str = Query(..., max_length=128), session: Session = Depends(get_session)):
    from .control import control_state
    from ..models import Policy
    agent = _agent(session, agent_uid)
    with _lock:
        active = _active(agent.id)
    # "control" — masofadan bloklash holati (shu so'rov orqali har ~3 s da yetkaziladi)
    control = control_state(agent)
    pol = session.exec(select(Policy)).first()
    # USB'ga yozishni to'sish: global DLP siyosati YOKI shu kompyuter uchun alohida belgilangan (lock_usb)
    control["block_usb"] = bool((pol and pol.block_usb) or agent.lock_usb)
    return {"active": active, "interval_ms": FRAME_INTERVAL_MS, "max_width": MAX_WIDTH, "quality": QUALITY,
            "control": control}


@agent_router.post("/frame")
async def live_frame(agent_uid: str = Form(..., max_length=128), file: UploadFile = File(...),
                     session: Session = Depends(get_session)):
    aid = _agent_id(session, agent_uid)
    data = await file.read(MAX_FRAME_BYTES + 1)
    if len(data) > MAX_FRAME_BYTES:
        raise HTTPException(status_code=413, detail="Kadr juda katta")
    if not data.startswith(b"\xff\xd8"):
        raise HTTPException(status_code=400, detail="Faqat JPEG")
    with _lock:
        if not _active(aid):
            return {"active": False}
        prev = _frames.get(aid)
        _frames[aid] = {"data": data, "seq": (prev["seq"] + 1) if prev else 1, "at": time.time()}
    return {"active": True}


# --- panel tomoni ---
router = APIRouter(prefix="/api/v1/live", tags=["live"])


@router.post("/{agent_id}/start")
def start(agent_id: int, request: Request, ctx: dict = Depends(require_content),
          session: Session = Depends(get_session)):
    agent = session.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent topilmadi")
    now = time.time()
    user = ctx.get("u")
    with _lock:
        w = _watch.setdefault(agent_id, {"until": 0, "viewers": {}})
        new_viewer = now - w["viewers"].get(user, 0) > WATCH_TTL
        w["viewers"][user] = now
        w["until"] = now + WATCH_TTL
    if new_viewer:
        record(session, user, "live_view", f"agent#{agent_id}: {agent.full_name or agent.hostname}",
               ip=client_ip(request))
        session.commit()
    return {"ok": True, "ttl": WATCH_TTL}


@router.post("/{agent_id}/stop")
def stop(agent_id: int, ctx: dict = Depends(require_content)):
    user = ctx.get("u")
    with _lock:
        w = _watch.get(agent_id)
        if w:
            w["viewers"].pop(user, None)
            if not w["viewers"]:
                _watch.pop(agent_id, None)
                _frames.pop(agent_id, None)
    return {"ok": True}


@router.get("/{agent_id}/frame", dependencies=[Depends(require_content)])
def frame(agent_id: int, after: int = Query(0, ge=0)):
    with _lock:
        f = _frames.get(agent_id)
    if not f or f["seq"] <= after:
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    age = time.time() - f["at"]
    return Response(content=f["data"], media_type="image/jpeg", headers={
        "Cache-Control": "no-store", "X-Frame-Seq": str(f["seq"]), "X-Frame-Age": f"{age:.1f}",
        "X-Frame-Stale": "1" if age > FRAME_STALE else "0",
    })
