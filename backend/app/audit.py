"""Audit jurnaliga yozish yordamchisi."""
from sqlmodel import Session

from .models import AuditLog


def record(session: Session, actor: str, action: str, target: str | None = None, ip: str | None = None) -> None:
    session.add(AuditLog(actor=(actor or "—")[:120], action=action, target=(target or None) and str(target)[:500], ip=ip))
    # commit chaqiruvchi tomonda bo'ladi
