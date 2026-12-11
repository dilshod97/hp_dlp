"""Litsenziyalash — offline imzolangan litsenziya (hamma joyda, air-gap'da ham ishlaydi).

Model:
  - Vendor (biz) Ed25519 maxfiy kalit bilan litsenziya faylini imzolaydi.
  - Backend ichiga faqat OCHIQ kalit joylashtiriladi (soxtalashtirib bo'lmaydi).
  - Litsenziya: {org, max_agents, features, expires_at, hw_fingerprint?} + imzo.
  - Air-gap mijoz: fayl yetarli (internet shart emas).
  - Internet bo'lsa: ustiga heartbeat/revoke qo'shiladi (L3, keyingi bosqich).

Ishga tushishda tekshiriladi; seat limiti `ingest.hello` da qo'llanadi.
Litsenziya yo'q bo'lsa — DEV rejimi (kichik limit + ogohlantirish), crash bo'lmaydi.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import platform
import uuid
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timezone
from typing import Optional

log = logging.getLogger("license")

# Vendor OCHIQ kalit (raw 32 bayt, base64). Ishlab chiqarishда bu yerga QO'YILADI
# (mint asbobi `--genkey` bilan yaratadi). Bo'sh bo'lsa — config/env dan olinadi.
EMBEDDED_PUBKEY_B64 = ""

# Litsenziya umuman yo'q bo'lganда (DEV/sinov) ruxsat etiladigan maksimal agent.
DEV_MAX_AGENTS = 5

# Imzolanadigan maydonlar (sig bundan tashqari).
_SIGNED_FIELDS = (
    "license_id", "org_name", "max_agents", "features",
    "issued_at", "expires_at", "grace_days", "hw_fingerprint",
)


@dataclass
class LicenseStatus:
    """Litsenziyaning joriy holati — panel va enforcement uchun."""
    mode: str                      # licensed | grace | expired | invalid | hw_mismatch | unlicensed
    valid: bool                    # seat'dan tashqari, umuman "to'g'ri litsenziya"mi
    max_agents: int                # ruxsat etilgan qurilma (effektiv)
    org_name: Optional[str] = None
    license_id: Optional[str] = None
    features: list[str] = field(default_factory=list)
    expires_at: Optional[str] = None
    days_left: Optional[int] = None
    reason: Optional[str] = None    # nega invalid/expired (admin uchun)

    def has_feature(self, name: str) -> bool:
        return (not self.features) or (name in self.features)

    def public(self) -> dict:
        d = asdict(self)
        return d


# ---------- Server apparat "barmoq izi" ----------
def hardware_fingerprint() -> str:
    """Shu serverni aniqlovchi barqaror hash (litsenziyani boshqa serverga ko'chirmaslik uchun)."""
    parts = []
    # Linux machine-id (Docker konteynerда ham barqaror, agar host'dan bind qilinса)
    for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            with open(p) as f:
                v = f.read().strip()
                if v:
                    parts.append(v)
                    break
        except OSError:
            pass
    # MAC manzil (fallback / qo'shimcha)
    try:
        parts.append(f"{uuid.getnode():012x}")
    except Exception:  # noqa: BLE001
        pass
    parts.append(platform.machine() or "")
    raw = "|".join(parts) or "unknown"
    return "sha256:" + hashlib.sha256(raw.encode()).hexdigest()[:32]


# ---------- Imzo yordamchилари ----------
def _canonical(payload: dict) -> bytes:
    body = {k: payload.get(k) for k in _SIGNED_FIELDS if k in payload}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _load_pubkey(pubkey_b64: str):
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        raw = base64.b64decode(pubkey_b64)
        return Ed25519PublicKey.from_public_bytes(raw)
    except Exception as e:  # noqa: BLE001
        log.error("Ochiq kalitni o'qib bo'lmadi: %s", e)
        return None


def _verify_sig(payload: dict, pubkey_b64: str) -> bool:
    from cryptography.exceptions import InvalidSignature
    pub = _load_pubkey(pubkey_b64)
    if pub is None:
        return False
    sig_b64 = payload.get("sig") or ""
    try:
        sig = base64.b64decode(sig_b64)
        pub.verify(sig, _canonical(payload))
        return True
    except (InvalidSignature, Exception):  # noqa: BLE001
        return False


def _parse_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


# ---------- Asosiy: litsenziyani yuklab tekshirish ----------
def evaluate(license_path: str, pubkey_b64: str, bind_hardware: bool = True,
             dev_max_agents: int = DEV_MAX_AGENTS) -> LicenseStatus:
    """Litsenziya faylini o'qib, imzo/muddat/apparatni tekshiradi va holat qaytaradi."""
    # Kodga joylangan vendor kaliti DOIM ustun: mijoz env orqali o'z kalitini qo'yib
    # "cheksiz" litsenziya yasay olmasligi uchun. Env/config faqat dev'da (kalit joylanmagan).
    pubkey_b64 = (EMBEDDED_PUBKEY_B64 or pubkey_b64 or "").strip()

    # 1) Ochiq kalit yo'q yoki fayl yo'q -> DEV rejimi (crash yo'q)
    if not pubkey_b64:
        log.warning("Litsenziya ochiq kaliti o'rnatilmagan — DEV rejimi (maks %d agent)", dev_max_agents)
        return LicenseStatus(mode="unlicensed", valid=False, max_agents=dev_max_agents,
                             reason="Ochiq kalit o'rnatilmagan (DEV)")
    if not license_path or not os.path.exists(license_path):
        log.warning("Litsenziya fayli topilmadi: %s — DEV rejimi (maks %d agent)", license_path, dev_max_agents)
        return LicenseStatus(mode="unlicensed", valid=False, max_agents=dev_max_agents,
                             reason="Litsenziya fayli yo'q (DEV)")

    # 2) Faylni o'qish
    try:
        with open(license_path, encoding="utf-8") as f:
            payload = json.load(f)
    except Exception as e:  # noqa: BLE001
        return LicenseStatus(mode="invalid", valid=False, max_agents=0,
                             reason=f"Faylni o'qib bo'lmadi: {e}")

    # 3) Imzo
    if not _verify_sig(payload, pubkey_b64):
        return LicenseStatus(mode="invalid", valid=False, max_agents=0,
                             reason="Imzo noto'g'ri (fayl buzilgan yoki soxta)")

    org = payload.get("org_name")
    lic_id = payload.get("license_id")
    features = payload.get("features") or []
    max_agents = int(payload.get("max_agents") or 0)
    expires_at = payload.get("expires_at")

    # 4) Apparatga bog'lanish
    hw = payload.get("hw_fingerprint")
    if bind_hardware and hw:
        if hw != hardware_fingerprint():
            return LicenseStatus(mode="hw_mismatch", valid=False, max_agents=0,
                                 org_name=org, license_id=lic_id, expires_at=expires_at,
                                 reason="Litsenziya boshqa serverga biriktirilgan")

    # 5) Muddat + grace
    today = datetime.now(timezone.utc).date()
    exp = _parse_date(expires_at)
    grace = int(payload.get("grace_days") or 0)
    days_left = (exp - today).days if exp else None

    if exp and today > exp:
        from datetime import timedelta
        if today <= exp + timedelta(days=grace):
            return LicenseStatus(mode="grace", valid=True, max_agents=max_agents,
                                 org_name=org, license_id=lic_id, features=features,
                                 expires_at=expires_at, days_left=days_left,
                                 reason=f"Muddat tugadi, imtiyozli davr ({grace} kun)")
        return LicenseStatus(mode="expired", valid=False, max_agents=0,
                             org_name=org, license_id=lic_id, features=features,
                             expires_at=expires_at, days_left=days_left,
                             reason="Litsenziya muddati tugagan")

    return LicenseStatus(mode="licensed", valid=True, max_agents=max_agents,
                         org_name=org, license_id=lic_id, features=features,
                         expires_at=expires_at, days_left=days_left)


# ---------- Jarayon davomidagi keshlangan holat ----------
_STATUS: Optional[LicenseStatus] = None


def refresh(license_path: str, pubkey_b64: str, bind_hardware: bool = True,
            dev_max_agents: int = DEV_MAX_AGENTS) -> LicenseStatus:
    global _STATUS
    _STATUS = evaluate(license_path, pubkey_b64, bind_hardware, dev_max_agents)
    log.info("Litsenziya holati: mode=%s max_agents=%s org=%s",
             _STATUS.mode, _STATUS.max_agents, _STATUS.org_name)
    return _STATUS


def status() -> LicenseStatus:
    if _STATUS is None:
        # Hali yuklanmagan bo'lsa — xavfsiz DEV holati
        return LicenseStatus(mode="unlicensed", valid=False, max_agents=DEV_MAX_AGENTS,
                             reason="Hali yuklanmagan")
    return _STATUS
