"""Hisobotlar va eksport — panel API (faqat kuzatuv ma'lumotini ko'ra oladigan rollar).

- GET /reports                      — mavjud hisobot turlari (UI tablari uchun)
- GET /reports/{kind}               — hisobot ma'lumoti (JSON) — panelда jadval/KPI
- GET /reports/{kind}/export        — hisobotni fayl qilib yuklab olish (csv/xlsx/pdf)
- GET /export/{dataset}             — ro'yxatni (events/detections/files) fayl qilib yuklab olish

Davr (from/to), xodim (employee_id) va ro'yxat filtrlari — dashboard bilan bir xil.
Har eksport audit jurnaliga yoziladi.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_
from sqlmodel import Session, select

from ..audit import record
from ..auth import client_ip, require_content
from ..database import get_session
from ..models import CapturedFile, Detection, Event
from .. import exporting, reports
from .dashboard import _period, _with_period

router = APIRouter(prefix="/api/v1", tags=["reports"], dependencies=[Depends(require_content)])

_FMT = {"csv", "xlsx", "pdf"}
_LIST_CAP = 50000   # eksportда bitta ro'yxatdan eng ko'pi (xotira himoyasi)


@router.get("/reports")
def report_kinds():
    """Mavjud hisobot turlari (UI tablari)."""
    return [{"kind": k, "title": reports.TITLES[k]} for k in reports.KINDS]


@router.get("/reports/{kind}")
def get_report(kind: str, frm: str | None = Query(None, alias="from"), to: str | None = None,
               employee_id: int | None = None, session: Session = Depends(get_session)):
    if kind not in reports.KINDS:
        raise HTTPException(status_code=404, detail="Noma'lum hisobot turi")
    s, e = _period(frm, to)
    return reports.build(session, kind, s, e, employee_id)


@router.get("/reports/{kind}/export")
def export_report(kind: str, request: Request, format: str = "xlsx",
                  frm: str | None = Query(None, alias="from"), to: str | None = None,
                  employee_id: int | None = None,
                  ctx: dict = Depends(require_content), session: Session = Depends(get_session)):
    if kind not in reports.KINDS:
        raise HTTPException(status_code=404, detail="Noma'lum hisobot turi")
    fmt = (format or "xlsx").lower()
    if fmt not in _FMT:
        raise HTTPException(status_code=400, detail="Format: csv, xlsx yoki pdf")
    s, e = _period(frm, to)
    report = reports.build(session, kind, s, e, employee_id)
    record(session, ctx.get("u"), "report_export", f"{kind}.{fmt}", ip=client_ip(request))
    session.commit()
    return exporting.render(report, fmt, f"hisobot-{kind}")


# ---------- Ro'yxatlarni eksport (events / detections / files) ----------

def _event_conds(severity, severities, type, types, channel, app, agent_id, employee_id, q, frm, to):
    conds = []
    if severity:
        conds.append(Event.severity == severity)
    if severities:
        conds.append(Event.severity.in_([x.strip() for x in severities.split(",") if x.strip()]))
    if type:
        conds.append(Event.type == type)
    if types:
        w = [x.strip() for x in types.split(",") if x.strip()]
        if w:
            conds.append(Event.type.in_(w))
    if channel:
        conds.append(Event.channel == channel)
    if app:
        conds.append(Event.app == app)
    if agent_id:
        conds.append(Event.agent_id == agent_id)
    if employee_id:
        conds.append(Event.employee_id == employee_id)
    if q:
        like = f"%{q}%"
        conds.append(or_(Event.text.ilike(like), Event.title.ilike(like), Event.app.ilike(like)))
    return _with_period(conds, Event.occurred_at, frm, to)


@router.get("/export/{dataset}")
def export_list(dataset: str, request: Request, format: str = "xlsx",
                severity: str | None = None, severities: str | None = None,
                type: str | None = None, types: str | None = None, channel: str | None = None,
                app: str | None = None, source: str | None = None, kind: str | None = None,
                agent_id: int | None = None, employee_id: int | None = None, q: str | None = None,
                frm: str | None = Query(None, alias="from"), to: str | None = None,
                ctx: dict = Depends(require_content), session: Session = Depends(get_session)):
    """Joriy ro'yxatni (filtrlar bilan) fayl qilib yuklab olish."""
    fmt = (format or "xlsx").lower()
    if fmt not in _FMT:
        raise HTTPException(status_code=400, detail="Format: csv, xlsx yoki pdf")
    if dataset not in ("events", "detections", "files"):
        raise HTTPException(status_code=404, detail="Noma'lum ro'yxat")

    if dataset == "events":
        conds = _event_conds(severity, severities, type, types, channel, app, agent_id, employee_id, q, frm, to)
        rows = session.exec(select(Event).where(*conds).order_by(Event.occurred_at.desc()).limit(_LIST_CAP)).all()
    elif dataset == "detections":
        conds = []
        if agent_id:
            conds.append(Detection.agent_id == agent_id)
        if employee_id:
            conds.append(Detection.employee_id == employee_id)
        if kind:
            conds.append(Detection.kinds.ilike(f"%{kind}%"))
        if source:
            conds.append(Detection.source == source)
        conds = _with_period(conds, Detection.occurred_at, frm, to)
        rows = session.exec(select(Detection).where(*conds).order_by(Detection.occurred_at.desc()).limit(_LIST_CAP)).all()
    else:  # files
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
        conds = _with_period(conds, CapturedFile.occurred_at, frm, to)
        rows = session.exec(select(CapturedFile).where(*conds).order_by(CapturedFile.occurred_at.desc()).limit(_LIST_CAP)).all()

    report = reports.list_report(session, dataset, rows)
    record(session, ctx.get("u"), "list_export", f"{dataset}.{fmt} ({len(rows)})", ip=client_ip(request))
    session.commit()
    return exporting.render(report, fmt, dataset)
