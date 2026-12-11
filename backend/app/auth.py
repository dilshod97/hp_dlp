"""Autentifikatsiya va avtorizatsiya.

- Agentlar: X-API-Key sarlavhasi (doimiy vaqtli taqqoslash).
- Panel: login/parol -> HMAC bilan imzolangan token (Authorization: Bearer).
  Har so'rovda foydalanuvchi DB'dan qayta tekshiriladi: o'chirilgan/bloklangan foydalanuvchi
  yoki roli o'zgargan bo'lsa — darhol ta'sir qiladi; parol almashsa eski tokenlar bekor bo'ladi.
- Parollar: PBKDF2-SHA256, 600 000 iteratsiya (eski 200k xeshlar ham o'qiladi va login paytida yangilanadi).
- Login urinishlari cheklanadi (brute-force himoyasi).
- Media (skrinshot/fayl) — qisqa muddatli imzolangan havolalar orqali (<img> token yubora olmaydi).
"""
import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, Header, HTTPException, status
from sqlmodel import Session, select

from .config import settings
from .database import get_session

TOKEN_TTL = 8 * 3600          # 8 soat
PBKDF2_ITER = 600_000
_LEGACY_ITER = 200_000

# Rollar: kim nimani ko'radi (superadmin hammasini ko'radi)
CONTENT_ROLES = ("admin", "operator")       # xodimlarning kuzatuv ma'lumotlari (matn, skrinshot, fayl)
AUDIT_ROLES = ("admin", "auditor")          # audit jurnali


# ---------- Parol ----------
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITER)
    return f"pbkdf2_sha256${PBKDF2_ITER}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        if stored.startswith("pbkdf2_sha256$"):
            _, it, salt_hex, hash_hex = stored.split("$", 3)
            iters = int(it)
        else:                                   # eski format: salt$hash (200k)
            salt_hex, hash_hex = stored.split("$", 1)
            iters = _LEGACY_ITER
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), iters)
        return hmac.compare_digest(dk.hex(), hash_hex)
    except Exception:  # noqa: BLE001
        return False


def needs_rehash(stored: str) -> bool:
    return not stored.startswith(f"pbkdf2_sha256${PBKDF2_ITER}$")


_DUMMY_HASH = hash_password("dummy-password-for-timing")


def dummy_verify() -> None:
    """Foydalanuvchi topilmasa ham bir xil vaqt sarflash (login nomlarini aniqlashga qarshi)."""
    verify_password("x", _DUMMY_HASH)


def password_problem(password: str) -> str | None:
    """Parol siyosati: kamida 10 belgi, harf va raqam."""
    if len(password or "") < 10:
        return "Parol kamida 10 belgidan iborat bo'lsin"
    if not re.search(r"[A-Za-zА-Яа-я]", password) or not re.search(r"\d", password):
        return "Parolda harf va raqam bo'lsin"
    return None


# ---------- Token ----------
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _sign(data: bytes) -> str:
    return _b64(hmac.new(settings.secret_key.encode(), data, hashlib.sha256).digest())


def _pw_fingerprint(password_hash: str) -> str:
    """Parol xeshidan qisqa iz — parol almashsa eski tokenlar yaroqsiz bo'ladi."""
    return _sign(("pw:" + password_hash).encode())[:12]


def make_token(username: str, role: str, password_hash: str = "") -> str:
    payload = {"u": username, "r": role, "pv": _pw_fingerprint(password_hash), "exp": int(time.time()) + TOKEN_TTL}
    body = _b64(json.dumps(payload).encode())
    return f"{body}.{_sign(body.encode())}"


def parse_token(token: str) -> dict | None:
    try:
        body, sig = token.split(".", 1)
        if not hmac.compare_digest(sig, _sign(body.encode())):
            return None
        pad = "=" * (-len(body) % 4)
        payload = json.loads(base64.urlsafe_b64decode(body + pad))
        if payload.get("exp", 0) < time.time():
            return None
        return payload
    except Exception:  # noqa: BLE001
        return None


# ---------- Dependencies ----------
def require_agent_key(x_api_key: str = Header(default="")) -> None:
    if not hmac.compare_digest(x_api_key.encode(), settings.agent_api_key.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Noto'g'ri yoki yo'q agent kaliti")


def require_dashboard(authorization: str = Header(default=""), session: Session = Depends(get_session)) -> dict:
    from .models import User
    prefix = "Bearer "
    token = authorization[len(prefix):] if authorization.startswith(prefix) else ""
    payload = parse_token(token)
    unauth = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                           detail="Kirish talab qilinadi yoki token muddati tugagan")
    if not payload:
        raise unauth
    user = session.exec(select(User).where(User.username == payload.get("u"))).first()
    # Foydalanuvchi o'chirilgan/bloklangan yoki parol almashgan bo'lsa — token yaroqsiz
    if not user or not user.active or not hmac.compare_digest(payload.get("pv", ""), _pw_fingerprint(user.password_hash)):
        raise unauth
    return {"u": user.username, "r": user.role, "id": user.id}   # rol DB'dan (tokendan emas)


def require_role(*roles: str):
    """Faqat berilgan rollarga ruxsat. superadmin hamma joyga kiradi."""
    def dep(ctx: dict = Depends(require_dashboard)) -> dict:
        if ctx["r"] != "superadmin" and ctx["r"] not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bu amal uchun ruxsat yo'q")
        return ctx
    return dep


require_content = require_role(*CONTENT_ROLES)


# ---------- Login urinishlarini cheklash ----------
class LoginLimiter:
    """15 daqiqada IP+login bo'yicha 5 ta, IP bo'yicha 20 ta xato urinish — keyin vaqtincha bloklanadi."""
    WINDOW = 15 * 60
    PER_USER = 5
    PER_IP = 20

    def __init__(self):
        self._fail: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, key: str, now: float) -> deque:
        q = self._fail[key]
        while q and now - q[0] > self.WINDOW:
            q.popleft()
        return q

    def blocked(self, ip: str, username: str) -> int:
        """Bloklangan bo'lsa — necha soniyadan keyin urinish mumkin, aks holda 0."""
        now = time.time()
        with self._lock:
            for key, limit in ((f"u:{ip}:{username.lower()}", self.PER_USER), (f"ip:{ip}", self.PER_IP)):
                q = self._trim(key, now)
                if len(q) >= limit:
                    return int(self.WINDOW - (now - q[0])) + 1
        return 0

    def fail(self, ip: str, username: str) -> None:
        now = time.time()
        with self._lock:
            self._fail[f"u:{ip}:{username.lower()}"].append(now)
            self._fail[f"ip:{ip}"].append(now)

    def success(self, ip: str, username: str) -> None:
        with self._lock:
            self._fail.pop(f"u:{ip}:{username.lower()}", None)

    def reset(self) -> None:
        with self._lock:
            self._fail.clear()


login_limiter = LoginLimiter()


def client_ip(request) -> str:
    """nginx orqasida X-Real-IP, aks holda to'g'ridan-to'g'ri ulanish manzili."""
    return (request.headers.get("x-real-ip") or (request.client.host if request.client else "") or "?")[:64]


# ---------- Media: qisqa muddatli imzolangan havolalar ----------
MEDIA_TTL = 600   # 10 daqiqa


def sign_media(path: str) -> str:
    """'files/abc.pdf' -> '/api/v1/media/files/abc.pdf?e=..&s=..' (10 daqiqalik oynalarda barqaror)."""
    exp = (int(time.time()) // MEDIA_TTL + 2) * MEDIA_TTL
    sig = _sign(f"media:{path}|{exp}".encode())
    return f"/api/v1/media/{path}?e={exp}&s={sig}"


def verify_media(path: str, exp: int, sig: str) -> bool:
    if exp < time.time():
        return False
    return hmac.compare_digest(sig or "", _sign(f"media:{path}|{exp}".encode()))
