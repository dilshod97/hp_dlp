"""Messenjer (Telegram) yozishmalarini qayta tiklash — Datagaze uslubidagi chat ko'rinishi uchun.

Manbalar (agent yuboradigan mavjud ma'lumotdan):
  - type=telegram hodisalari: oynada ko'ringan xabarlar; title = chat nomi,
    details.direction = "in"/"out" (bo'lsa), aks holda "in" deb olinadi.
  - Telegram'da terilgan klaviatura / bufer matni -> chiquvchi ("out") xabar.
  - context_app=Telegram bo'lgan ushlangan fayllar -> fayl xabari
    (bufer orqali = yuborilgan "out", qolgani = qabul qilingan "in").
Chat nomi oyna sarlavhasidan tozalanadi: "(2) Alisher — Telegram" -> "Alisher".
"""
import re
import time

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_, and_, false
from sqlmodel import Session, select, func

from ..auth import require_content, client_ip
from ..audit import record
from ..database import get_session
from ..models import Event, CapturedFile
from .dashboard import _period

# Faqat kuzatuv huquqi bor rollar (admin/operator/superadmin); auditor ko'rmaydi
router = APIRouter(prefix="/api/v1/messenger", tags=["messenger"], dependencies=[Depends(require_content)])

_INVIS = re.compile(r"[‎‏‪-‮]")
TG_EVENT = or_(Event.type == "telegram",
               and_(Event.type.in_(["keyboard", "clipboard"]), Event.app.ilike("%telegram%")))
TG_FILE = CapturedFile.context_app.ilike("%telegram%")


def chat_name(title: str | None) -> str:
    t = _INVIS.sub("", title or "").strip()
    t = re.sub(r"^\(\d+\)\s*", "", t)                                   # "(3) " — o'qilmaganlar soni
    t = re.sub(r"\s*[—–-]\s*Telegram.*$", "", t, flags=re.I)             # " — Telegram"
    t = re.sub(r"\s*[—–-]?\s*\(\d+\)\s*$", "", t).strip()                # "Ali (2)"
    return t


def _title_cond(col, titles: list):
    vals = [x for x in titles if x is not None]
    conds = [col.in_(vals)] if vals else []
    if None in titles:
        conds.append(col.is_(None))
    return or_(*conds) if conds else false()


_VIEWED: dict[tuple, float] = {}   # (foydalanuvchi, agent, chat) -> oxirgi audit vaqti


def _audit_once(session, ctx, request, agent_id, chat) -> None:
    """Panel chatni har 10 soniyada yangilaydi — audit'ga 30 daqiqada bir marta yozamiz."""
    key = (ctx.get("u"), agent_id, chat)
    now = time.time()
    if now - _VIEWED.get(key, 0) > 1800:
        _VIEWED[key] = now
        record(session, ctx.get("u"), "chat_view", f"agent#{agent_id}: {chat or '?'}", ip=client_ip(request))
        session.commit()


def _rng(col, frm, to) -> list:
    s, e = _period(frm, to)
    return [c for c in ((col >= s) if s else None, (col < e) if e else None) if c is not None]


def _direction(e: Event) -> str:
    if e.type in ("keyboard", "clipboard"):
        return "out"
    d = (e.details or {}).get("direction") if isinstance(e.details, dict) else None
    return d if d in ("in", "out") else "in"


@router.get("/chats")
def list_chats(agent_id: int | None = None, frm: str | None = Query(None, alias="from"), to: str | None = None,
               session: Session = Depends(get_session)):
    """Chatlar ro'yxati: har (xodim, chat) uchun xabar/fayl soni, oxirgi vaqt va oxirgi xabar."""
    groups: dict[tuple, dict] = {}

    def grp(aid, title):
        key = (aid, chat_name(title))
        g = groups.setdefault(key, {"agent_id": aid, "chat": key[1], "count": 0, "files": 0,
                                    "last_at": None, "titles": set(), "ftitles": set()})
        return g

    ev = select(Event.agent_id, Event.title, func.count(), func.max(Event.occurred_at)).where(TG_EVENT, *_rng(Event.occurred_at, frm, to))
    if agent_id:
        ev = ev.where(Event.agent_id == agent_id)
    for aid, title, cnt, last in session.exec(ev.group_by(Event.agent_id, Event.title)).all():
        g = grp(aid, title)
        g["count"] += cnt
        g["titles"].add(title)
        g["last_at"] = max(filter(None, [g["last_at"], last]))

    fq = select(CapturedFile.agent_id, CapturedFile.context_title, func.count(),
                func.max(CapturedFile.occurred_at)).where(TG_FILE, *_rng(CapturedFile.occurred_at, frm, to))
    if agent_id:
        fq = fq.where(CapturedFile.agent_id == agent_id)
    for aid, title, cnt, last in session.exec(fq.group_by(CapturedFile.agent_id, CapturedFile.context_title)).all():
        g = grp(aid, title)
        g["files"] += cnt
        g["ftitles"].add(title)
        g["last_at"] = max(filter(None, [g["last_at"], last]))

    chats = sorted(groups.values(), key=lambda g: g["last_at"] or "", reverse=True)[:200]
    out = []
    for g in chats:
        last_text, last_dir = "", "in"
        if g["titles"]:
            e = session.exec(select(Event).where(TG_EVENT, Event.agent_id == g["agent_id"],
                                                 _title_cond(Event.title, list(g["titles"])))
                             .order_by(Event.occurred_at.desc()).limit(1)).first()
            if e:
                last_text, last_dir = (e.text or e.title or ""), _direction(e)
        if not last_text and g["ftitles"]:
            f = session.exec(select(CapturedFile).where(TG_FILE, CapturedFile.agent_id == g["agent_id"],
                                                        _title_cond(CapturedFile.context_title, list(g["ftitles"])))
                             .order_by(CapturedFile.occurred_at.desc()).limit(1)).first()
            if f:
                last_text = f"📎 {f.filename}"
        out.append({"agent_id": g["agent_id"], "chat": g["chat"], "count": g["count"], "files": g["files"],
                    "last_at": g["last_at"], "last_text": last_text[:120], "last_dir": last_dir})
    return out


@router.get("/messages")
def chat_messages(request: Request, agent_id: int, chat: str = "", limit: int = Query(300, le=1000),
                  frm: str | None = Query(None, alias="from"), to: str | None = None,
                  ctx: dict = Depends(require_content), session: Session = Depends(get_session)):
    """Bitta chat xabarlari (eski -> yangi). Matn va fayllar bitta oqimda. Ochilgani audit'ga yoziladi."""
    titles = [t for t in session.exec(select(Event.title).where(TG_EVENT, Event.agent_id == agent_id).distinct()).all()
              if chat_name(t) == chat]
    ftitles = [t for t in session.exec(select(CapturedFile.context_title)
                                          .where(TG_FILE, CapturedFile.agent_id == agent_id).distinct()).all()
               if chat_name(t) == chat]
    msgs = []
    if titles:
        rows = session.exec(select(Event).where(TG_EVENT, Event.agent_id == agent_id, _title_cond(Event.title, titles),
                                                *_rng(Event.occurred_at, frm, to))
                            .order_by(Event.occurred_at.desc()).limit(limit)).all()
        for e in rows:
            flagged = e.severity == "crit" or (isinstance(e.details, dict) and bool(e.details.get("dlp")))
            msgs.append({"kind": "text", "id": f"e{e.id}", "direction": _direction(e), "text": e.text or e.title or "",
                         "source": e.type, "flag": flagged, "at": e.occurred_at})
    if ftitles:
        rows = session.exec(select(CapturedFile).where(TG_FILE, CapturedFile.agent_id == agent_id,
                                                       _title_cond(CapturedFile.context_title, ftitles),
                                                       *_rng(CapturedFile.occurred_at, frm, to))
                            .order_by(CapturedFile.occurred_at.desc()).limit(limit)).all()
        for f in rows:
            msgs.append({"kind": "file", "id": f"f{f.id}", "direction": "out" if f.channel == "clipboard" else "in",
                         "file": {"id": f.id, "filename": f.filename, "size": f.size, "mime": f.mime},
                         "flag": f.severity == "crit", "at": f.occurred_at})
    msgs.sort(key=lambda m: m["at"])
    _audit_once(session, ctx, request, agent_id, chat)
    return msgs[-limit:]
