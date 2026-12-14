"""Ma'lumotlar bazasi modellari."""
from datetime import datetime, timezone
from typing import Optional

from sqlmodel import SQLModel, Field, Column, JSON, Text


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Agent(SQLModel, table=True):
    """Ro'yxatdan o'tgan bitta kompyuter (agent)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    agent_uid: str = Field(index=True, unique=True)   # agent o'zini tanituvchi UUID
    hostname: str = Field(index=True)                 # avtomatik (agentdan)
    full_name: Optional[str] = None                   # avtomatik (agent sozlamasidan)
    agent_version: Optional[str] = None               # agentning joriy versiyasi
    display_name: Optional[str] = None                # ADMIN qo'lda beradi (asosiy nom)
    note: Optional[str] = None                        # admin izohi (masalan: ishdan bo'shagan sana)
    active: bool = True                               # xodim ishdan bo'shasa -> False
    ip_address: Optional[str] = None
    os_name: Optional[str] = None
    last_os_user: Optional[str] = None                # oxirgi kirgan Windows akkaunti
    sysinfo: Optional[dict] = Field(default=None, sa_column=Column(JSON))   # qurilma ma'lumotlari (agent 0.6.4+)
    # Masofadan bloklash (admin paneldan): ekran va/yoki tarmoqdan ajratish
    lock_screen: bool = False
    lock_isolate: bool = False
    lock_reason: Optional[str] = None
    lock_by: Optional[str] = None
    lock_at: Optional[datetime] = None
    lock_seq: int = 0                                 # har bloklashda +1 (agent oflayn kod bilan ochganini ajratish)
    lock_code_hash: Optional[str] = None              # bir martalik ochish kodi xeshi (kodning o'zi saqlanmaydi)
    lock_applied_at: Optional[datetime] = None        # agent bloklashni qo'llaganini tasdiqlagan vaqt
    lock_usb: bool = False                             # shu kompyuter uchun alohida USB bloklash (global siyosatdan tashqari)
    # Agent diskdagi navbatining davri va oxirgi qabul qilingan raqami (takror/yo'qolgan yozuvni aniqlash)
    q_epoch: Optional[str] = None
    q_last: int = 0
    last_seen: datetime = Field(default_factory=utcnow)
    created_at: datetime = Field(default_factory=utcnow)


class Employee(SQLModel, table=True):
    """Xodim (shaxs). Qurilma (Agent) bilan bog'lanishi — Assignment orqali, sanalar bilan.

    Har bir yozuv (hodisa, fayl, skrinshot, aniqlash) kelgan PAYTDAGI xodimga muhrlanadi (employee_id):
    kompyuter boshqa xodimga o'tkazilsa, eski ishlar eski xodimda qoladi.
    """
    id: Optional[int] = Field(default=None, primary_key=True)
    full_name: str = Field(index=True)
    position: Optional[str] = None
    department: Optional[str] = Field(default=None, index=True)
    note: Optional[str] = None
    active: bool = True                      # ishdan ketgan -> False (tarixi saqlanadi)
    auto: bool = False                       # avtomatik yaratilgan (yangi Windows akkaunti) — admin tasdiqlashi kerak
    created_at: datetime = Field(default_factory=utcnow)


class Assignment(SQLModel, table=True):
    """Qurilma -> xodim biriktirilishi (davr bilan). os_user bo'lsa — faqat shu Windows akkaunti uchun."""
    id: Optional[int] = Field(default=None, primary_key=True)
    employee_id: int = Field(index=True, foreign_key="employee.id")
    agent_id: int = Field(index=True, foreign_key="agent.id")
    os_user: Optional[str] = Field(default=None, index=True)   # "DOMEN\login" (kichik harf); None = qurilmadagi har qanday akkaunt
    valid_from: datetime = Field(default_factory=utcnow, index=True)
    valid_to: Optional[datetime] = Field(default=None, index=True)   # None = hozir ham amalda
    created_by: Optional[str] = None
    reason: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)


class Event(SQLModel, table=True):
    """Agentdan kelgan bitta hodisa (faol oyna, USB, hok.)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    agent_id: int = Field(index=True, foreign_key="agent.id")
    employee_id: Optional[int] = Field(default=None, index=True)   # yozuv paytidagi xodim (o'zgarmaydi)
    os_user: Optional[str] = None                                  # Windows akkaunti
    type: str = Field(index=True)                 # active_window, usb, print, ...
    channel: Optional[str] = None                 # telegram, email, usb, clipboard...
    severity: str = Field(default="info")         # info, warn, crit
    app: Optional[str] = None
    title: Optional[str] = None
    text: Optional[str] = None                    # klaviatura matni / tavsif
    details: dict = Field(default_factory=dict, sa_column=Column(JSON))
    occurred_at: datetime = Field(default_factory=utcnow, index=True)
    created_at: datetime = Field(default_factory=utcnow)


class User(SQLModel, table=True):
    """Panelga kiradigan admin foydalanuvchi."""
    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True)
    password_hash: str
    role: str = Field(default="admin")   # superadmin, admin, operator, auditor
    active: bool = True
    created_at: datetime = Field(default_factory=utcnow)


class CapturedFile(SQLModel, table=True):
    """Agent orqali ushlangan fayl (USB, e-mail, telegram, hok.)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    agent_id: int = Field(index=True, foreign_key="agent.id")
    employee_id: Optional[int] = Field(default=None, index=True)
    os_user: Optional[str] = None
    sha256: Optional[str] = Field(default=None, index=True)   # mazmun xeshi: bir xil fayl diskda BIR marta saqlanadi
    filename: str
    path: str                              # media ichidagi nisbiy yo'l (serverda)
    source_path: Optional[str] = None      # fayl kompyuterda qayerda edi (masalan C:\Users\...\Downloads)
    source_url: Optional[str] = None       # qayerdan yuklangan (brauzer Zone.Identifier)
    context_app: Optional[str] = None      # fayl paydo bo'lganда faol dastur (Chrome/Telegram...)
    context_title: Optional[str] = None    # faol oyna sarlavhasi (Telegram chat nomi / sahifa)
    size: int = 0
    mime: Optional[str] = None
    channel: Optional[str] = None          # usb, file, ...
    severity: str = Field(default="info")
    content_text: Optional[str] = Field(default=None, sa_column=Column(Text))  # hujjat ichidagi matn (docx/pdf/OCR)
    extract_method: Optional[str] = None   # text | docx | xlsx | pptx | pdf | ocr-pdf | ocr | legacy
    occurred_at: datetime = Field(default_factory=utcnow, index=True)
    created_at: datetime = Field(default_factory=utcnow)


class Policy(SQLModel, table=True):
    """DLP siyosati — bitta sozlamalar yozuvi (id=1)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    keywords: str = Field(default="maxfiy,confidential,parol,password,secret")
    detect_cards: bool = True
    detect_passport: bool = True
    block_usb: bool = False          # olib yuriladigan disklarga yozishni to'sish (agent/guard: WriteProtect)
    watermark: bool = False          # ekran suv belgisi (xodim ismi+vaqt) — suratga olib chiqishni qaytaradi
    watermark_opacity: int = 5       # suv belgisi ko'rinishi (%): past = deyarli ko'rinmas, admin kuchaytira oladi
    watermark_color: str = "#9aa0a0" # suv belgisi matni rangi (hex)
    ocr_max_mb: int = 2              # faqat shu hajmgacha (MB) fayllar OCR qilinadi (katta fayl sekinlashtirmasin); 0 = OCR o'chiq
    retention_days: int = 90         # ma'lumotni qancha saqlash
    dedupe_minutes: int = 5          # shu oraliqda aynan bir xil ma'lumot (fayl harakati, bufer, ekran) qayta saqlanmaydi
    updated_at: datetime = Field(default_factory=utcnow)


class AgentRelease(SQLModel, table=True):
    """Agentning chiqarilgan versiyasi (avtomatik yangilanish uchun)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    version: str = Field(index=True, unique=True)   # masalan "0.5.0"
    filename: str
    path: str                                       # media ichidagi yo'l
    sha256: str
    signature: Optional[str] = None                 # Ed25519 imzo (sha256 hex ustidan, vendor oflayn imzolaydi)
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)


class AuditLog(SQLModel, table=True):
    """Admin harakatlari jurnali — kim nima qildi/ko'rdi."""
    id: Optional[int] = Field(default=None, primary_key=True)
    actor: str                        # foydalanuvchi nomi
    action: str                       # login, policy_update, agent_update, user_create, file_view ...
    target: Optional[str] = None      # nimaga nisbatan
    ip: Optional[str] = None          # qaysi manzildan
    created_at: datetime = Field(default_factory=utcnow, index=True)


class Detection(SQLModel, table=True):
    """Maxfiy ma'lumot aniqlangan holat."""
    id: Optional[int] = Field(default=None, primary_key=True)
    agent_id: int = Field(index=True, foreign_key="agent.id")
    employee_id: Optional[int] = Field(default=None, index=True)
    source: str                       # "event" yoki "file"
    ref_id: Optional[int] = None      # tegishli Event yoki CapturedFile id
    kinds: str                        # topilgan turlar: "card,keyword"
    snippet: Optional[str] = None     # niqoblangan namuna
    severity: str = Field(default="crit")
    occurred_at: datetime = Field(default_factory=utcnow, index=True)


class Screenshot(SQLModel, table=True):
    """Saqlangan ekran surati."""
    id: Optional[int] = Field(default=None, primary_key=True)
    agent_id: int = Field(index=True, foreign_key="agent.id")
    employee_id: Optional[int] = Field(default=None, index=True)
    sha256: Optional[str] = Field(default=None, index=True)
    path: str
    app: Optional[str] = None
    title: Optional[str] = None
    occurred_at: datetime = Field(default_factory=utcnow, index=True)
    created_at: datetime = Field(default_factory=utcnow)
