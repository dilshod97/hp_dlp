"""Agent → server yo'nalishi. Agent kaliti bilan himoyalangan."""
import hashlib
import os
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException
from sqlmodel import Session, select, func
from starlette.concurrency import run_in_threadpool

from ..auth import require_agent_key
from ..config import settings
from ..database import get_session
from ..models import Agent, Event, Screenshot, CapturedFile, Policy, Detection, utcnow
from ..schemas import HelloIn, HelloOut, EventsBatchIn
from ..detection import scan_text
from ..extract import extract_document
from .. import licensing
from ..employees import Resolver, norm_user


async def _read_limited(upload: UploadFile, max_mb: int) -> bytes:
    """Faylni chegaragacha o'qiydi; katta bo'lsa — 413 (xotirani to'ldirishga qarshi)."""
    limit = max_mb * 1024 * 1024
    chunks, size = [], 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise HTTPException(status_code=413, detail=f"Fayl juda katta (> {max_mb} MB)")
        chunks.append(chunk)
    return b"".join(chunks)


def seats_used(session: Session) -> int:
    """Litsenziya 'band' qilgan qurilmalar: faol (ishdan bo'shamagan) agentlar."""
    return session.exec(select(func.count()).select_from(Agent).where(Agent.active == True)).one()  # noqa: E712


def _policy(session: Session) -> Policy:
    p = session.get(Policy, 1)
    if p is None:
        p = Policy(id=1)
        session.add(p)
        session.commit()
        session.refresh(p)
    return p


def _scan(session: Session, text: str) -> list[dict]:
    p = _policy(session)
    keywords = [k for k in p.keywords.split(",") if k.strip()]
    return scan_text(text, keywords, p.detect_cards, p.detect_passport)

router = APIRouter(prefix="/api/v1/ingest", tags=["ingest"], dependencies=[Depends(require_agent_key)])


def _captured_at(value: str | None) -> datetime:
    """Agent bergan olingan vaqt (oflayn navbatda kutgan bo'lsa ham asl vaqt). Kelajak — server vaqti."""
    now = utcnow()
    if not value:
        return now
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return now
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return now if t > now + timedelta(minutes=5) else t


def _aw(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _dedupe_window(session: Session) -> int:
    """Siyosatdagi takrorni saqlamaslik oralig'i (soniya); 0 — vaqt bo'yicha tekshirilmaydi."""
    p = _policy(session)
    return max(0, int(getattr(p, "dedupe_minutes", 5) if p else 5)) * 60


_MERGE_TYPES = ("active_window", "web")   # uzluksiz bir oyna/sahifada o'tkazilgan vaqt — bitta yozuvga qo'shiladi
_MERGE_GAP_SEC = 60


class _Dedupe:
    """Bir xil ma'lumot qayta saqlanmasligi uchun (bitta so'rov ichida keshlanadi)."""

    def __init__(self, session: Session, agent_id: int):
        self.session, self.agent_id = session, agent_id
        self.last: dict[str, Event | None] = {}
        self.window = _dedupe_window(session)

    def prev(self, typ: str) -> Event | None:
        if typ not in self.last:
            self.last[typ] = self.session.exec(
                select(Event).where(Event.agent_id == self.agent_id, Event.type == typ)
                .order_by(Event.occurred_at.desc(), Event.id.desc()).limit(1)).first()
        return self.last[typ]

    def remember(self, row: Event):
        self.last[row.type] = row
        self.session.flush()          # keyingi hodisalar shu so'rov ichidagisini ham ko'rsin (bazadan)

    def check(self, ev, when: datetime, details: dict) -> str | None:
        """'skip' — takror (saqlanmaydi), 'merged' — oldingi yozuvga qo'shildi, None — yangi yozuv."""
        # Telegram xabari o'z ID'si bilan bir marta (agent holati o'chirilsa ham)
        mid = details.get("msg_id")
        if ev.type == "telegram" and mid:
            found = self.session.exec(select(Event.id).where(
                Event.agent_id == self.agent_id, Event.type == "telegram", Event.title == ev.title,
                Event.details["msg_id"].as_string() == str(mid)).limit(1)).first()
            return "skip" if found else None
        def exists(*conds, window: float) -> bool:
            lo, hi = when - timedelta(seconds=window), when + timedelta(seconds=window)
            q = select(Event.id).where(Event.agent_id == self.agent_id, Event.type == ev.type,
                                       Event.occurred_at >= lo, Event.occurred_at <= hi, *conds).limit(1)
            return self.session.exec(q).first() is not None
        txt = Event.text == ev.text if ev.text is not None else Event.text.is_(None)
        # aynan bir xil hodisa ikki marta (bir necha soniya ichida)
        if exists(Event.app == ev.app, Event.title == ev.title, txt, window=3):
            return "skip"
        # bufer: o'sha matn oraliq ichida allaqachon bor (qayta nusxalandi / umumiy bufer qayta sinxronlandi)
        if ev.type == "clipboard" and self.window and exists(txt, window=self.window):
            return "skip"
        p = self.prev(ev.type)
        if p is None:
            return None
        pw = _aw(p.occurred_at)
        # bir oyna/sahifada uzluksiz vaqt — oldingi yozuv davom ettiriladi
        if ev.type in _MERGE_TYPES and (p.app or "") == (ev.app or "") and (p.title or "") == (ev.title or ""):
            pd = p.details if isinstance(p.details, dict) else {}
            dur = int(details.get("duration_sec") or 0)
            start = when - timedelta(seconds=dur)
            if pd.get("url") == details.get("url") and (start - pw).total_seconds() <= _MERGE_GAP_SEC:
                from sqlalchemy.orm.attributes import flag_modified
                nd = dict(pd)
                nd["duration_sec"] = int(pd.get("duration_sec") or 0) + dur
                p.details, p.occurred_at = nd, when
                flag_modified(p, "details")
                self.session.add(p)
                return "merged"
        return None


def seq_gate(session: Session, agent: Agent, epoch: str | None, seq: int | None, emp: int | None) -> bool:
    """Agent navbati raqami: True — yangi yozuv (saqlash), False — takror (allaqachon qabul qilingan).
    Bo'shliq yoki navbat davri almashsa — ogohlantirish hodisasi (yozuvlar yo'qolgan / navbat o'chirilgan)."""
    if not epoch or seq is None:
        return True                                  # eski agent (raqamsiz)
    now = utcnow()
    if agent.q_epoch != epoch:
        if agent.q_epoch:
            session.add(Event(agent_id=agent.id, employee_id=emp, type="agent", severity="warn", app="hp-dlp-agent",
                              title="Agent navbati qayta boshlandi — agent holat papkasi o'chirilgan bo'lishi mumkin",
                              details={"action": "queue_reset", "old_epoch": agent.q_epoch, "old_last": agent.q_last},
                              occurred_at=now))
        agent.q_epoch, agent.q_last = epoch, 0
    if seq <= (agent.q_last or 0):
        return False
    if seq > (agent.q_last or 0) + 1:
        missing = seq - (agent.q_last or 0) - 1
        session.add(Event(agent_id=agent.id, employee_id=emp, type="agent", severity="warn", app="hp-dlp-agent",
                          title=f"Agent navbatidan {missing} ta yozuv yetib kelmadi (o'chirilgan yoki yo'qolgan)",
                          details={"action": "queue_gap", "from": (agent.q_last or 0) + 1, "to": seq - 1},
                          occurred_at=now))
    agent.q_last = seq
    return True


def _get_or_create_agent(session: Session, agent_uid: str, **fields) -> Agent:
    agent = session.exec(select(Agent).where(Agent.agent_uid == agent_uid)).first()
    if agent is None:
        # Seat limiti: yangi qurilma uchun litsenziya chegarasini tekshirish
        lic = licensing.status()
        if seats_used(session) >= lic.max_agents:
            raise HTTPException(
                status_code=403,
                detail=(f"Litsenziya limiti to'ldi ({lic.max_agents}/{lic.max_agents}). "
                        f"Qo'shimcha qurilma uchun litsenziyani kengaytiring."),
            )
        agent = Agent(agent_uid=agent_uid, hostname=fields.get("hostname") or "unknown")
        session.add(agent)
    for key, value in fields.items():
        if value is not None:
            setattr(agent, key, value)
    agent.last_seen = utcnow()
    session.add(agent)
    session.commit()
    session.refresh(agent)
    return agent


@router.post("/hello", response_model=HelloOut)
def hello(payload: HelloIn, session: Session = Depends(get_session)):
    """Agent ishga tushganda va vaqti-vaqti bilan o'zini bildiradi."""
    agent = _get_or_create_agent(
        session, payload.agent_uid,
        hostname=payload.hostname, full_name=payload.full_name,
        ip_address=payload.ip_address, os_name=payload.os_name,
        agent_version=payload.agent_version, last_os_user=norm_user(payload.os_user), sysinfo=payload.sysinfo,
    )
    Resolver(session, agent)(payload.os_user)   # yangi qurilma/akkaunt bo'lsa — xodim darhol paydo bo'ladi
    session.commit()
    from .updates import _latest
    rel = _latest(session)
    pol = _policy(session)
    return HelloOut(agent_id=agent.id, dedupe_sec=_dedupe_window(session) or 300,
                    latest_version=rel.version if rel else None,
                    watermark=bool(pol.watermark), watermark_opacity=int(pol.watermark_opacity or 5),
                    watermark_color=pol.watermark_color or "#9aa0a0")


@router.post("/events")
def ingest_events(payload: EventsBatchIn, session: Session = Depends(get_session)):
    """Agent to'plagan hodisalarni paket (batch) holida yuboradi."""
    agent = session.exec(select(Agent).where(Agent.agent_uid == payload.agent_uid)).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Avval /hello orqali ro'yxatdan o'ting")

    count, alerts = 0, 0
    now = utcnow()
    who = Resolver(session, agent)
    # os_user bermagan manba (SYSTEM guard: chop etish jurnali) — qurilmadagi oxirgi akkaunt
    os_user = norm_user(payload.os_user) or agent.last_os_user
    seqs = payload.q_seqs if payload.q_seqs and len(payload.q_seqs) == len(payload.events) else None
    dup = merged = 0
    dd = _Dedupe(session, agent.id)
    for i, ev in enumerate(payload.events):
        if seqs and not seq_gate(session, agent, payload.q_epoch, seqs[i], who(os_user)):
            dup += 1
            continue
        # Agent soati kelajakni ko'rsatsa — server vaqti (soxta "kelajak" dalilga qarshi)
        when = ev.occurred_at or now
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        if when > now + timedelta(minutes=5):
            when = now
        details = dict(ev.details)
        verdict = dd.check(ev, when, details)
        if verdict == "skip":
            dup += 1
            continue
        if verdict == "merged":
            merged += 1
            continue
        severity = ev.severity
        matches = _scan(session, " ".join(filter(None, [ev.text, ev.title])))
        if matches:
            severity = "crit"
            details["dlp"] = matches
        emp = who(os_user, when)
        row = Event(
            agent_id=agent.id, employee_id=emp, os_user=os_user, type=ev.type, channel=ev.channel,
            severity=severity, app=ev.app, title=ev.title, text=ev.text, details=details,
            occurred_at=when,
        )
        session.add(row)
        dd.remember(row)
        count += 1
        if matches:
            session.flush()  # row.id olish uchun
            session.add(Detection(
                agent_id=agent.id, employee_id=emp, source="event", ref_id=row.id,
                kinds=",".join(sorted({m["kind"] for m in matches})),
                snippet="; ".join(m["sample"] for m in matches)[:200],
            ))
            alerts += 1
    agent.last_seen = utcnow()
    session.add(agent)
    session.commit()
    return {"accepted": count, "alerts": alerts, "duplicates": dup, "merged": merged}


@router.post("/screenshot")
async def ingest_screenshot(
    agent_uid: str = Form(...),
    app: str = Form(default=""),
    title: str = Form(default=""),
    os_user: str = Form(default="", max_length=128),
    q_epoch: str = Form(default="", max_length=32),
    q_seq: int | None = Form(default=None),
    captured_at: str = Form(default="", max_length=40),
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    """Ekran suratini qabul qiladi va saqlaydi."""
    agent = session.exec(select(Agent).where(Agent.agent_uid == agent_uid)).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Avval /hello orqali ro'yxatdan o'ting")
    if not seq_gate(session, agent, q_epoch or None, q_seq, Resolver(session, agent)(os_user or agent.last_os_user)):
        session.commit()
        return {"duplicate": True}

    os.makedirs(settings.media_dir, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    safe = f"{agent.id}_{ts}_{uuid.uuid4().hex[:8]}.jpg"
    dest = os.path.join(settings.media_dir, safe)
    data = await _read_limited(file, settings.max_upload_mb)
    sha = hashlib.sha256(data).hexdigest()
    # Oxirgi surat bilan aynan bir xil — qayta saqlanmaydi
    last = session.exec(select(Screenshot).where(Screenshot.agent_id == agent.id)
                        .order_by(Screenshot.id.desc()).limit(1)).first()
    win = _dedupe_window(session)
    lw = last.occurred_at if last and last.occurred_at.tzinfo else (last.occurred_at.replace(tzinfo=timezone.utc) if last else None)
    if last and last.sha256 == sha and win and (_captured_at(captured_at) - lw).total_seconds() <= win:
        agent.last_seen = utcnow()
        session.add(agent)
        session.commit()
        return {"duplicate": True, "of": last.id}
    with open(dest, "wb") as out:
        out.write(data)

    when = _captured_at(captured_at)
    session.add(Screenshot(agent_id=agent.id, employee_id=Resolver(session, agent)(os_user or agent.last_os_user, when),
                           sha256=sha, path=safe, app=app or None, title=title or None, occurred_at=when))
    agent.last_seen = utcnow()
    session.add(agent)
    session.commit()
    return {"saved": safe}


@router.post("/file")
async def ingest_file(
    agent_uid: str = Form(...),
    filename: str = Form(...),
    channel: str = Form(default=""),
    severity: str = Form(default="info"),
    source_path: str = Form(default=""),
    source_url: str = Form(default=""),
    context_app: str = Form(default=""),
    context_title: str = Form(default=""),
    os_user: str = Form(default="", max_length=128),
    q_epoch: str = Form(default="", max_length=32),
    q_seq: int | None = Form(default=None),
    captured_at: str = Form(default="", max_length=40),
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    """Agent ushlagan faylni qabul qiladi va saqlaydi (panelda o'qish uchun)."""
    agent = session.exec(select(Agent).where(Agent.agent_uid == agent_uid)).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Avval /hello orqali ro'yxatdan o'ting")
    if not seq_gate(session, agent, q_epoch or None, q_seq,
                    Resolver(session, agent)(norm_user(os_user) or agent.last_os_user)):
        session.commit()
        return {"duplicate": True}

    base = (os.path.basename(filename.replace("\\", "/")) or "file")[-180:]
    content = await _read_limited(file, settings.max_upload_mb)
    sha = hashlib.sha256(content).hexdigest()
    user = norm_user(os_user) or agent.last_os_user
    when = _captured_at(captured_at)
    emp = Resolver(session, agent)(user, when)

    # 1) AYNAN shu harakat allaqachon yozilgan (shu agent, mazmun, nom, kanal; Telegram'da — shu chat,
    #    USB'da — shu manzil; siyosatdagi oraliq ichida, standart 5 daqiqa) -> qayta saqlanmaydi
    same = [CapturedFile.agent_id == agent.id, CapturedFile.sha256 == sha, CapturedFile.filename == base,
            CapturedFile.occurred_at >= when - timedelta(seconds=_dedupe_window(session) or 0),
            (CapturedFile.channel == channel) if channel else CapturedFile.channel.is_(None)]
    if channel == "telegram_out":
        same.append(CapturedFile.context_title == (context_title or None))
    if channel == "usb":
        same.append(CapturedFile.source_path == (source_path or None))
    dup = session.exec(select(CapturedFile).where(*same).limit(1)).first() if _dedupe_window(session) else None
    if dup:
        agent.last_seen = utcnow()
        session.add(agent)
        session.commit()
        return {"duplicate": True, "of": dup.id}

    # 2) Bir xil MAZMUN diskda va matn chiqarishda faqat BIR marta: boshqa harakat (yuklab olindi -> Telegram'da
    #    yuborildi -> USB'ga ko'chirildi) alohida dalil yozuvi, lekin fayl nusxasi va o'qilgan matn umumiy
    prev = session.exec(select(CapturedFile).where(CapturedFile.sha256 == sha).limit(1)).first()
    if prev and os.path.exists(os.path.join(settings.media_dir, prev.path)):
        rel_path, doc_text, method = prev.path, prev.content_text or "", prev.extract_method or ""
        safe_name = os.path.basename(prev.path)
    else:
        files_dir = os.path.join(settings.media_dir, "files")
        os.makedirs(files_dir, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        safe_name = f"{agent.id}_{ts}_{uuid.uuid4().hex[:8]}_{base}"
        with open(os.path.join(files_dir, safe_name), "wb") as out:
            out.write(content)
        rel_path = f"files/{safe_name}"
        # Hujjat ichidagi matn: txt/docx/xlsx/pptx/pdf, skan PDF va rasmlar — OCR orqali.
        # OCR faqat siyosatdagi hajmgacha (katta fayl serverni sekinlashtirmasin); 0 = OCR o'chiq.
        _om = _policy(session).ocr_max_mb
        _ocr_max = None if _om is None else _om * 1024 * 1024
        doc_text, method = await run_in_threadpool(extract_document, content, base, file.content_type, _ocr_max)
    # DLP har harakat uchun tekshiriladi (siyosat o'zgargan bo'lishi mumkin)
    matches = _scan(session, doc_text) if doc_text else []
    via_ocr = method in ("ocr", "ocr-pdf")
    if matches:
        severity = "crit"

    cf = CapturedFile(
        agent_id=agent.id, employee_id=emp, os_user=user, sha256=sha, filename=base, path=rel_path,
        source_path=source_path or None, source_url=source_url or None,
        context_app=context_app or None, context_title=context_title or None,
        size=len(content), mime=file.content_type, channel=channel or None, severity=severity,
        content_text=doc_text or None, extract_method=method or None, occurred_at=when,
    )
    session.add(cf)
    if matches:
        session.flush()
        snippet = "; ".join(m["sample"] for m in matches)[:200]
        if via_ocr:
            snippet = f"[OCR] {snippet}"   # rasm/skan'dan o'qilganini bildiradi
        elif method and method != "text":
            snippet = f"[{method.upper()}] {snippet}"
        session.add(Detection(
            agent_id=agent.id, employee_id=emp, source="file", ref_id=cf.id,
            kinds=",".join(sorted({m["kind"] for m in matches})),
            snippet=snippet,
        ))
    agent.last_seen = utcnow()
    session.add(agent)
    session.commit()
    return {"saved": safe_name, "size": len(content), "detections": len(matches), "ocr": via_ocr,
            "extracted": method or None, "chars": len(doc_text or "")}
