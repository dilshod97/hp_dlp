"""Agentni avtomatik yangilash.

- Agent (X-API-Key bilan): eng yangi versiyani so'raydi va exe'ni yuklab oladi.
- Superadmin (token bilan): yangi reliz yuklaydi va ro'yxatni ko'radi.

Xavfsizlik:
  - Har reliz vendor tomonidan OFLAYN Ed25519 kalit bilan imzolanadi (tools/license_mint.py sign-release).
    Imzo sha256 (hex) ustidan. Agent imzoni O'ZIGA JOYLANGAN ochiq kalit bilan tekshiradi —
    server buzilsa ham soxta exe o'rnatilmaydi.
  - Server ham (RELEASE_PUBKEY berilgan bo'lsa) imzoni qabul paytida tekshiradi; production'da majburiy.
  - Versiya faqat X.Y.Z formatida; hajm chegaralangan.
"""
import base64
import hashlib
import os
import re
import uuid

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import FileResponse
from sqlmodel import Session, select

from ..auth import require_agent_key, require_role, client_ip
from ..audit import record
from ..config import settings
from ..database import get_session
from ..models import AgentRelease
from ..schemas import VersionOut, ReleaseOut

router = APIRouter(prefix="/api/v1/agent", tags=["updates"])


def _parse(v: str) -> tuple:
    try:
        return tuple(int(x) for x in v.strip().split("."))
    except Exception:  # noqa: BLE001
        return (0,)


def _latest(session: Session) -> AgentRelease | None:
    rows = session.exec(select(AgentRelease)).all()
    return max(rows, key=lambda r: _parse(r.version)) if rows else None


# ---------- Agent tomoni (X-API-Key) ----------
@router.get("/version", response_model=VersionOut, dependencies=[Depends(require_agent_key)])
def latest_version(session: Session = Depends(get_session)):
    rel = _latest(session)
    if not rel:
        return VersionOut()
    return VersionOut(version=rel.version, sha256=rel.sha256, signature=rel.signature,
                      url=f"/api/v1/agent/download/{rel.version}", notes=rel.notes)


@router.get("/download/{version}", dependencies=[Depends(require_agent_key)])
def download(version: str, session: Session = Depends(get_session)):
    rel = session.exec(select(AgentRelease).where(AgentRelease.version == version)).first()
    if not rel:
        raise HTTPException(status_code=404, detail="Bunday versiya yo'q")
    full = os.path.join(settings.media_dir, rel.path)
    if not os.path.exists(full):
        raise HTTPException(status_code=404, detail="Fayl topilmadi")
    return FileResponse(full, filename=rel.filename, media_type="application/octet-stream")


# ---------- Superadmin tomoni (token) ----------
@router.get("/releases", response_model=list[ReleaseOut])
def list_releases(ctx: dict = Depends(require_role("admin", "auditor")), session: Session = Depends(get_session)):
    rows = session.exec(select(AgentRelease).order_by(AgentRelease.created_at.desc())).all()
    return rows


def verify_release_signature(sha256_hex: str, signature_b64: str, pubkey_b64: str) -> bool:
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(pubkey_b64))
        pub.verify(base64.b64decode(signature_b64), sha256_hex.encode())
        return True
    except Exception:  # noqa: BLE001
        return False


@router.post("/releases", response_model=ReleaseOut)
async def upload_release(
    request: Request,
    version: str = Form(...),
    notes: str = Form(default=""),
    signature: str = Form(default=""),
    file: UploadFile = File(...),
    ctx: dict = Depends(require_role("superadmin")),
    session: Session = Depends(get_session),
):
    version = version.strip()
    if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,6}", version):
        raise HTTPException(status_code=400, detail="Versiya X.Y.Z formatida bo'lsin (masalan 0.7.0)")
    if session.exec(select(AgentRelease).where(AgentRelease.version == version)).first():
        raise HTTPException(status_code=400, detail="Bu versiya allaqachon mavjud")

    from .ingest import _read_limited
    content = await _read_limited(file, settings.max_release_mb)
    if content[:2] != b"MZ":
        raise HTTPException(status_code=400, detail="Bu Windows exe fayli emas")
    sha = hashlib.sha256(content).hexdigest()
    signature = signature.strip()
    if settings.release_pubkey:
        if not signature or not verify_release_signature(sha, signature, settings.release_pubkey):
            raise HTTPException(status_code=400, detail="Reliz imzosi noto'g'ri yoki yo'q (sign-release bilan imzolang)")
    elif settings.is_production:
        raise HTTPException(status_code=400, detail="RELEASE_PUBKEY sozlanmagan — imzosiz reliz qabul qilinmaydi")

    rel_dir = os.path.join(settings.media_dir, "agent")
    os.makedirs(rel_dir, exist_ok=True)
    safe = f"hp-dlp-agent-{version}-{uuid.uuid4().hex[:6]}.exe"
    with open(os.path.join(rel_dir, safe), "wb") as out:
        out.write(content)

    rel = AgentRelease(version=version, filename=f"hp-dlp-agent-{version}.exe",
                       path=f"agent/{safe}", sha256=sha, signature=signature or None, notes=(notes or None) and notes[:1000])
    session.add(rel)
    record(session, ctx.get("u"), "release_upload", f"{version} sha256={sha[:16]} imzo={'bor' if signature else 'YOQ'}",
           ip=client_ip(request))
    session.commit()
    session.refresh(rel)
    return rel
