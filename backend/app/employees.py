"""Xodim <-> qurilma: yozuv kelgan paytdagi xodimni aniqlash (ingest'da muhrlanadi).

Qoidalar (vaqt `at` bo'yicha amaldagi biriktirishlar):
  1) qurilma + aynan shu Windows akkaunti uchun biriktirish -> o'sha xodim;
  2) qurilma uchun umumiy (os_user=None) biriktirish -> o'sha xodim;
  3) hech biri yo'q -> YANGI xodim avtomatik yaratiladi (auto=True) va shu qurilma+akkauntga
     biriktiriladi. Admin panelda nomini tuzatadi yoki mavjud xodimga qo'shadi.
Shunday qilib kompyuterga yangi Windows akkaunti bilan kirgan odam avtomatik alohida xodim bo'ladi,
admin "o'tkazish" qilsa — faqat shu paytdan keyingi yozuvlar yangi xodimga tushadi.
"""
from datetime import datetime, timezone

from sqlmodel import Session, select

from .models import Agent, Assignment, Employee, utcnow


def norm_user(os_user: str | None) -> str | None:
    u = (os_user or "").strip().lower()
    return u[:128] or None


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def active_assignments(session: Session, agent_id: int, at: datetime | None = None,
                       rows: list[Assignment] | None = None) -> list[Assignment]:
    at = _aware(at or utcnow())
    if rows is None:
        rows = session.exec(select(Assignment).where(Assignment.agent_id == agent_id)).all()
    return [a for a in rows if _aware(a.valid_from) <= at and (a.valid_to is None or _aware(a.valid_to) > at)]


class Resolver:
    """Bitta so'rov ichida (paket) biriktirishlarni bir marta o'qib, har yozuv uchun xodimni aniqlaydi."""

    def __init__(self, session: Session, agent: Agent):
        self.session, self.agent = session, agent
        self.rows = session.exec(select(Assignment).where(Assignment.agent_id == agent.id)).all()

    def __call__(self, os_user: str | None, at: datetime | None = None) -> int | None:
        eid = resolve_employee(self.session, self.agent, os_user, at, rows=self.rows)
        if eid is not None and not any(r.employee_id == eid for r in self.rows):
            self.rows = self.session.exec(select(Assignment).where(Assignment.agent_id == self.agent.id)).all()
        return eid


def resolve_employee(session: Session, agent: Agent, os_user: str | None, at: datetime | None = None,
                     create: bool = True, rows: list[Assignment] | None = None) -> int | None:
    user = norm_user(os_user)
    at = _aware(at or utcnow())
    acts = active_assignments(session, agent.id, at, rows)
    if user:
        specific = [a for a in acts if a.os_user == user]
        if specific:
            return specific[0].employee_id
    generic = [a for a in acts if a.os_user is None]
    if generic:
        return generic[0].employee_id
    # Yozuv qurilmaning BIRINCHI biriktirilishidan oldingi sanada (oflayn navbatdan kech kelgan) —
    # u birinchi egaga tegishli (yangi xodim yaratilmaydi)
    rows_all = rows if rows is not None else session.exec(select(Assignment).where(Assignment.agent_id == agent.id)).all()
    earlier = sorted((a for a in rows_all if _aware(a.valid_from) > at and (a.os_user in (None, user))),
                     key=lambda a: _aware(a.valid_from))
    if earlier and not any(_aware(a.valid_from) <= at for a in rows_all):
        return earlier[0].employee_id
    if not create:
        return None
    # Hech kimga biriktirilmagan: shu paytdan boshlab yangi xodim (o'tmishdagi yozuvlarga tegilmaydi)
    name = (os_user or "").split("\\")[-1] or agent.full_name or agent.hostname
    emp = Employee(full_name=name, auto=True,
                   note=f"Avtomatik: {agent.hostname} da {os_user or 'nomaʼlum akkaunt'} birinchi marta ko'rindi")
    session.add(emp)
    session.flush()
    # Agent birinchi marta ko'rinishi bo'lsa — butun o'tmishni qamrab olish uchun qurilma yaratilgan vaqtdan
    has_any = session.exec(select(Assignment).where(Assignment.agent_id == agent.id)).first()
    # yangi qurilma: butun o'tmishni qamraydi (navbatdagi eski yozuvlar ham shu xodimga)
    start = datetime(2000, 1, 1, tzinfo=timezone.utc) if not has_any else at
    session.add(Assignment(employee_id=emp.id, agent_id=agent.id, os_user=user, valid_from=start,
                           created_by="system", reason="yangi Windows akkaunti" if has_any else "yangi qurilma"))
    session.flush()
    return emp.id


def transfer(session: Session, agent_id: int, employee_id: int, os_user: str | None, at: datetime,
             actor: str, reason: str | None) -> Assignment:
    """Qurilmani (yoki undagi bitta Windows akkauntini) boshqa xodimga o'tkazish: amaldagi biriktirish(lar)
    `at` paytida yopiladi, yangisi ochiladi. O'tmishdagi yozuvlar o'zgarmaydi."""
    user = norm_user(os_user)
    at = _aware(at)
    for a in active_assignments(session, agent_id, at):
        if user is None or a.os_user in (user, None):
            # umumiy o'tkazish hamma biriktirishni yopadi; akkaunt bo'yicha — faqat shu akkaunt/umumiyni
            if user is not None and a.os_user is None:
                continue  # umumiy biriktirish qoladi (boshqa akkauntlar uchun)
            a.valid_to = at
            session.add(a)
    new = Assignment(employee_id=employee_id, agent_id=agent_id, os_user=user, valid_from=at,
                     created_by=actor, reason=reason)
    session.add(new)
    session.flush()
    return new


def employee_names(session: Session) -> dict[int, str]:
    return {e.id: e.full_name for e in session.exec(select(Employee)).all()}
