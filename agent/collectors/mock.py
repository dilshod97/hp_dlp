"""Mac/rivojlantirish uchun soxta kolektorlar — Windows bo'lmagan joyda ishlatiladi.

Butun quvurni (agent → server → panel) Windows'siz sinab ko'rish imkonini beradi.
Har bir soxta kolektor haqiqiy kolektor bilan bir xil hodisa formatini qaytaradi.
"""
import io
import random
import time
import zipfile

from .base import Collector, FileProvider, now_iso

_APPS = [
    ("chrome.exe", "Yangiliklar — Google Chrome"),
    ("Telegram.exe", "Ish guruhi — Telegram"),
    ("Code.exe", "main.py — Visual Studio Code"),
    ("EXCEL.EXE", "hisobot_2026.xlsx — Excel"),
    ("OUTLOOK.EXE", "Kiruvchi xatlar — Outlook"),
]

# Telegram chatlari (demo). Haqiqiy agentda chat nomi Telegram oyna sarlavhasidan olinadi:
# "Alisher Karimov — Telegram" -> "Alisher Karimov".
_TG_CHATS = ["Ish guruhi", "Alisher Karimov", "Buxgalteriya", "Dilnoza (HR)", "Rahbariyat", "Sardor Xasanov"]


def _pick_app():
    """Tasodifiy oyna; Telegram bo'lsa — tasodifiy chat sarlavhasi bilan."""
    app, title = random.choice(_APPS)
    if app == "Telegram.exe":
        title = f"{random.choice(_TG_CHATS)} — Telegram"
    return app, title


class MockActiveWindow(Collector):
    """Faol oyna almashganda, tark etilgan oynada sarflangan vaqtni (duration_sec) qaytaradi."""
    name = "active_window"

    def __init__(self):
        self._cur = None
        self._since = time.time()

    def poll(self) -> list[dict]:
        app, title = _pick_app()
        if self._cur is None:
            self._cur = (app, title)
            self._since = time.time()
            return []
        if (app, title) == self._cur:
            return []
        prev_app, prev_title = self._cur
        duration = int(time.time() - self._since)
        self._cur = (app, title)
        self._since = time.time()
        return [{
            "type": "active_window", "severity": "info",
            "app": prev_app, "title": prev_title,
            "occurred_at": now_iso(),
            "details": {"duration_sec": duration, "source": "mock"},
        }]


class MockKeyboard(Collector):
    """Vaqti-vaqti bilan soxta terilgan matnni qaytaradi."""
    name = "keyboard"
    _SAMPLES = [
        "assalomu alaykum hisobotni yubordim",
        "narxlarni tekshirib ko'ring",
        "ertaga yig'ilish soat 10 da",
        "shartnoma tayyor rahmat",
    ]

    def __init__(self):
        self._next = time.time() + random.randint(8, 15)

    def poll(self) -> list[dict]:
        if time.time() < self._next:
            return []
        self._next = time.time() + random.randint(8, 15)
        app, title = _pick_app()
        return [{
            "type": "keyboard", "severity": "info",
            "app": app, "title": title,
            "text": random.choice(self._SAMPLES),
            "occurred_at": now_iso(),
            "details": {"source": "mock"},
        }]


class MockUsb(Collector):
    """Vaqti-vaqti bilan USB ulanish/uzilish hodisasini qaytaradi."""
    name = "usb"
    _DEVICES = [("E:", "Kingston 32GB"), ("F:", "SanDisk 64GB"), ("G:", "Transcend 16GB")]

    def __init__(self):
        self._next = time.time() + random.randint(12, 20)
        self._connected = None

    def poll(self) -> list[dict]:
        if time.time() < self._next:
            return []
        self._next = time.time() + random.randint(12, 20)
        if self._connected is None:
            drive, label = random.choice(self._DEVICES)
            self._connected = (drive, label)
            return [{
                "type": "usb", "channel": "usb", "severity": "warn",
                "title": f"USB disk ulandi: {drive} ({label})",
                "occurred_at": now_iso(),
                "details": {"action": "connected", "drive": drive, "label": label, "source": "mock"},
            }]
        drive, label = self._connected
        self._connected = None
        return [{
            "type": "usb", "channel": "usb", "severity": "info",
            "title": f"USB disk uzildi: {drive} ({label})",
            "occurred_at": now_iso(),
            "details": {"action": "disconnected", "drive": drive, "label": label, "source": "mock"},
        }]


class MockPrinter(Collector):
    """Vaqti-vaqti bilan soxta chop etish hodisasini qaytaradi."""
    name = "printer"
    _DOCS = [("hisobot.docx", 12), ("shartnoma.pdf", 4), ("hujjat.xlsx", 2)]

    def __init__(self):
        self._next = time.time() + random.randint(15, 25)

    def poll(self) -> list[dict]:
        if time.time() < self._next:
            return []
        self._next = time.time() + random.randint(15, 25)
        doc, pages = random.choice(self._DOCS)
        return [{
            "type": "print", "channel": "print", "severity": "info",
            "title": f"Hujjat chop etildi: {doc} ({pages} bet)",
            "occurred_at": now_iso(),
            "details": {"document": doc, "pages": pages, "printer": "HP LaserJet", "source": "mock"},
        }]


class MockSoftware(Collector):
    """Bir marta (biroz kechikib) soxta "yangi dastur o'rnatildi" hodisasini qaytaradi."""
    name = "software"

    def __init__(self):
        self._next = time.time() + random.randint(20, 30)
        self._done = False

    def poll(self) -> list[dict]:
        if self._done or time.time() < self._next:
            return []
        self._done = True
        return [{
            "type": "software", "severity": "warn",
            "title": "Yangi dastur o'rnatildi: AnyDesk 7.1",
            "occurred_at": now_iso(),
            "details": {"action": "installed", "name": "AnyDesk", "version": "7.1", "source": "mock"},
        }]


def _ooxml(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return b.getvalue()


_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _docx(paras: list[str]) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras)
    return _ooxml({"[Content_Types].xml": "<Types/>", "word/document.xml": f"<w:document {_W}><w:body>{body}</w:body></w:document>"})


def _xlsx(cells: list[str]) -> bytes:
    sst = "".join(f"<si><t>{c}</t></si>" for c in cells)
    return _ooxml({"[Content_Types].xml": "<Types/>", "xl/workbook.xml": "<workbook/>", "xl/sharedStrings.xml": f"<sst>{sst}</sst>",
                   "xl/worksheets/sheet1.xml": "<worksheet><sheetData/></worksheet>"})


# Ofis hujjatlari (demo): ichidagi matn serverda o'qilib DLP'dan o'tadi
_DOCS = [
    ("PAga xatga 2-ilovasi.docx", "telegram", _docx(["PAga xatga 2-ilovasi", "Maxfiy: Rais buyrug'i loyihasi", "Javobgar: Karimov A., pasport AA1234567"])),
    ("Korrupsiyaviy xavf xaritasi 2027.xlsx", "telegram", _xlsx(["Korrupsiyaviy xavf xaritasi 2027", "Pora xavfi: yuqori", "karta 8600 1234 5678 9012"])),
    ("Buyruq loyihasi 2027.docx", "usb", _docx(["BUYRUQ loyihasi", "Shartnoma summasi 450 mln so'm", "tarqatish taqiqlanadi"])),
]
_DOC_MIME = {".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
             ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


class MockFiles(FileProvider):
    """Vaqti-vaqti bilan soxta "ushlangan fayl" (matnli hujjat) qaytaradi."""
    name = "files"
    _FILES = [
        ("maxfiy_hisobot.txt", "usb",
         "MAXFIY\nQ3 moliyaviy hisobot\nDaromad: 1 250 000 000 so'm\nXarajat: 980 000 000 so'm"),
        ("buyruq_loyihasi.txt", "telegram",
         "BUYRUQ LOYIHASI\n1. Xodimlar ro'yxatini yangilash\n2. Hisobotni 25-sanagacha topshirish"),
        ("mijozlar.csv", "telegram",
         "ism,telefon,shahar\nAli,+99890xxxxxxx,Toshkent\nVali,+99891xxxxxxx,Samarqand"),
        ("shartnoma_qoralama.txt", "email",
         "SHARTNOMA LOYIHASI\nTomonlar: A korxonasi va B MChJ\nSumma: kelishilган holda"),
    ]

    def __init__(self, interval_sec: int = 30):
        self.interval_sec = interval_sec
        self._next = time.time() + interval_sec

    def capture(self):
        if time.time() < self._next:
            return None
        self._next = time.time() + self.interval_sec
        if random.random() < 0.5:                       # yarmi — ofis hujjati
            name, channel, data = random.choice(_DOCS)
            mime = _DOC_MIME[name[name.rfind("."):]]
        else:
            name, channel, body = random.choice(self._FILES)
            data, mime = body.encode("utf-8"), "text/plain"
        folders = ["C:/Users/user/Downloads", "C:/Users/user/Documents", "D:/ish"]
        source_path = f"{random.choice(folders)}/{name}"
        return {
            "data": data, "filename": name, "mime": mime,
            "channel": channel, "source_path": source_path,
            "source_url": "https://example.uz/files/" + name,
            "context_app": "Telegram.exe" if channel == "telegram" else "chrome.exe",
            "context_title": f"{random.choice(_TG_CHATS)} — Telegram" if channel == "telegram" else "Namuna sahifa",
        }


class MockClipboardFiles(FileProvider):
    """Vaqti-vaqti bilan soxta "clipboard orqali nusxalangan fayl" qaytaradi.

    Haqiqiy variantда (Windows) foydalanuvchi faylni Ctrl+C qilib Telegram/pochtaga
    Ctrl+V qilsa ushlanadi. Bu yerда demo uchun soxta namuna.
    """
    name = "clipboard_files"
    _FILES = [
        ("maxfiy_eslatma.txt",
         "MAXFIY\nKlaviatura paroli: Admin#2026\nKarta: 4111 1111 1111 1111"),
        ("xodimlar.csv",
         "ism,lavozim,maosh\nAli,bosh mutaxassis,12000000\nVali,auditor,9000000"),
    ]

    def __init__(self, interval_sec: int = 40):
        self.interval_sec = interval_sec
        self._next = time.time() + interval_sec

    def capture(self):
        if time.time() < self._next:
            return None
        self._next = time.time() + self.interval_sec
        name, body = random.choice(self._FILES)
        app, title = _pick_app()
        return {
            "data": body.encode("utf-8"), "filename": name, "mime": "text/plain",
            "channel": "clipboard", "source_path": f"C:/Users/user/Documents/{name}",
            "source_url": "", "context_app": app, "context_title": title,
        }


class MockClipboard(Collector):
    """Vaqti-vaqti bilan soxta clipboard (nusxa olingan matn) qaytaradi."""
    name = "clipboard"
    _SAMPLES = [
        "4111 1111 1111 1111",
        "parol: Qwerty123!",
        "mijoz ro'yxati: Ali, Vali, Hasan",
        "https://docs.google.com/spreadsheets/maxfiy",
    ]

    def __init__(self):
        self._next = time.time() + random.randint(14, 22)

    def poll(self) -> list[dict]:
        if time.time() < self._next:
            return []
        self._next = time.time() + random.randint(14, 22)
        app, _ = _pick_app()
        return [{
            "type": "clipboard", "channel": "clipboard", "severity": "info",
            "app": app, "text": random.choice(self._SAMPLES),
            "occurred_at": now_iso(), "details": {"source": "mock"},
        }]


class MockFileMonitor(Collector):
    """Vaqti-vaqti bilan soxta fayl harakati (yaratildi/o'zgardi/o'chdi) qaytaradi."""
    name = "file_monitor"
    _ACTS = [
        ("created", "yaratildi"), ("modified", "o'zgartirildi"),
        ("deleted", "o'chirildi"), ("moved", "ko'chirildi"),
    ]
    _FILES = ["hisobot.xlsx", "shartnoma.docx", "rasm.png", "mijozlar.csv", "backup.zip"]

    def __init__(self):
        self._next = time.time() + random.randint(10, 18)

    def poll(self) -> list[dict]:
        if time.time() < self._next:
            return []
        self._next = time.time() + random.randint(10, 18)
        action, uz = random.choice(self._ACTS)
        fname = random.choice(self._FILES)
        sev = "warn" if action in ("deleted", "moved") else "info"
        return [{
            "type": "file_monitor", "channel": "file", "severity": sev,
            "title": f"Fayl {uz}: {fname}",
            "occurred_at": now_iso(),
            "details": {"action": action, "path": f"C:/Users/user/Documents/{fname}", "source": "mock"},
        }]


class MockWeb(Collector):
    """Vaqti-vaqti bilan soxta tashrif buyurilgan sayt qaytaradi."""
    name = "web"
    _SITES = ["youtube.com", "facebook.com", "gmail.com", "telegram.org", "github.com", "olx.uz"]

    def __init__(self):
        self._next = time.time() + random.randint(7, 13)

    def poll(self) -> list[dict]:
        if time.time() < self._next:
            return []
        self._next = time.time() + random.randint(7, 13)
        site = random.choice(self._SITES)
        return [{
            "type": "web", "channel": "web", "severity": "info",
            "app": "chrome.exe", "title": site,
            "occurred_at": now_iso(),
            "details": {"url": f"https://{site}/", "duration_sec": random.randint(20, 600), "source": "mock"},
        }]


class MockTelegram(Collector):
    """Soxta Telegram yozishmasi (demo)."""
    name = "telegram"
    _IN = ["shartnoma faylini yubor", "pora masalasi hal bo'ldi", "ertaga uchrashamiz", "hisobotni tashla",
           "Assalomu alaykum, hujjat tayyormi?", "rahbariyat kutyapti", "soat 3 da yig'ilish", "ok, qabul qildim"]
    _OUT = ["hozir yuboraman", "tayyor, tekshirib ko'ring", "ertaga beraman", "maxfiy, hech kimga bermang",
            "rahmat", "fayl biriktirildi", "karta raqami 8600 1234 5678 9012"]

    def __init__(self):
        self._next = time.time() + random.randint(16, 24)

    def poll(self) -> list[dict]:
        if time.time() < self._next:
            return []
        self._next = time.time() + random.randint(16, 24)
        chat = random.choice(_TG_CHATS)
        direction = "in" if random.random() < 0.6 else "out"
        return [{
            "type": "telegram", "channel": "telegram", "severity": "info",
            "app": "Telegram.exe", "title": chat, "text": random.choice(self._OUT if direction == "out" else self._IN),
            "occurred_at": now_iso(), "details": {"chat": chat, "direction": direction, "source": "mock"},
        }]


class MockEmail(Collector):
    """Soxta e-mail (demo)."""
    name = "email"
    _MSGS = ["Mavzu: To'lov hujjatlari", "Mavzu: Maxfiy shartnoma", "Mavzu: Oylik hisobot"]

    def __init__(self):
        self._next = time.time() + random.randint(18, 26)

    def poll(self) -> list[dict]:
        if time.time() < self._next:
            return []
        self._next = time.time() + random.randint(18, 26)
        return [{
            "type": "email", "channel": "email", "severity": "info",
            "app": "OUTLOOK.EXE", "text": random.choice(self._MSGS),
            "occurred_at": now_iso(), "details": {"source": "mock"},
        }]
