"""Hisobotlar — ma'lumotni yagona ("report") strukturaga yig'adi.

Turlari:
  express       — Ekspress xulosa (umumiy raqamlar + taqsimotlar)
  risk          — Xavf bo'yicha (xodimlar xavf reytingi)
  productivity  — Samaradorlik (faol vaqt, hodisalar)
  employee      — Xodimlar kesimi (yoki bitta xodim bo'yicha batafsil)
  top           — TOP reytinglar (xodim/sayt/dastur/tur)

Natija exporting.py bilan CSV/XLSX/PDF ga aylantiriladi va panelда jadval/KPI bo'lib chiqadi.
Barcha sanalar davr (s, e) bilan cheklanadi (s/e — UTC datetime yoki None).
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta

from sqlmodel import Session, func, select

from .models import Agent, CapturedFile, Detection, Employee, Event

KINDS = ("express", "risk", "productivity", "employee", "top")
TITLES = {
    "express": "Ekspress hisobot",
    "risk": "Xavf bo'yicha hisobot",
    "productivity": "Samaradorlik hisoboti",
    "employee": "Xodimlar hisoboti",
    "top": "TOP hisobotlar",
}

_TYPE_UZ = {
    "active_window": "Faol oyna", "keyboard": "Klaviatura", "usb": "USB", "print": "Printer",
    "printer": "Printer", "software": "Dastur", "process": "Dastur ishga tushirish",
    "session": "Seans", "clipboard": "Bufer", "file_monitor": "Fayl harakati", "web": "Veb-sayt",
    "telegram": "Telegram", "telegram_out": "Telegram (yuborilgan)", "email": "E-mail",
    "agent": "Agent holati",
}
_SEV_UZ = {"info": "Past", "warn": "O'rta", "crit": "Yuqori"}
_KIND_UZ = {"card": "Karta", "passport": "Pasport", "keyword": "Kalit so'z"}
_UNASSIGNED = "— (biriktirilmagan)"


# ---------- Yordamchilar ----------

def _rng(col, s, e) -> list:
    c = []
    if s:
        c.append(col >= s)
    if e:
        c.append(col < e)
    return c


def _count(session: Session, model, *conds) -> int:
    q = select(func.count()).select_from(model)
    for c in conds:
        q = q.where(c)
    return session.exec(q).one()


def _emp_names(session: Session) -> dict:
    return {e.id: e.full_name for e in session.exec(select(Employee)).all()}


def _agent_names(session: Session) -> dict:
    return {a.id: (a.display_name or a.full_name or a.hostname)
            for a in session.exec(select(Agent)).all()}


def _emp_label(emp_names: dict, eid) -> str:
    if eid is None:
        return _UNASSIGNED
    return emp_names.get(eid, f"#{eid}")


def _by_emp(session: Session, model, s, e, severities=None, typ=None) -> dict:
    """employee_id -> son (davr + ixtiyoriy daraja/tur filtri bilan)."""
    q = select(model.employee_id, func.count())
    for c in _rng(model.occurred_at, s, e):
        q = q.where(c)
    if severities:
        q = q.where(model.severity.in_(severities))
    if typ is not None:
        q = q.where(model.type == typ)
    return dict(session.exec(q.group_by(model.employee_id)).all())


def _active_seconds_by_emp(session: Session, s, e) -> dict:
    """employee_id -> faol oynada o'tkazilgan soniya (active_window.duration_sec yig'indisi)."""
    q = select(Event.employee_id, Event.details).where(Event.type == "active_window")
    for c in _rng(Event.occurred_at, s, e):
        q = q.where(c)
    out: dict = {}
    for eid, det in session.exec(q).all():
        sec = (det.get("duration_sec", 0) or 0) if isinstance(det, dict) else 0
        out[eid] = out.get(eid, 0) + sec
    return out


def _fmt_dur(sec) -> str:
    sec = int(sec or 0)
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m"
    return f"{sec // 3600}h {(sec % 3600) // 60}m"


def _period_dict(s, e) -> dict:
    return {"from": s.strftime("%Y-%m-%d") if s else "", "to": (e - timedelta(seconds=1)).strftime("%Y-%m-%d") if e else ""}


# ---------- Hisobot turlari ----------

def _express(session: Session, s, e) -> dict:
    ev_total = _count(session, Event, *_rng(Event.occurred_at, s, e))
    alerts = _count(session, Event, *_rng(Event.occurred_at, s, e), Event.severity.in_(["warn", "crit"]))
    det_total = _count(session, Detection, *_rng(Detection.occurred_at, s, e))
    files_total = _count(session, CapturedFile, *_rng(CapturedFile.occurred_at, s, e))
    # faol xodimlar (davr ichida hodisasi bo'lganlar)
    active_emps = session.exec(
        select(func.count(func.distinct(Event.employee_id))).where(*_rng(Event.occurred_at, s, e))
    ).one()

    kpis = [
        {"label": "Jami hodisalar", "value": ev_total},
        {"label": "Ogohlantirishlar (O'rta+Yuqori)", "value": alerts},
        {"label": "Maxfiy ma'lumot aniqlashlari", "value": det_total},
        {"label": "Ushlangan fayllar", "value": files_total},
        {"label": "Faol xodimlar", "value": active_emps},
    ]

    # turi bo'yicha
    tq = select(Event.type, func.count())
    for c in _rng(Event.occurred_at, s, e):
        tq = tq.where(c)
    by_type = sorted(session.exec(tq.group_by(Event.type)).all(), key=lambda x: -x[1])
    t_table = {"title": "Hodisa turlari bo'yicha", "columns": ["Tur", "Soni"],
               "rows": [[_TYPE_UZ.get(ty, ty), n] for ty, n in by_type]}

    # daraja bo'yicha
    sq = select(Event.severity, func.count())
    for c in _rng(Event.occurred_at, s, e):
        sq = sq.where(c)
    by_sev = dict(session.exec(sq.group_by(Event.severity)).all())
    s_table = {"title": "Daraja bo'yicha", "columns": ["Daraja", "Soni"],
               "rows": [[_SEV_UZ.get(k, k), by_sev.get(k, 0)] for k in ("crit", "warn", "info")]}

    # kanal bo'yicha (hodisa channel + fayl channel)
    cq = select(Event.channel, func.count()).where(Event.channel.is_not(None))
    for c in _rng(Event.occurred_at, s, e):
        cq = cq.where(c)
    chan = dict(session.exec(cq.group_by(Event.channel)).all())
    fq = select(CapturedFile.channel, func.count()).where(CapturedFile.channel.is_not(None))
    for c in _rng(CapturedFile.occurred_at, s, e):
        fq = fq.where(c)
    for k, n in session.exec(fq.group_by(CapturedFile.channel)).all():
        chan[k] = chan.get(k, 0) + n
    c_table = {"title": "Kanal bo'yicha", "columns": ["Kanal", "Soni"],
               "rows": [[k, v] for k, v in sorted(chan.items(), key=lambda x: -x[1])]}

    return {"kind": "express", "title": TITLES["express"], "period": _period_dict(s, e),
            "kpis": kpis, "tables": [t_table, s_table, c_table]}


def _risk(session: Session, s, e) -> dict:
    emp_names = _emp_names(session)
    det = _by_emp(session, Detection, s, e)
    crit = _by_emp(session, Event, s, e, severities=["crit"])
    warn = _by_emp(session, Event, s, e, severities=["warn"])
    usb = _by_emp(session, Event, s, e, typ="usb")
    files = _by_emp(session, CapturedFile, s, e)

    ids = set(det) | set(crit) | set(warn) | set(usb) | set(files)
    rows = []
    for eid in ids:
        d, cr, wr, u, fl = det.get(eid, 0), crit.get(eid, 0), warn.get(eid, 0), usb.get(eid, 0), files.get(eid, 0)
        score = d * 5 + cr * 3 + wr * 1 + u * 2 + fl * 1
        if score == 0:
            continue
        rows.append((score, _emp_label(emp_names, eid), d, cr, wr, u, fl))
    rows.sort(key=lambda r: -r[0])

    table = {"title": "Xodimlar xavf reytingi", "columns": [
        "Xodim", "Xavf bali", "Maxfiy ma'lumot", "Yuqori hodisa", "O'rta hodisa", "USB", "Fayl"],
        "rows": [[name, score, d, cr, wr, u, fl] for score, name, d, cr, wr, u, fl in rows]}
    kpis = [
        {"label": "Xavfli xodimlar", "value": len(rows)},
        {"label": "Eng yuqori xavf", "value": f"{rows[0][1]} ({rows[0][0]})" if rows else "—"},
        {"label": "Jami maxfiy aniqlash", "value": sum(det.values())},
    ]
    return {"kind": "risk", "title": TITLES["risk"], "period": _period_dict(s, e),
            "subtitle": "Xavf bali = maxfiy×5 + yuqori×3 + o'rta×1 + USB×2 + fayl×1",
            "kpis": kpis, "tables": [table]}


def _productivity(session: Session, s, e) -> dict:
    emp_names = _emp_names(session)
    secs = _active_seconds_by_emp(session, s, e)
    events = _by_emp(session, Event, s, e)
    ids = set(secs) | set(events)
    rows = []
    for eid in ids:
        rows.append((secs.get(eid, 0), _emp_label(emp_names, eid), events.get(eid, 0)))
    rows.sort(key=lambda r: -r[0])

    table = {"title": "Xodimlar faolligi", "columns": ["Xodim", "Faol vaqt", "Faol vaqt (soniya)", "Hodisalar"],
             "rows": [[name, _fmt_dur(sec), int(sec), ev] for sec, name, ev in rows]}
    total_sec = sum(secs.values())
    kpis = [
        {"label": "Xodimlar", "value": len(rows)},
        {"label": "Jami faol vaqt", "value": _fmt_dur(total_sec)},
        {"label": "O'rtacha (xodimga)", "value": _fmt_dur(total_sec / len(rows)) if rows else "—"},
    ]
    return {"kind": "productivity", "title": TITLES["productivity"], "period": _period_dict(s, e),
            "kpis": kpis, "tables": [table]}


def _employee(session: Session, s, e, employee_id=None) -> dict:
    emp_names = _emp_names(session)
    if employee_id:
        name = emp_names.get(employee_id, f"#{employee_id}")
        secs = _active_seconds_by_emp(session, s, e).get(employee_id, 0)
        ev = _count(session, Event, Event.employee_id == employee_id, *_rng(Event.occurred_at, s, e))
        det = _count(session, Detection, Detection.employee_id == employee_id, *_rng(Detection.occurred_at, s, e))
        fl = _count(session, CapturedFile, CapturedFile.employee_id == employee_id, *_rng(CapturedFile.occurred_at, s, e))
        # turi bo'yicha
        tq = select(Event.type, func.count()).where(Event.employee_id == employee_id)
        for c in _rng(Event.occurred_at, s, e):
            tq = tq.where(c)
        by_type = sorted(session.exec(tq.group_by(Event.type)).all(), key=lambda x: -x[1])
        kpis = [
            {"label": "Faol vaqt", "value": _fmt_dur(secs)},
            {"label": "Hodisalar", "value": ev},
            {"label": "Maxfiy ma'lumot", "value": det},
            {"label": "Fayllar", "value": fl},
        ]
        t_table = {"title": "Hodisa turlari bo'yicha", "columns": ["Tur", "Soni"],
                   "rows": [[_TYPE_UZ.get(ty, ty), n] for ty, n in by_type]}
        return {"kind": "employee", "title": f"{TITLES['employee']}: {name}", "period": _period_dict(s, e),
                "kpis": kpis, "tables": [t_table]}

    # Barcha xodimlar kesimi (roster)
    secs = _active_seconds_by_emp(session, s, e)
    events = _by_emp(session, Event, s, e)
    det = _by_emp(session, Detection, s, e)
    files = _by_emp(session, CapturedFile, s, e)
    ids = set(secs) | set(events) | set(det) | set(files)
    rows = []
    for eid in ids:
        rows.append((events.get(eid, 0), _emp_label(emp_names, eid), secs.get(eid, 0),
                     det.get(eid, 0), files.get(eid, 0)))
    rows.sort(key=lambda r: -r[0])
    table = {"title": "Xodimlar kesimi", "columns": ["Xodim", "Faol vaqt", "Hodisalar", "Maxfiy ma'lumot", "Fayllar"],
             "rows": [[name, _fmt_dur(sec), ev, d, fl] for ev, name, sec, d, fl in rows]}
    kpis = [
        {"label": "Xodimlar", "value": len(rows)},
        {"label": "Jami hodisalar", "value": sum(events.values())},
        {"label": "Jami maxfiy aniqlash", "value": sum(det.values())},
    ]
    return {"kind": "employee", "title": TITLES["employee"], "period": _period_dict(s, e),
            "kpis": kpis, "tables": [table]}


def _top(session: Session, s, e, n: int = 15) -> dict:
    emp_names = _emp_names(session)
    tables = []

    # Top xodimlar (hodisalar)
    ev = sorted(_by_emp(session, Event, s, e).items(), key=lambda x: -x[1])[:n]
    tables.append({"title": "TOP xodimlar — hodisalar", "columns": ["Xodim", "Hodisalar"],
                   "rows": [[_emp_label(emp_names, eid), c] for eid, c in ev]})

    # Top xodimlar (maxfiy ma'lumot)
    dt = sorted(_by_emp(session, Detection, s, e).items(), key=lambda x: -x[1])[:n]
    tables.append({"title": "TOP xodimlar — maxfiy ma'lumot", "columns": ["Xodim", "Aniqlashlar"],
                   "rows": [[_emp_label(emp_names, eid), c] for eid, c in dt]})

    # Top saytlar (vaqt)
    wq = select(Event.title, Event.details).where(Event.type == "web")
    for c in _rng(Event.occurred_at, s, e):
        wq = wq.where(c)
    site_sec: dict = {}
    for title, det in session.exec(wq).all():
        key = title or "—"
        sec = (det.get("duration_sec", 0) or 0) if isinstance(det, dict) else 0
        site_sec[key] = site_sec.get(key, 0) + sec
    top_sites = sorted(site_sec.items(), key=lambda x: -x[1])[:n]
    tables.append({"title": "TOP saytlar — vaqt", "columns": ["Sayt", "Vaqt", "Soniya"],
                   "rows": [[k, _fmt_dur(v), int(v)] for k, v in top_sites]})

    # Top dasturlar (vaqt)
    aq = select(Event.app, Event.details).where(Event.type == "active_window")
    for c in _rng(Event.occurred_at, s, e):
        aq = aq.where(c)
    app_sec: dict = {}
    for app, det in session.exec(aq).all():
        key = app or "—"
        sec = (det.get("duration_sec", 0) or 0) if isinstance(det, dict) else 0
        app_sec[key] = app_sec.get(key, 0) + sec
    top_apps = sorted(app_sec.items(), key=lambda x: -x[1])[:n]
    tables.append({"title": "TOP dasturlar — vaqt", "columns": ["Dastur", "Vaqt", "Soniya"],
                   "rows": [[k, _fmt_dur(v), int(v)] for k, v in top_apps]})

    # Top aniqlash turlari (kalit so'z/karta/pasport)
    kq = select(Detection.kinds)
    for c in _rng(Detection.occurred_at, s, e):
        kq = kq.where(c)
    kind_cnt: dict = {}
    for kinds in session.exec(kq).all():
        for k in (kinds or "").split(","):
            k = k.strip()
            if k:
                kind_cnt[k] = kind_cnt.get(k, 0) + 1
    tables.append({"title": "TOP aniqlash turlari", "columns": ["Tur", "Soni"],
                   "rows": [[_KIND_UZ.get(k, k), c] for k, c in sorted(kind_cnt.items(), key=lambda x: -x[1])]})

    return {"kind": "top", "title": TITLES["top"], "period": _period_dict(s, e), "kpis": [], "tables": tables}


def build(session: Session, kind: str, s, e, employee_id=None) -> dict:
    if kind == "express":
        return _express(session, s, e)
    if kind == "risk":
        return _risk(session, s, e)
    if kind == "productivity":
        return _productivity(session, s, e)
    if kind == "employee":
        return _employee(session, s, e, employee_id)
    if kind == "top":
        return _top(session, s, e)
    raise ValueError(f"noma'lum hisobot turi: {kind}")


# ---------- Ro'yxatlarni eksport uchun jadvalga aylantirish ----------

def _dt(v) -> str:
    return v.strftime("%Y-%m-%d %H:%M") if isinstance(v, datetime) else (v or "")


def list_report(session: Session, dataset: str, rows: list) -> dict:
    """events/detections/files ro'yxatini (allaqachon filtrlangan) eksport jadvaliga aylantiradi."""
    emp_names = _emp_names(session)
    agent_names = _agent_names(session)

    def emp(eid, aid):
        if eid is not None:
            return emp_names.get(eid, f"#{eid}")
        return agent_names.get(aid, f"#{aid}")

    if dataset == "events":
        cols = ["Vaqt", "Xodim", "Tur", "Daraja", "Dastur", "Sarlavha", "Matn"]
        data = [[_dt(r.occurred_at), emp(r.employee_id, r.agent_id), _TYPE_UZ.get(r.type, r.type),
                 _SEV_UZ.get(r.severity, r.severity), r.app or "", r.title or "", (r.text or "")[:500]] for r in rows]
        title = "Hodisalar"
    elif dataset == "detections":
        cols = ["Vaqt", "Xodim", "Turlari", "Manba", "Namuna"]
        data = [[_dt(r.occurred_at), emp(r.employee_id, r.agent_id),
                 ", ".join(_KIND_UZ.get(k, k) for k in (r.kinds or "").split(",") if k),
                 ("Fayl" if r.source == "file" else "Yozishma"), r.snippet or ""] for r in rows]
        title = "Maxfiy ma'lumot aniqlashlari"
    elif dataset == "files":
        cols = ["Vaqt", "Xodim", "Fayl", "Kanal", "Daraja", "Hajm (bayt)", "Manba", "Kontekst"]
        data = [[_dt(r.occurred_at), emp(r.employee_id, r.agent_id), r.filename, r.channel or "",
                 _SEV_UZ.get(r.severity, r.severity), r.size or 0, r.source_path or r.source_url or "",
                 r.context_title or r.context_app or ""] for r in rows]
        title = "Ushlangan fayllar"
    else:
        raise ValueError(f"noma'lum ro'yxat: {dataset}")

    return {"kind": f"list:{dataset}", "title": title, "kpis": [{"label": "Jami", "value": len(data)}],
            "tables": [{"title": title, "columns": cols, "rows": data}]}
