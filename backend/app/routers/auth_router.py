"""Panelga kirish: foydalanuvchi/parol -> token. Urinishlar cheklanadi va audit'ga yoziladi."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session, select

from ..auth import (verify_password, make_token, require_dashboard, login_limiter, dummy_verify,
                    needs_rehash, hash_password, client_ip)
from ..audit import record
from ..database import get_session
from ..models import User
from ..schemas import LoginIn, TokenOut

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, request: Request, session: Session = Depends(get_session)):
    ip = client_ip(request)
    name = (payload.username or "").strip()[:120]
    wait = login_limiter.blocked(ip, name)
    if wait:
        raise HTTPException(status_code=429, detail=f"Juda ko'p urinish. {wait // 60 + 1} daqiqadan keyin qayta urinib ko'ring",
                            headers={"Retry-After": str(wait)})
    user = session.exec(select(User).where(User.username == name)).first()
    if user:
        ok = verify_password(payload.password, user.password_hash)
    else:
        dummy_verify()          # foydalanuvchi yo'q bo'lsa ham bir xil vaqt
        ok = False
    if not ok or not user.active:
        login_limiter.fail(ip, name)
        record(session, name or "?", "login_failed", None, ip=ip)
        session.commit()
        raise HTTPException(status_code=401, detail="Login yoki parol noto'g'ri")
    login_limiter.success(ip, name)
    if needs_rehash(user.password_hash):            # eski (200k) xeshni yangilash
        user.password_hash = hash_password(payload.password)
        session.add(user)
    record(session, user.username, "login", None, ip=ip)
    session.commit()
    return TokenOut(token=make_token(user.username, user.role, user.password_hash), username=user.username, role=user.role)


@router.get("/me")
def me(ctx: dict = Depends(require_dashboard)):
    return {"username": ctx.get("u"), "role": ctx.get("r")}
