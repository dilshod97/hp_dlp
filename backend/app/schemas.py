"""API uchun kirish/chiqish sxemalari (Pydantic)."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class HelloIn(BaseModel):
    agent_uid: str = Field(min_length=8, max_length=64)
    hostname: str = Field(max_length=255)
    full_name: Optional[str] = Field(default=None, max_length=255)
    ip_address: Optional[str] = Field(default=None, max_length=64)
    os_name: Optional[str] = Field(default=None, max_length=128)
    agent_version: Optional[str] = Field(default=None, max_length=32)
    os_user: Optional[str] = Field(default=None, max_length=128)    # Windows akkaunti "DOMEN\\login"
    sysinfo: Optional[dict] = None                                  # qurilma ma'lumotlari (cheklangan kalitlar)

    @field_validator("sysinfo")
    @classmethod
    def _clip_sysinfo(cls, v):
        if not isinstance(v, dict):
            return None
        allowed = {"cpu", "arch", "cores", "ram_gb", "os", "vendor", "model", "serial", "disk_total_gb",
                   "disk_free_gb", "uptime_h", "ips"}
        out = {}
        for k in allowed & set(v):
            x = v[k]
            if isinstance(x, str):
                out[k] = x[:200]
            elif isinstance(x, (int, float)) and not isinstance(x, bool):
                out[k] = x
            elif k == "ips" and isinstance(x, list):
                out[k] = [str(i)[:45] for i in x[:8]]
        return out or None


class HelloOut(BaseModel):
    agent_id: int
    # Keyinchalik: agentga yuboriladigan sozlama/siyosat shu yerda qaytadi.
    screenshot_interval_sec: int = 60
    dedupe_sec: int = 300            # agent: o'zgarmagan ekranni shu oraliqda bir marta yuboradi
    latest_version: Optional[str] = None   # serverdagi eng yangi agent relizi — agent darhol yangilanadi
    enabled_collectors: list[str] = ["active_window", "keyboard", "usb", "printer", "software", "screenshot"]
    watermark: bool = False                # ekran suv belgisi yoqilganmi (DLP siyosati)
    watermark_opacity: int = 5             # suv belgisi ko'rinishi (%)
    watermark_color: str = "#9aa0a0"       # suv belgisi rangi


def _clip(n: int):
    """Uzun qiymatni RAD ETMASDAN qisqartiradi: bitta uzun xabar butun paketni (va agent
    navbatini) to'xtatib qo'ymasligi uchun."""
    def f(v):
        return v[:n] if isinstance(v, str) else v
    return f


class EventIn(BaseModel):
    type: str
    channel: Optional[str] = None
    severity: str = "info"
    app: Optional[str] = None
    title: Optional[str] = None
    text: Optional[str] = None
    details: dict = Field(default_factory=dict)
    occurred_at: Optional[datetime] = None

    _c_type = field_validator("type", mode="before")(_clip(32))
    _c_channel = field_validator("channel", mode="before")(_clip(32))
    _c_app = field_validator("app", mode="before")(_clip(255))
    _c_title = field_validator("title", mode="before")(_clip(2000))
    _c_text = field_validator("text", mode="before")(_clip(50000))

    @field_validator("severity", mode="before")
    @classmethod
    def _sev(cls, v):
        return v if v in ("info", "warn", "crit") else "info"


class EventsBatchIn(BaseModel):
    agent_uid: str = Field(min_length=8, max_length=64)
    os_user: Optional[str] = Field(default=None, max_length=128)
    q_epoch: Optional[str] = Field(default=None, max_length=32)        # agent navbati davri
    q_seqs: Optional[list[int]] = Field(default=None, max_length=5000)  # har hodisaning navbat raqami
    events: list[EventIn] = Field(max_length=5000)


class EventOut(BaseModel):
    id: int
    agent_id: int
    employee_id: Optional[int] = None
    os_user: Optional[str] = None
    type: str
    channel: Optional[str]
    severity: str
    app: Optional[str]
    title: Optional[str]
    text: Optional[str]
    details: dict = Field(default_factory=dict)
    occurred_at: datetime


class LoginIn(BaseModel):
    username: str = Field(max_length=120)
    password: str = Field(max_length=256)


class TokenOut(BaseModel):
    token: str
    username: str
    role: str


class AgentUpdate(BaseModel):
    display_name: Optional[str] = None
    note: Optional[str] = None
    active: Optional[bool] = None


class FileOut(BaseModel):
    id: int
    agent_id: int
    employee_id: Optional[int] = None
    filename: str
    url: str
    source_path: Optional[str] = None
    source_url: Optional[str] = None
    context_app: Optional[str] = None
    context_title: Optional[str] = None
    size: int
    mime: Optional[str]
    channel: Optional[str]
    severity: str
    occurred_at: datetime
    extract_method: Optional[str] = None   # hujjat matni qanday olingan (docx/pdf/ocr-pdf/...)
    text: Optional[str] = None             # hujjat ichidagi matn (faqat bitta faylni ochganda)


class ScreenshotOut(BaseModel):
    id: int
    agent_id: int
    employee_id: Optional[int] = None
    url: str
    app: Optional[str]
    title: Optional[str]
    occurred_at: datetime


class AgentOut(BaseModel):
    id: int
    hostname: str
    full_name: Optional[str]
    display_name: Optional[str]
    note: Optional[str]
    active: bool
    ip_address: Optional[str]
    os_name: Optional[str]
    agent_version: Optional[str]
    last_os_user: Optional[str] = None
    sysinfo: Optional[dict] = None
    lock_screen: bool = False
    lock_isolate: bool = False
    lock_reason: Optional[str] = None
    lock_by: Optional[str] = None
    lock_at: Optional[datetime] = None
    lock_applied_at: Optional[datetime] = None
    lock_usb: bool = False
    last_seen: datetime


class VersionOut(BaseModel):
    version: Optional[str] = None
    sha256: Optional[str] = None
    signature: Optional[str] = None
    url: Optional[str] = None
    notes: Optional[str] = None


class ReleaseOut(BaseModel):
    id: int
    version: str
    filename: str
    sha256: str
    signature: Optional[str] = None
    notes: Optional[str]
    created_at: datetime


class OverviewOut(BaseModel):
    agents_total: int
    agents_online: int
    events_today: int
    alerts_today: int
    detections_today: int = 0


class DetectionOut(BaseModel):
    id: int
    agent_id: int
    employee_id: Optional[int] = None
    source: str
    ref_id: Optional[int]
    kinds: str
    snippet: Optional[str]
    severity: str
    occurred_at: datetime


class PolicyOut(BaseModel):
    keywords: str
    detect_cards: bool
    detect_passport: bool
    block_usb: bool
    watermark: bool = False
    watermark_opacity: int = 5
    watermark_color: str = "#9aa0a0"
    ocr_max_mb: int = 2
    retention_days: int
    dedupe_minutes: int = 5


class PolicyUpdate(BaseModel):
    keywords: Optional[str] = Field(default=None, max_length=20000)
    detect_cards: Optional[bool] = None
    detect_passport: Optional[bool] = None
    block_usb: Optional[bool] = None
    watermark: Optional[bool] = None
    watermark_opacity: Optional[int] = Field(default=None, ge=1, le=60)   # ko'rinish % (1 = deyarli ko'rinmas)
    watermark_color: Optional[str] = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    ocr_max_mb: Optional[int] = Field(default=None, ge=0, le=100)         # 0 = OCR o'chiq; N = shu MB gacha fayllar OCR qilinadi
    retention_days: Optional[int] = Field(default=None, ge=7, le=3650)   # 0/salbiy -> hammasi o'chib ketardi
    dedupe_minutes: Optional[int] = Field(default=None, ge=0, le=1440)   # 0 = vaqt bo'yicha takror tekshirilmaydi


class UserOut(BaseModel):
    id: int
    username: str
    role: str
    active: bool
    created_at: datetime


class UserCreate(BaseModel):
    username: str
    password: str
    role: str = "operator"


class UserUpdate(BaseModel):
    password: Optional[str] = None
    role: Optional[str] = None
    active: Optional[bool] = None


class AuditOut(BaseModel):
    id: int
    actor: str
    action: str
    target: Optional[str]
    ip: Optional[str] = None
    created_at: datetime


class LicenseOut(BaseModel):
    mode: str                       # licensed | grace | expired | invalid | hw_mismatch | unlicensed
    valid: bool
    max_agents: int
    seats_used: int = 0             # hozir band qilingan (faol agentlar)
    org_name: Optional[str] = None
    license_id: Optional[str] = None
    features: list[str] = Field(default_factory=list)
    expires_at: Optional[str] = None
    days_left: Optional[int] = None
    reason: Optional[str] = None
