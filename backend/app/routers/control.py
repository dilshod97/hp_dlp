"""Masofadan bloklash — admin paneldan xodim kompyuterini bloklash / tarmoqdan ajratish.

Rejimlar (birga ham bo'ladi):
  screen  — butun ekranni bloklovchi oyna, klaviatura qisqa yo'llari to'siladi (agent, foydalanuvchi sessiyasida);
  isolate — Windows Firewall: barcha chiquvchi aloqa yopiladi, faqat DLP serveri ochiq (SYSTEM yordamchisi).
Holat agentga /api/v1/ingest/live javobida ("control") har ~3 s da yetkaziladi; agent uni diskda saqlaydi —
qayta yuklash yoki server bilan aloqa uzilsa ham bloklash qoladi.
Ochish: paneldan yoki (aloqa bo'lmasa) bir martalik 8 raqamli kod bilan — kod faqat bloklagan adminga bir marta
ko'rsatiladi, serverda faqat xeshi saqlanadi. Har harakat audit jurnaliga yoziladi.
"""
import hashlib
import hmac
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..audit import record
from ..auth import client_ip, require_agent_key, require_role
from ..database import get_session
from ..employees import Resolver
from ..models import Agent, Event, utcnow

router = APIRouter(prefix="/api/v1", tags=["control"])
agent_router = APIRouter(prefix="/api/v1/ingest", tags=["control"], dependencies=[Depends(require_agent_key)])

LOCK_MESSAGE = "Kompyuter xavfsizlik xizmati tomonidan vaqtincha bloklandi. Ma'lumot uchun axborot xavfsizligi bo'limiga murojaat qiling."


def code_hash(agent_uid: str, code: str) -> str:
    return hashlib.sha256(f"hp-dlp-unlock|{agent_uid}|{code}".encode()).hexdigest()


def control_state(agent: Agent) -> dict:
    """Agentga yuboriladigan holat (live_config ichida)."""
    if not (agent.lock_screen or agent.lock_isolate):
        return {"screen": False, "isolate": False, "seq": agent.lock_seq or 0}
    return {"screen": bool(agent.lock_screen), "isolate": bool(agent.lock_isolate), "seq": agent.lock_seq or 0,
            "message": LOCK_MESSAGE, "reason": agent.lock_reason, "code_hash": agent.lock_code_hash}


class LockIn(BaseModel):
    screen: bool = True
    isolate: bool = False
    reason: str = Field(min_length=3, max_length=300)


@router.post("/agents/{agent_id}/lock")
def lock_agent(agent_id: int, payload: LockIn, request: Request, ctx: dict = Depends(require_role("admin")),
               session: Session = Depends(get_session)):
    agent = session.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Qurilma topilmadi")
    if not (payload.screen or payload.isolate):
        raise HTTPException(status_code=400, detail="Kamida bitta rejim tanlang")
    code = f"{secrets.randbelow(10**8):08d}"
    agent.lock_screen, agent.lock_isolate = payload.screen, payload.isolate
    agent.lock_reason, agent.lock_by, agent.lock_at = payload.reason.strip(), ctx["u"], utcnow()
    agent.lock_seq = (agent.lock_seq or 0) + 1
    agent.lock_code_hash = code_hash(agent.agent_uid, code)
    agent.lock_applied_at = None
    session.add(agent)
    modes = "+".join(m for m, on in (("ekran", payload.screen), ("tarmoq", payload.isolate)) if on)
    record(session, ctx["u"], "agent_lock", f"{agent.hostname} [{modes}]: {agent.lock_reason}", ip=client_ip(request))
    session.commit()
    # Kod faqat shu javobda bir marta ko'rsatiladi
    return {"ok": True, "seq": agent.lock_seq, "unlock_code": code}


@router.post("/agents/{agent_id}/unlock")
def unlock_agent(agent_id: int, request: Request, ctx: dict = Depends(require_role("admin")),
                 session: Session = Depends(get_session)):
    agent = session.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Qurilma topilmadi")
    was = agent.lock_screen or agent.lock_isolate
    agent.lock_screen = agent.lock_isolate = False
    agent.lock_code_hash = None
    session.add(agent)
    record(session, ctx["u"], "agent_unlock", f"{agent.hostname}" + ("" if was else " (bloklanmagan edi)"),
           ip=client_ip(request))
    session.commit()
    return {"ok": True}


class UsbBlockIn(BaseModel):
    on: bool = True


@router.post("/agents/{agent_id}/usb-block")
def usb_block_agent(agent_id: int, payload: UsbBlockIn, request: Request,
                    ctx: dict = Depends(require_role("admin")), session: Session = Depends(get_session)):
    """Shu kompyuter uchun alohida USB (olib yuriladigan disk) yozuvini bloklash/ochish.

    Global DLP siyosati (block_usb) BILAN birlashtiriladi: ikkalasidan biri yoqilsa — bloklanadi.
    Ekran blokidan farqli — ochish kodi kerak emas, bu faqat USB yozuvini to'sadi.
    """
    agent = session.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Qurilma topilmadi")
    agent.lock_usb = bool(payload.on)
    session.add(agent)
    record(session, ctx["u"], "agent_usb_block",
           f"{agent.hostname}: USB {'bloklandi' if payload.on else 'ochildi'}", ip=client_ip(request))
    session.commit()
    return {"ok": True, "block_usb": agent.lock_usb}


class AgentLockReport(BaseModel):
    agent_uid: str = Field(min_length=8, max_length=64)
    seq: int
    state: str = Field(pattern="^(applied|unlocked_by_code|apply_failed)$")
    code: str | None = Field(default=None, max_length=16)
    detail: str | None = Field(default=None, max_length=300)


@agent_router.post("/lock-report")
def lock_report(payload: AgentLockReport, session: Session = Depends(get_session)):
    """Agent: bloklash qo'llandi / oflayn kod bilan ochildi / qo'llab bo'lmadi."""
    agent = session.exec(select(Agent).where(Agent.agent_uid == payload.agent_uid)).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Avval /hello orqali ro'yxatdan o'ting")
    now = utcnow()
    title = {"applied": "Kompyuter bloklandi (agent tasdiqladi)",
             "unlocked_by_code": "Bloklash bir martalik kod bilan ochildi",
             "apply_failed": "Bloklashni qo'llab bo'lmadi"}[payload.state]
    sev = "warn"
    if payload.state == "applied" and payload.seq == agent.lock_seq:
        agent.lock_applied_at = now
    elif payload.state == "unlocked_by_code":
        ok = bool(agent.lock_code_hash and payload.code
                  and hmac.compare_digest(agent.lock_code_hash, code_hash(agent.agent_uid, payload.code)))
        if not ok:
            raise HTTPException(status_code=403, detail="Kod noto'g'ri")
        if payload.seq == agent.lock_seq:
            agent.lock_screen = agent.lock_isolate = False
            agent.lock_code_hash = None
        record(session, f"agent:{agent.hostname}", "agent_unlock_code", f"{agent.hostname} seq={payload.seq}")
    elif payload.state == "apply_failed":
        sev = "crit"
    session.add(Event(agent_id=agent.id, employee_id=Resolver(session, agent)(agent.last_os_user, now),
                      os_user=agent.last_os_user, type="agent", severity=sev, app="hp-dlp-agent", title=title,
                      text=payload.detail, details={"action": f"lock_{payload.state}", "seq": payload.seq},
                      occurred_at=now))
    session.add(agent)
    session.commit()
    return {"ok": True}
