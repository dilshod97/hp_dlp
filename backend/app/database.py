"""Ma'lumotlar bazasi ulanishi (SQLModel)."""
import logging

from sqlmodel import SQLModel, Session, create_engine, select

from .config import settings

log = logging.getLogger("db")

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, echo=False, connect_args=connect_args)


def init_db() -> None:
    from . import models  # noqa: F401
    SQLModel.metadata.create_all(engine)
    _migrate()
    _seed_admin()
    _seed_policy()


def _migrate() -> None:
    """create_all mavjud jadvalga ustun qo'shmaydi — yangi ustunlarni shu yerda qo'shamiz."""
    from sqlalchemy import inspect, text
    wanted = {
        "capturedfile": {"content_text": "TEXT", "extract_method": "VARCHAR", "employee_id": "INTEGER", "os_user": "VARCHAR",
                         "sha256": "VARCHAR"},
        "auditlog": {"ip": "VARCHAR"},
        "agentrelease": {"signature": "VARCHAR"},
        "policy": {"dedupe_minutes": "INTEGER DEFAULT 5", "watermark": "BOOLEAN DEFAULT 0",
                   "watermark_opacity": "INTEGER DEFAULT 5", "watermark_color": "VARCHAR DEFAULT '#9aa0a0'",
                   "ocr_max_mb": "INTEGER DEFAULT 2"},
        "agent": {"last_os_user": "VARCHAR", "sysinfo": "JSON", "lock_screen": "BOOLEAN DEFAULT 0", "lock_isolate": "BOOLEAN DEFAULT 0",
                  "lock_reason": "VARCHAR", "lock_by": "VARCHAR", "lock_at": "TIMESTAMP", "lock_seq": "INTEGER DEFAULT 0",
                  "lock_code_hash": "VARCHAR", "lock_applied_at": "TIMESTAMP", "lock_usb": "BOOLEAN DEFAULT 0",
                  "q_epoch": "VARCHAR", "q_last": "INTEGER DEFAULT 0"},
        "event": {"employee_id": "INTEGER", "os_user": "VARCHAR"},
        "detection": {"employee_id": "INTEGER"},
        "screenshot": {"employee_id": "INTEGER", "sha256": "VARCHAR"},
    }
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in wanted.items():
            if not insp.has_table(table):
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for col, typ in cols.items():
                if col not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {typ}"))
                    log.info("Migratsiya: %s.%s qo'shildi", table, col)
            for icol in ("employee_id", "sha256"):
                if icol in cols:
                    conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_{icol} ON {table} ({icol})"))
    _backfill_employees()


def _backfill_employees() -> None:
    """Eski ma'lumot: har qurilma uchun xodim yaratib, yozuvlarni unga muhrlaydi (bir marta).

    Avvalgi versiyada xodim = qurilma edi, shuning uchun eski yozuvlar o'sha qurilmaning nomidagi xodimga
    beriladi. Keyingi o'tkazishlar faqat YANGI yozuvlarga ta'sir qiladi."""
    from sqlalchemy import text
    from .models import Agent, Assignment, Employee
    with Session(engine) as session:
        agents = session.exec(select(Agent)).all()
        for a in agents:
            if session.exec(select(Assignment).where(Assignment.agent_id == a.id)).first():
                continue
            emp = Employee(full_name=a.display_name or a.full_name or a.hostname, note="Migratsiya: qurilmadan")
            session.add(emp)
            session.flush()
            session.add(Assignment(employee_id=emp.id, agent_id=a.id, os_user=None,
                                   valid_from=a.created_at, created_by="system", reason="migratsiya"))
            for t in ("event", "capturedfile", "detection", "screenshot"):
                session.execute(text(f"UPDATE {t} SET employee_id = :e WHERE agent_id = :a AND employee_id IS NULL")
                             .bindparams(e=emp.id, a=a.id))
            log.info("Migratsiya: qurilma #%s -> xodim #%s (%s)", a.id, emp.id, emp.full_name)
        session.commit()


def _seed_policy() -> None:
    from .models import Policy
    with Session(engine) as session:
        if session.get(Policy, 1) is None:
            session.add(Policy(id=1))
            session.commit()
            log.info("Standart DLP siyosati yaratildi")


def _seed_admin() -> None:
    """Hech qanday foydalanuvchi bo'lmasa, standart admin yaratadi."""
    from .models import User
    from .auth import hash_password

    with Session(engine) as session:
        exists = session.exec(select(User)).first()
        if exists:
            return
        user = User(
            username=settings.admin_username,
            password_hash=hash_password(settings.admin_password),
            role="superadmin",
        )
        session.add(user)
        session.commit()
        log.warning("Standart admin yaratildi: %s (parolni almashtiring!)", settings.admin_username)


def get_session():
    with Session(engine) as session:
        yield session
