"""Xodimlar va qurilma biriktirish (o'tkazish) — panel API.

Xodim ishdan ketsa / kompyuter boshqa xodimga o'tsa: POST /agents/{id}/transfer.
Biriktirish o'zgarishi faqat YANGI yozuvlarga ta'sir qiladi — eski yozuvlar o'z xodimida muhrlangan.
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, func, select

from ..audit import record
from ..auth import client_ip, require_dashboard, require_role
from ..database import get_session
from ..employees import active_assignments, transfer
from ..models import Agent, Assignment, CapturedFile, Detection, Employee, Event, utcnow

router = APIRouter(prefix="/api/v1", tags=["employees"])


class EmployeeIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    position: Optional[str] = Field(default=None, max_length=200)
    department: Optional[str] = Field(default=None, max_length=200)
    note: Optional[str] = Field(default=None, max_length=1000)


class EmployeePatch(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    position: Optional[str] = Field(default=None, max_length=200)
    department: Optional[str] = Field(default=None, max_length=200)
    note: Optional[str] = Field(default=None, max_length=1000)
    active: Optional[bool] = None


class TransferIn(BaseModel):
    employee_id: Optional[int] = None              # mavjud xodimga
    new_employee: Optional[EmployeeIn] = None      # yoki yangi xodim yaratib
    os_user: Optional[str] = Field(default=None, max_length=128)   # faqat shu Windows akkaunti (bo'sh = butun qurilma)
    at: Optional[datetime] = None                  # qachondan (bo'sh = hozir)
    reason: Optional[str] = Field(default=None, max_length=300)
    deactivate_previous: bool = False              # oldingi xodimni "ishdan ketgan" deb belgilash


def _emp_out(session: Session, e: Employee, devices: list[dict], last_seen=None) -> dict:
    return {"id": e.id, "full_name": e.full_name, "position": e.position, "department": e.department,
            "note": e.note, "active": e.active, "auto": e.auto, "created_at": e.created_at,
            "devices": devices, "last_seen": last_seen}


@router.get("/employees", dependencies=[Depends(require_dashboard)])
def list_employees(session: Session = Depends(get_session)):
    """Xodimlar + hozir biriktirilgan qurilmalari."""
    agents = {a.id: a for a in session.exec(select(Agent)).all()}
    now = utcnow()
    cur: dict[int, list[dict]] = {}
    for a_id in agents:
        for asg in active_assignments(session, a_id, now):
            ag = agents[a_id]
            cur.setdefault(asg.employee_id, []).append({
                "agent_id": a_id, "hostname": ag.hostname, "os_user": asg.os_user,
                "since": asg.valid_from, "last_seen": ag.last_seen, "active": ag.active})
    last = dict(session.exec(select(Event.employee_id, func.max(Event.occurred_at)).group_by(Event.employee_id)).all())
    out = []
    for e in session.exec(select(Employee).order_by(Employee.full_name)).all():
        out.append(_emp_out(session, e, cur.get(e.id, []), last.get(e.id)))
    return out


@router.post("/employees")
def create_employee(payload: EmployeeIn, request: Request, ctx: dict = Depends(require_role("admin")),
                    session: Session = Depends(get_session)):
    e = Employee(**payload.model_dump())
    session.add(e)
    session.flush()
    record(session, ctx["u"], "employee_create", f"#{e.id} {e.full_name}", ip=client_ip(request))
    session.commit()
    return _emp_out(session, e, [])


@router.patch("/employees/{employee_id}")
def update_employee(employee_id: int, payload: EmployeePatch, request: Request,
                    ctx: dict = Depends(require_role("admin")), session: Session = Depends(get_session)):
    e = session.get(Employee, employee_id)
    if e is None:
        raise HTTPException(status_code=404, detail="Xodim topilmadi")
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(e, k, v)
    if "full_name" in data:
        e.auto = False      # admin tasdiqladi
    session.add(e)
    record(session, ctx["u"], "employee_update", f"#{e.id} {e.full_name}: {', '.join(data)}", ip=client_ip(request))
    session.commit()
    return _emp_out(session, e, [])


@router.get("/employees/{employee_id}/history", dependencies=[Depends(require_dashboard)])
def employee_history(employee_id: int, session: Session = Depends(get_session)):
    """Xodimning qurilmalar tarixi (qaysi kompyuterda qachondan qachongacha)."""
    if session.get(Employee, employee_id) is None:
        raise HTTPException(status_code=404, detail="Xodim topilmadi")
    agents = {a.id: a for a in session.exec(select(Agent)).all()}
    rows = session.exec(select(Assignment).where(Assignment.employee_id == employee_id)
                        .order_by(Assignment.valid_from.desc())).all()
    return [{"agent_id": r.agent_id, "hostname": agents[r.agent_id].hostname if r.agent_id in agents else None,
             "os_user": r.os_user, "from": r.valid_from, "to": r.valid_to, "by": r.created_by, "reason": r.reason}
            for r in rows]


@router.get("/agents/{agent_id}/assignments", dependencies=[Depends(require_dashboard)])
def agent_assignments(agent_id: int, session: Session = Depends(get_session)):
    """Qurilma kimlarga biriktirilgan bo'lgan (tarix)."""
    emps = {e.id: e.full_name for e in session.exec(select(Employee)).all()}
    rows = session.exec(select(Assignment).where(Assignment.agent_id == agent_id)
                        .order_by(Assignment.valid_from.desc())).all()
    return [{"employee_id": r.employee_id, "employee": emps.get(r.employee_id), "os_user": r.os_user,
             "from": r.valid_from, "to": r.valid_to, "by": r.created_by, "reason": r.reason} for r in rows]


@router.post("/agents/{agent_id}/transfer")
def transfer_agent(agent_id: int, payload: TransferIn, request: Request,
                   ctx: dict = Depends(require_role("admin")), session: Session = Depends(get_session)):
    """Qurilmani boshqa xodimga o'tkazish. Shu paytdan OLDINGI yozuvlar eski xodimda qoladi."""
    agent = session.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Qurilma topilmadi")
    if bool(payload.employee_id) == bool(payload.new_employee):
        raise HTTPException(status_code=400, detail="employee_id yoki new_employee — bittasini bering")
    at = payload.at or utcnow()
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    if at > utcnow():
        raise HTTPException(status_code=400, detail="O'tkazish vaqti kelajakda bo'lishi mumkin emas")
    # Yozuvlar muhrlangan — o'tmishga o'tkazish faqat shu paytdan keyin kelgan yozuvlarga ta'sir qiladi.
    if payload.new_employee:
        emp = Employee(**payload.new_employee.model_dump())
        session.add(emp)
        session.flush()
    else:
        emp = session.get(Employee, payload.employee_id)
        if emp is None:
            raise HTTPException(status_code=404, detail="Xodim topilmadi")
    previous = {a.employee_id for a in active_assignments(session, agent_id, at)
                if payload.os_user is None or (a.os_user or "") == (payload.os_user or "").strip().lower()}
    transfer(session, agent_id, emp.id, payload.os_user, at, ctx["u"], payload.reason)
    if payload.deactivate_previous:
        for pid in previous - {emp.id}:
            pe = session.get(Employee, pid)
            if pe:
                pe.active = False
                session.add(pe)
    record(session, ctx["u"], "agent_transfer",
           f"{agent.hostname} -> #{emp.id} {emp.full_name}" + (f" ({payload.os_user})" if payload.os_user else "")
           + (f"; oldingi: {sorted(previous)}" if previous else ""), ip=client_ip(request))
    session.commit()
    return {"ok": True, "employee_id": emp.id, "previous": sorted(previous), "at": at}


@router.get("/employees/{employee_id}/stats", dependencies=[Depends(require_dashboard)])
def employee_stats(employee_id: int, session: Session = Depends(get_session)):
    ev = session.exec(select(func.count()).select_from(Event).where(Event.employee_id == employee_id)).one()
    fl = session.exec(select(func.count()).select_from(CapturedFile).where(CapturedFile.employee_id == employee_id)).one()
    dt = session.exec(select(func.count()).select_from(Detection).where(Detection.employee_id == employee_id)).one()
    return {"events": ev, "files": fl, "detections": dt}
