"""Panel → server yo'nalishi (asosan o'qish). Token bilan himoyalangan.

Ro'yxatlar sahifalanadi: {items, total, limit, offset}.
"""
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, Query, HTTPException, UploadFile, File, Request
from fastapi.responses import FileResponse
from sqlmodel import Session, select, func
from sqlalchemy import or_

import os

import logging

from ..auth import require_dashboard, require_role, require_content, sign_media, client_ip
from ..audit import record
from ..config import settings
from ..database import get_session
from ..models import Agent, Event, Screenshot, CapturedFile, Detection, Policy, AuditLog, utcnow
from ..schemas import (
    AgentOut, EventOut, OverviewOut, ScreenshotOut, AgentUpdate, FileOut,
    DetectionOut, PolicyOut, PolicyUpdate, AuditOut, LicenseOut,
)
from .. import licensing
from .ingest import seats_used

router = APIRouter(prefix="/api/v1", tags=["dashboard"], dependencies=[Depends(require_dashboard)])

ONLINE_WINDOW = timedelta(minutes=5)


def _count(session: Session, model) -> int:
    return session.exec(select(func.count()).select_from(model)).one()


# ---------- Agentlar ----------
@router.get("/agents")
def list_agents(limit: int = Query(50, le=200), offset: int = 0, session: Session = Depends(get_session)):
    total = _count(session, Agent)
    rows = session.exec(select(Agent).order_by(Agent.last_seen.desc()).offset(offset).limit(limit)).all()
    items = [AgentOut.model_validate(a, from_attributes=True) for a in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.patch("/agents/{agent_id}", response_model=AgentOut)
def update_agent(agent_id: int, payload: AgentUpdate, ctx: dict = Depends(require_role("admin")), session: Session = Depends(get_session)):
    agent = session.get(Agent, agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent topilmadi")
    if payload.display_name is not None:
        agent.display_name = payload.display_name.strip() or None
    if payload.note is not None:
        agent.note = payload.note.strip() or None
    if payload.active is not None:
        agent.active = payload.active
    session.add(agent)
    record(session, ctx.get("u"), "agent_update", f"{agent.hostname} → {agent.display_name or '—'}")
    session.commit()
    session.refresh(agent)
    return agent


# ---------- Davr (vaqt oralig'i) filtri ----------
def _day_bounds(day: str):
    """'YYYY-MM-DD' -> (kun boshi, kun oxiri) UTC."""
    start = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def _bound(v: str, end: bool):
    """'YYYY-MM-DD' (UTC kun) yoki aniq ISO vaqt ('2026-12-10T19:00:00Z' — panel mahalliy kunni yuboradi)."""
    if "T" in v:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    s, e = _day_bounds(v)
    return e if end else s


def _period(frm: str | None, to: str | None):
    """Davr: from/to — kun yoki ISO vaqt (ikkalasi ixtiyoriy). Kun berilsa 'to' kuni ham kiradi;
    ISO vaqt berilsa 'to' — eksklyuziv chegara."""
    s = e = None
    try:
        if frm:
            s = _bound(frm, end=False)
    except ValueError:
        pass
    try:
        if to:
            e = _bound(to, end=True)
    except ValueError:
        pass
    return s, e


def _with_period(conds: list, col, frm, to) -> list:
    s, e = _period(frm, to)
    if s:
        conds.append(col >= s)
    if e:
        conds.append(col < e)
    return conds


def _paged(session: Session, model, conds: list, order_col, limit: int, offset: int):
    base = select(model)
    cnt = select(func.count()).select_from(model)
    for c in conds:
        base = base.where(c)
        cnt = cnt.where(c)
    total = session.exec(cnt).one()
    rows = session.exec(base.order_by(order_col.desc()).offset(offset).limit(limit)).all()
    return total, rows


PeriodFrom = Query(None, alias="from")


# ---------- Hodisalar ----------
@router.get("/events", dependencies=[Depends(require_content)])
def list_events(
    limit: int = Query(50, le=200), offset: int = 0,
    severity: str | None = None, severities: str | None = None,
    type: str | None = None, types: str | None = None,
    day: str | None = None, app: str | None = None, agent_id: int | None = None,
    employee_id: int | None = None, title: str | None = None, q: str | None = None,
    frm: str | None = PeriodFrom, to: str | None = None,
    session: Session = Depends(get_session),
):
    conds = []
    if severity:
        conds.append(Event.severity == severity)
    if severities:
        conds.append(Event.severity.in_([s.strip() for s in severities.split(",") if s.strip()]))
    if type:
        conds.append(Event.type == type)
    if types:
        wanted = [t.strip() for t in types.split(",") if t.strip()]
        if wanted:
            conds.append(Event.type.in_(wanted))
    if app:
        conds.append(Event.app == app)
    if agent_id:
        conds.append(Event.agent_id == agent_id)
    if employee_id:
        conds.append(Event.employee_id == employee_id)
    if title:
        conds.append(Event.title == title)
    if q:
        like = f"%{q}%"
        conds.append(or_(Event.text.ilike(like), Event.title.ilike(like), Event.app.ilike(like)))
    if day:
        _with_period(conds, Event.occurred_at, day, day)
    _with_period(conds, Event.occurred_at, frm, to)
    total, rows = _paged(session, Event, conds, Event.occurred_at, limit, offset)
    items = [EventOut.model_validate(e, from_attributes=True) for e in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/events/{event_id}", response_model=EventOut, dependencies=[Depends(require_content)])
def get_event(event_id: int, request: Request, ctx: dict = Depends(require_content), session: Session = Depends(get_session)):
    e = session.get(Event, event_id)
    if not e:
        raise HTTPException(status_code=404, detail="Hodisa topilmadi")
    record(session, ctx.get("u"), "event_view", f"#{e.id} {e.type}", ip=client_ip(request))
    session.commit()
    return EventOut.model_validate(e, from_attributes=True)


# ---------- Skrinshotlar ----------
@router.get("/screenshots", dependencies=[Depends(require_content)])
def list_screenshots(limit: int = Query(40, le=200), offset: int = 0, agent_id: int | None = None,
                     employee_id: int | None = None,
                     frm: str | None = PeriodFrom, to: str | None = None,
                     session: Session = Depends(get_session)):
    conds = [Screenshot.agent_id == agent_id] if agent_id else []
    if employee_id:
        conds.append(Screenshot.employee_id == employee_id)
    _with_period(conds, Screenshot.occurred_at, frm, to)
    total, rows = _paged(session, Screenshot, conds, Screenshot.occurred_at, limit, offset)
    items = [ScreenshotOut(id=s.id, agent_id=s.agent_id, employee_id=s.employee_id, url=sign_media(s.path), app=s.app, title=s.title, occurred_at=s.occurred_at) for s in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


# ---------- Fayllar ----------
def _file_out(f: CapturedFile, with_text: bool = False) -> FileOut:
    return FileOut(id=f.id, agent_id=f.agent_id, employee_id=f.employee_id, filename=f.filename, url=sign_media(f.path),
                   source_path=f.source_path, source_url=f.source_url, context_app=f.context_app,
                   context_title=f.context_title, size=f.size, mime=f.mime, channel=f.channel,
                   severity=f.severity, occurred_at=f.occurred_at, extract_method=f.extract_method,
                   text=(f.content_text if with_text else None))


@router.get("/files/{file_id}", response_model=FileOut)
def open_file(file_id: int, request: Request, ctx: dict = Depends(require_content), session: Session = Depends(get_session)):
    """Faylni ochish (hujjat ichidagi matn bilan) — audit jurnaliga 'kim ko'rdi' yoziladi."""
    f = session.get(CapturedFile, file_id)
    if not f:
        raise HTTPException(status_code=404, detail="Fayl topilmadi")
    record(session, ctx.get("u"), "file_view", f.filename, ip=client_ip(request))
    session.commit()
    return _file_out(f, with_text=True)


@router.get("/files/{file_id}/download", dependencies=[Depends(require_content)])
def download_file(file_id: int, request: Request, ctx: dict = Depends(require_content), session: Session = Depends(get_session)):
    """Ushlangan faylni asl nomi bilan yuklab olish — audit jurnaliga 'kim yuklab oldi' yoziladi."""
    f = session.get(CapturedFile, file_id)
    if not f:
        raise HTTPException(status_code=404, detail="Fayl topilmadi")
    full = os.path.realpath(os.path.join(settings.media_dir, f.path))
    root = os.path.realpath(settings.media_dir)
    if not full.startswith(root + os.sep) or not os.path.exists(full):
        raise HTTPException(status_code=404, detail="Fayl diskda topilmadi")
    record(session, ctx.get("u"), "file_download", f.filename, ip=client_ip(request))
    session.commit()
    return FileResponse(full, filename=f.filename, media_type=f.mime or "application/octet-stream")


@router.get("/files", dependencies=[Depends(require_content)])
def list_files(limit: int = Query(50, le=200), offset: int = 0, agent_id: int | None = None,
               employee_id: int | None = None, channel: str | None = None, severity: str | None = None, q: str | None = None,
               frm: str | None = PeriodFrom, to: str | None = None,
               session: Session = Depends(get_session)):
    conds = []
    if agent_id:
        conds.append(CapturedFile.agent_id == agent_id)
    if employee_id:
        conds.append(CapturedFile.employee_id == employee_id)
    if channel:
        conds.append(CapturedFile.channel == channel)
    if severity:
        conds.append(CapturedFile.severity == severity)
    if q:
        like = f"%{q}%"
        conds.append(or_(CapturedFile.filename.ilike(like), CapturedFile.content_text.ilike(like)))
    _with_period(conds, CapturedFile.occurred_at, frm, to)
    total, rows = _paged(session, CapturedFile, conds, CapturedFile.occurred_at, limit, offset)
    return {"items": [_file_out(f) for f in rows], "total": total, "limit": limit, "offset": offset}


# ---------- Aniqlashlar (DLP) ----------
@router.get("/detections", dependencies=[Depends(require_content)])
def list_detections(limit: int = Query(50, le=200), offset: int = 0, agent_id: int | None = None,
                    employee_id: int | None = None, kind: str | None = None, source: str | None = None,
                    frm: str | None = PeriodFrom, to: str | None = None,
                    session: Session = Depends(get_session)):
    conds = []
    if agent_id:
        conds.append(Detection.agent_id == agent_id)
    if employee_id:
        conds.append(Detection.employee_id == employee_id)
    if kind:
        conds.append(Detection.kinds.ilike(f"%{kind}%"))
    if source:
        conds.append(Detection.source == source)
    _with_period(conds, Detection.occurred_at, frm, to)
    total, rows = _paged(session, Detection, conds, Detection.occurred_at, limit, offset)
    items = [DetectionOut.model_validate(d, from_attributes=True) for d in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


# ---------- Siyosat ----------
@router.get("/policy", response_model=PolicyOut)
def get_policy(session: Session = Depends(get_session)):
    p = session.get(Policy, 1) or Policy(id=1)
    return PolicyOut.model_validate(p, from_attributes=True)


@router.put("/policy", response_model=PolicyOut)
def update_policy(payload: PolicyUpdate, ctx: dict = Depends(require_role("admin")), session: Session = Depends(get_session)):
    p = session.get(Policy, 1)
    if p is None:
        p = Policy(id=1)
        session.add(p)
    for field in ("keywords", "detect_cards", "detect_passport", "block_usb", "watermark",
                  "watermark_opacity", "watermark_color", "ocr_max_mb", "retention_days", "dedupe_minutes"):
        val = getattr(payload, field)
        if val is not None:
            setattr(p, field, val)
    p.updated_at = utcnow()
    session.add(p)
    record(session, ctx.get("u"), "policy_update", None)
    session.commit()
    session.refresh(p)
    return PolicyOut.model_validate(p, from_attributes=True)


# ---------- Audit jurnali ----------
@router.get("/audit")
def list_audit(limit: int = Query(50, le=200), offset: int = 0,
               frm: str | None = PeriodFrom, to: str | None = None,
               ctx: dict = Depends(require_role("admin", "auditor")), session: Session = Depends(get_session)):
    total, rows = _paged(session, AuditLog, _with_period([], AuditLog.created_at, frm, to),
                         AuditLog.created_at, limit, offset)
    items = [AuditOut.model_validate(a, from_attributes=True) for a in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


# ---------- Ma'lumotni tozalash (saqlash muddati) ----------
@router.post("/maintenance/cleanup")
def cleanup(days: int | None = Query(None, ge=7, le=3650), ctx: dict = Depends(require_role("superadmin")), session: Session = Depends(get_session)):
    """Saqlash muddatidan oshgan ma'lumotlarni o'chiradi."""
    p = session.get(Policy, 1)
    retention = days or (p.retention_days if p else 90)
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention)

    # Fayllarni diskdan ham o'chirish
    old_files = session.exec(select(CapturedFile).where(CapturedFile.occurred_at < cutoff)).all()
    old_shots = session.exec(select(Screenshot).where(Screenshot.occurred_at < cutoff)).all()
    removed_files = 0
    for f in old_files + old_shots:
        try:
            os.remove(os.path.join(settings.media_dir, f.path))
            removed_files += 1
        except OSError:
            pass

    counts = {}
    for model, field in [(Event, Event.occurred_at), (Detection, Detection.occurred_at),
                         (CapturedFile, CapturedFile.occurred_at), (Screenshot, Screenshot.occurred_at)]:
        rows = session.exec(select(model).where(field < cutoff)).all()
        counts[model.__name__] = len(rows)
        for r in rows:
            session.delete(r)
    record(session, ctx.get("u"), "cleanup", f"{retention} kun")
    session.commit()
    return {"retention_days": retention, "deleted": counts, "media_removed": removed_files}


# ---------- Litsenziya ----------
@router.get("/license", response_model=LicenseOut)
def license_status(session: Session = Depends(get_session)):
    """Litsenziya holati + band qilingan seat soni (panel gauge uchun)."""
    st = licensing.status()
    return LicenseOut(
        mode=st.mode, valid=st.valid, max_agents=st.max_agents,
        seats_used=seats_used(session), org_name=st.org_name, license_id=st.license_id,
        features=st.features, expires_at=st.expires_at, days_left=st.days_left, reason=st.reason,
    )


@router.post("/license", response_model=LicenseOut)
async def upload_license(
    file: UploadFile = File(...),
    ctx: dict = Depends(require_role("superadmin")),
    session: Session = Depends(get_session),
):
    """Superadmin yangi litsenziya faylini yuklaydi — darhol tekshiriladi va saqlanadi."""
    content = await file.read()
    # Avval vaqtinchalik tekshirish uchun yoziб, so'ng qabul qilsak almashtiramiz
    import os as _os
    tmp = settings.license_file + ".new"
    try:
        with open(tmp, "wb") as out:
            out.write(content)
        st = licensing.evaluate(tmp, settings.license_pubkey,
                                bind_hardware=settings.license_bind_hardware,
                                dev_max_agents=settings.license_dev_max_agents)
        if st.mode in ("invalid", "hw_mismatch"):
            _os.remove(tmp)
            raise HTTPException(status_code=400, detail=f"Litsenziya qabul qilinmadi: {st.reason}")
        _os.replace(tmp, settings.license_file)   # atomik almashtirish
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        logging.getLogger("license").exception("Litsenziyani saqlashda xato: %s", e)
        raise HTTPException(status_code=400, detail="Litsenziyani saqlab bo'lmadi")

    st = licensing.refresh(settings.license_file, settings.license_pubkey,
                           bind_hardware=settings.license_bind_hardware,
                           dev_max_agents=settings.license_dev_max_agents)
    record(session, ctx.get("u"), "license_upload", st.license_id or st.mode)
    session.commit()
    return LicenseOut(mode=st.mode, valid=st.valid, max_agents=st.max_agents,
                      seats_used=seats_used(session), org_name=st.org_name, license_id=st.license_id,
                      features=st.features, expires_at=st.expires_at, days_left=st.days_left, reason=st.reason)


# ---------- Global qidiruv ----------
def _snippet(text: str | None, q: str, width: int = 90) -> str | None:
    """Hujjat matnidan topilgan so'z atrofidagi parcha."""
    if not text:
        return None
    i = text.lower().find(q.lower())
    if i < 0:
        return None
    a, b = max(0, i - width), min(len(text), i + len(q) + width)
    return ("…" if a else "") + " ".join(text[a:b].split()) + ("…" if b < len(text) else "")


@router.get("/search", dependencies=[Depends(require_content)])
def global_search(
    request: Request,
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(50, le=200), offset: int = 0, agent_id: int | None = None,
    employee_id: int | None = None,
    frm: str | None = PeriodFrom, to: str | None = None,
    ctx: dict = Depends(require_content),
    session: Session = Depends(get_session),
):
    """Barcha ushlangan matn va fayllar (hujjat ICHIDAGI matn ham — docx/xlsx/pdf/skan OCR) bo'yicha qidiruv."""
    if offset == 0:   # faqat yangi qidiruvni yozamiz (sahifalashni emas)
        record(session, ctx.get("u"), "search", q, ip=client_ip(request))
        session.commit()
    like = f"%{q}%"
    CAP = 500  # har manbadan eng ko'pi (eng yangilari); jami son COUNT bilan aniq

    ev_conds = _with_period([or_(Event.text.ilike(like), Event.title.ilike(like), Event.app.ilike(like))],
                            Event.occurred_at, frm, to)
    cf_conds = _with_period([or_(CapturedFile.filename.ilike(like), CapturedFile.context_title.ilike(like),
                                 CapturedFile.source_url.ilike(like), CapturedFile.content_text.ilike(like))],
                            CapturedFile.occurred_at, frm, to)
    if agent_id:
        ev_conds.append(Event.agent_id == agent_id)
        cf_conds.append(CapturedFile.agent_id == agent_id)
    if employee_id:
        ev_conds.append(Event.employee_id == employee_id)
        cf_conds.append(CapturedFile.employee_id == employee_id)
    ev_total, ev_rows = _paged(session, Event, ev_conds, Event.occurred_at, CAP, 0)
    cf_total, cf_rows = _paged(session, CapturedFile, cf_conds, CapturedFile.occurred_at, CAP, 0)

    merged = []
    for e in ev_rows:
        merged.append({"source": "event", "id": e.id, "agent_id": e.agent_id, "employee_id": e.employee_id,
                       "channel": e.channel or e.type, "type": e.type, "text": e.text or e.title or "",
                       "app": e.app, "severity": e.severity, "occurred_at": e.occurred_at})
    for f in cf_rows:
        inside = q.lower() not in (f.filename or "").lower()
        merged.append({"source": "file", "id": f.id, "agent_id": f.agent_id, "employee_id": f.employee_id,
                       "channel": f.channel or "file", "type": "file", "text": f.filename,
                       "snippet": _snippet(f.content_text, q) if inside else None,
                       "extract_method": f.extract_method,
                       "app": f.context_app, "severity": f.severity, "occurred_at": f.occurred_at})
    merged.sort(key=lambda r: r["occurred_at"], reverse=True)
    return {"items": merged[offset: offset + limit], "total": ev_total + cf_total,
            "limit": limit, "offset": offset, "capped": len(ev_rows) >= CAP or len(cf_rows) >= CAP,
            "window": len(merged)}


@router.post("/maintenance/reindex-files")
def reindex_files(limit: int = Query(300, le=5000), ctx: dict = Depends(require_role("superadmin")),
                  session: Session = Depends(get_session)):
    """Avval ushlangan (matni chiqarilmagan) fayllarni qayta o'qish: hujjat matni + DLP tekshiruvi."""
    from ..extract import extract_document
    from .ingest import _scan, _policy
    _om = _policy(session).ocr_max_mb
    ocr_max_bytes = None if _om is None else _om * 1024 * 1024   # 0 -> OCR o'chiq
    rows = session.exec(select(CapturedFile).where(CapturedFile.extract_method.is_(None))
                        .order_by(CapturedFile.occurred_at.desc()).limit(limit)).all()
    done = found = 0
    for f in rows:
        full = os.path.join(settings.media_dir, f.path)
        try:
            data = open(full, "rb").read()
        except OSError:
            f.extract_method = "missing"
            session.add(f)
            continue
        text, method = extract_document(data, f.filename, f.mime, ocr_max_bytes)
        f.content_text, f.extract_method = (text or None), (method or "none")
        matches = _scan(session, text) if text else []
        if matches:
            f.severity = "crit"
            exists = session.exec(select(Detection).where(Detection.source == "file", Detection.ref_id == f.id)).first()
            if not exists:
                pre = "[OCR] " if method in ("ocr", "ocr-pdf") else (f"[{method.upper()}] " if method != "text" else "")
                session.add(Detection(agent_id=f.agent_id, source="file", ref_id=f.id,
                                      kinds=",".join(sorted({m["kind"] for m in matches})),
                                      snippet=pre + "; ".join(m["sample"] for m in matches)[:200],
                                      occurred_at=f.occurred_at))
                found += 1
        session.add(f)
        done += 1
    record(session, ctx.get("u"), "reindex", f"{done} fayl")
    session.commit()
    left = session.exec(select(func.count()).select_from(CapturedFile).where(CapturedFile.extract_method.is_(None))).one()
    return {"processed": done, "new_detections": found, "remaining": left}


# ---------- Statistika ----------
def _stat_range(hours: int, frm: str | None, to: str | None):
    """Davr berilsa — o'sha oraliq; aks holda so'nggi `hours` soat."""
    s, e = _period(frm, to)
    if s or e:
        return s, e
    return datetime.now(timezone.utc) - timedelta(hours=hours), None


def _range_conds(col, s, e) -> list:
    return [c for c in ((col >= s) if s else None, (col < e) if e else None) if c is not None]


@router.get("/stats/overview", response_model=OverviewOut)
def overview(frm: str | None = PeriodFrom, to: str | None = None, session: Session = Depends(get_session)):
    now = datetime.now(timezone.utc)
    s, e = _stat_range(24, frm, to)
    online_since = now - ONLINE_WINDOW

    def cnt(model, *conds):
        q = select(func.count()).select_from(model)
        for c in conds:
            q = q.where(c)
        return session.exec(q).one()

    return OverviewOut(
        agents_total=cnt(Agent),
        agents_online=cnt(Agent, Agent.last_seen >= online_since),
        events_today=cnt(Event, *_range_conds(Event.occurred_at, s, e)),
        alerts_today=cnt(Event, *_range_conds(Event.occurred_at, s, e), Event.severity.in_(["warn", "crit"])),
        detections_today=cnt(Detection, *_range_conds(Detection.occurred_at, s, e)),
    )


@router.get("/stats/event-types")
def event_types(hours: int = Query(24, le=8760), frm: str | None = PeriodFrom, to: str | None = None,
                session: Session = Depends(get_session)):
    s, e = _stat_range(hours, frm, to)
    q = select(Event.type, func.count())
    for c in _range_conds(Event.occurred_at, s, e):
        q = q.where(c)
    rows = session.exec(q.group_by(Event.type)).all()
    return [{"type": t, "count": c} for t, c in sorted(rows, key=lambda x: -x[1])]


@router.get("/stats/worktime", dependencies=[Depends(require_content)])
def worktime(day: str | None = None, frm: str | None = PeriodFrom, to: str | None = None,
             session: Session = Depends(get_session)):
    """Har bir agent uchun ish vaqti: boshlanish, tugash, faol vaqt, hodisalar soni."""
    ps, pe = _period(frm, to)
    if ps and pe:
        start, end = ps, pe
    elif day:
        try:
            start, end = _day_bounds(day)
        except ValueError:
            start = datetime.now(timezone.utc) - timedelta(hours=24); end = datetime.now(timezone.utc)
    else:
        start, end = _day_bounds(datetime.now(timezone.utc).strftime("%Y-%m-%d"))

    rows = session.exec(select(Event.agent_id, Event.occurred_at, Event.type, Event.details)
                        .where(Event.occurred_at >= start, Event.occurred_at < end)).all()
    agents = {a.id: (a.display_name or a.full_name or a.hostname) for a in session.exec(select(Agent)).all()}
    by_agent: dict[int, dict] = {}
    for aid, at, typ, det in rows:
        g = by_agent.setdefault(aid, {"first": at, "last": at, "active_seconds": 0, "events": 0})
        g["first"] = min(g["first"], at)
        g["last"] = max(g["last"], at)
        g["events"] += 1
        if typ == "active_window" and isinstance(det, dict):
            g["active_seconds"] += det.get("duration_sec", 0) or 0
    out = [{"agent_id": aid, "name": agents.get(aid, f"#{aid}"), "first": g["first"], "last": g["last"],
            "active_seconds": g["active_seconds"], "events": g["events"]} for aid, g in by_agent.items()]
    return sorted(out, key=lambda x: x["name"])


def _usage(session: Session, typ: str, keyfn, hours, frm, to, agent_id, employee_id=None):
    s, e = _stat_range(hours, frm, to)
    q = select(Event.app, Event.title, Event.details).where(Event.type == typ, *_range_conds(Event.occurred_at, s, e))
    if agent_id:
        q = q.where(Event.agent_id == agent_id)
    if employee_id:
        q = q.where(Event.employee_id == employee_id)
    totals: dict[str, dict] = {}
    for app, title, det in session.exec(q).all():
        key = keyfn(app, title) or "—"
        sec = (det.get("duration_sec", 0) or 0) if isinstance(det, dict) else 0
        t = totals.setdefault(key, {"seconds": 0, "count": 0})
        t["seconds"] += sec
        t["count"] += 1
    return totals


@router.get("/stats/app-usage", dependencies=[Depends(require_content)])
def app_usage(hours: int = Query(24, le=8760), agent_id: int | None = None, employee_id: int | None = None,
              frm: str | None = PeriodFrom, to: str | None = None, session: Session = Depends(get_session)):
    totals = _usage(session, "active_window", lambda app, title: app, hours, frm, to, agent_id, employee_id)
    out = [{"app": a, "seconds": v["seconds"], "count": v["count"]} for a, v in totals.items()]
    return sorted(out, key=lambda x: -x["seconds"])


@router.get("/stats/message-apps", dependencies=[Depends(require_content)])
def message_apps(session: Session = Depends(get_session)):
    """Yozishmalarda uchragan dasturlar ro'yxati (filter uchun)."""
    rows = session.exec(
        select(Event.app).where(Event.type.in_(["keyboard", "clipboard", "telegram", "email"]),
                                Event.app.is_not(None)).distinct()
    ).all()
    return sorted({a for a in rows if a})


@router.get("/stats/site-usage", dependencies=[Depends(require_content)])
def site_usage(hours: int = Query(24, le=8760), agent_id: int | None = None, employee_id: int | None = None,
               frm: str | None = PeriodFrom, to: str | None = None, session: Session = Depends(get_session)):
    """Veb-saytlarda o'tkazilgan vaqt (masalan kun.uz'da qancha)."""
    totals = _usage(session, "web", lambda app, title: title, hours, frm, to, agent_id, employee_id)
    out = [{"site": s, "seconds": v["seconds"], "count": v["count"]} for s, v in totals.items()]
    return sorted(out, key=lambda x: -x["seconds"])


# ---------- Faoliyat tasmasi: xodimning BARCHA izlari bitta vaqt chizig'ida ----------
@router.get("/timeline", dependencies=[Depends(require_content)])
def timeline(employee_id: int | None = None, agent_id: int | None = None,
             limit: int = Query(100, le=500), offset: int = Query(0, ge=0, le=20000),
             types: str | None = None,
             frm: str | None = PeriodFrom, to: str | None = None, session: Session = Depends(get_session)):
    """Hodisalar (oyna, klaviatura, bufer, veb, Telegram, USB, chop etish, dastur, seans, agent holati),
    ushlangan fayllar va skrinshotlar — eng yangisidan. Hech narsa yashirilmaydi; har yozuvning turi aniq."""
    if not employee_id and not agent_id:
        raise HTTPException(status_code=400, detail="employee_id yoki agent_id kerak")
    want = {t.strip() for t in (types or "").split(",") if t.strip()}
    n = limit + offset

    def scope(model):
        c = []
        if employee_id:
            c.append(model.employee_id == employee_id)
        if agent_id:
            c.append(model.agent_id == agent_id)
        return c

    items = []
    if not want or want - {"file", "screenshot"}:
        ec = _with_period(scope(Event), Event.occurred_at, frm, to)
        if want - {"file", "screenshot"}:
            ec.append(Event.type.in_(list(want - {"file", "screenshot"})))
        for e in session.exec(select(Event).where(*ec).order_by(Event.occurred_at.desc()).limit(n)).all():
            d = e.details if isinstance(e.details, dict) else {}
            items.append({"kind": "event", "id": e.id, "at": e.occurred_at, "type": e.type, "app": e.app,
                          "title": e.title, "text": (e.text or "")[:300] or None, "severity": e.severity,
                          "details": {k: d[k] for k in ("action", "url", "duration_sec", "direction", "chat", "printer",
                                                        "pages", "path", "from", "idle_sec", "locked_sec", "kind")
                                      if k in d}})
    if not want or "file" in want:
        fc = _with_period(scope(CapturedFile), CapturedFile.occurred_at, frm, to)
        for f in session.exec(select(CapturedFile).where(*fc).order_by(CapturedFile.occurred_at.desc()).limit(n)).all():
            items.append({"kind": "file", "id": f.id, "at": f.occurred_at, "type": "file", "app": f.context_app,
                          "title": f.filename, "text": f.context_title, "severity": f.severity,
                          "details": {"channel": f.channel, "size": f.size, "path": f.source_path,
                                      "extract": f.extract_method}})
    if not want or "screenshot" in want:
        sc = _with_period(scope(Screenshot), Screenshot.occurred_at, frm, to)
        for s in session.exec(select(Screenshot).where(*sc).order_by(Screenshot.occurred_at.desc()).limit(n)).all():
            items.append({"kind": "screenshot", "id": s.id, "at": s.occurred_at, "type": "screenshot", "app": s.app,
                          "title": s.title, "text": None, "severity": "info", "url": sign_media(s.path), "details": {}})
    items.sort(key=lambda x: x["at"], reverse=True)
    return {"items": items[offset:offset + limit], "offset": offset, "limit": limit,
            "has_more": len(items) > offset + limit}
