"""Windows'ga xos kolektorlar. Faqat Windows'da import qilinadi.

Bosqich 1: faol oyna (+ davomiylik), klaviatura, USB disk, printer, o'rnatilgan dastur.
Keyingi bosqichlarda: clipboard, fayl monitoringi, veb, e-mail, telegram va h.k.
"""
import logging
import string
import threading
import time

from .base import Collector, FileProvider, now_iso

log = logging.getLogger("agent.windows")


def _foreground():
    """Joriy faol oyna uchun (app_nomi, sarlavha) qaytaradi."""
    try:
        import win32gui
        import win32process
        import psutil
        hwnd = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd)
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        app = ""
        try:
            app = psutil.Process(pid).name()
        except Exception:  # noqa: BLE001
            pass
        return app, title
    except Exception as e:  # noqa: BLE001
        log.debug("foreground o'qilmadi: %s", e)
        return "", ""


# Fayl tanlash/yuklash oynasi sarlavhasidagi kalit so'zlar (rus/ingliz/o'zbek)
_DIALOG_KEYWORDS = (
    "открыт", "выбер", "загруз", "выгруз", "отправ",
    "open", "upload", "attach", "choose file", "select file", "file upload",
    "ochish", "tanla", "yuklash", "yubor",
)


def file_dialog_title() -> str | None:
    """Agar faol oyna 'fayl tanlash/yuklash' muloqot oynasi bo'lsa, uning sarlavhasini qaytaradi.

    Brauzer/Telegram/pochta orqali fayl biriktirganда ochiladigan oynани aniqlaydi —
    o'sha paytда skrinshot olsak, qaysi fayl tanlanayotgani ko'rinadi.
    """
    try:
        import win32gui
        hwnd = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd) or ""
        low = title.lower()
        if any(k in low for k in _DIALOG_KEYWORDS):
            return title
        return None
    except Exception:  # noqa: BLE001
        return None


def idle_seconds() -> float:
    """Foydalanuvchi oxirgi marta klaviatura/sichqoncha ishlatganidан beri o'tган sekund."""
    try:
        import ctypes

        class _LII(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

        lii = _LII()
        lii.cbSize = ctypes.sizeof(_LII)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return max(0.0, (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) / 1000.0)
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def user_folders(names=("Desktop", "Documents", "Downloads", "Pictures", "Videos")) -> list[str]:
    """Foydalanuvchi papkalarining HAQIQIY manzili (SHGetKnownFolderPath).

    Korxonada papkalar ko'pincha boshqa joyga yo'naltirilgan bo'ladi (OneDrive, tarmoq diskidagi profil,
    Parallels/VM umumiy papkalari) — `~/Desktop` emas. Ikkalasi ham (agar farq qilsa) qaytariladi.
    """
    import ctypes
    import os
    import uuid
    ids = {"Desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "Documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
           "Downloads": "374DE290-123F-4565-9164-39C4925E467B", "Pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
           "Videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC"}

    class GUID(ctypes.Structure):
        _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16), ("d4", ctypes.c_ubyte * 8)]

    out: list[str] = []
    home = os.path.expanduser("~")
    for n in names:
        cands = [os.path.join(home, n)]
        try:
            u = uuid.UUID(ids[n])
            g = GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))
            p = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
                cands.insert(0, p.value)
                ctypes.windll.ole32.CoTaskMemFree(p)
        except Exception:  # noqa: BLE001
            pass
        for c in cands:
            if c and os.path.isdir(c) and os.path.normcase(os.path.realpath(c)) not in {
                    os.path.normcase(os.path.realpath(x)) for x in out}:
                out.append(c)
    return out


def _is_remote(path: str) -> bool:
    """Tarmoq/umumiy papka (UNC, yo'naltirilgan) — u yerda native kuzatuv ishonchsiz."""
    import os
    try:
        real = os.path.realpath(path)
    except OSError:
        real = path
    if real.startswith("\\\\"):
        return True
    try:
        import win32file
        return win32file.GetDriveType(os.path.splitdrive(real)[0] + "\\") == win32file.DRIVE_REMOTE
    except Exception:  # noqa: BLE001
        return False


def schedule_watch(path: str, handler, native, polling_holder: list) -> str:
    """Papkani kuzatuvga qo'shadi: avval native (ReadDirectoryChangesW — tarmoq/SMB papkalarida ham ishlaydi,
    darhol); bo'lmasa — polling (sekin: butun papka daraxtini qayta o'qiydi)."""
    try:
        native.schedule(handler, path, recursive=True)
        return "native" + ("/tarmoq" if _is_remote(path) else "")
    except Exception as e:  # noqa: BLE001
        log.debug("native kuzatuv bo'lmadi %s: %s", path, e)
    from watchdog.observers.polling import PollingObserver
    if not polling_holder:
        po = PollingObserver(timeout=5)
        po.daemon = True
        polling_holder.append(po)
    polling_holder[0].schedule(handler, path, recursive=True)
    return "polling"


class WindowsActiveWindow(Collector):
    """Faol oynада sarflangan FAOL (ishlangan) vaqtни qaytaradi — idle (harakatsiz) vaqt hisobga olinmaydi."""
    name = "active_window"
    IDLE_SEC = 120  # 2 daqiqa harakatsizlik = "ish qilinmayapti"

    def __init__(self):
        self._cur = None
        self._active = 0.0      # joriy oynада yig'ilган faol vaqt
        self._last = time.time()

    def poll(self) -> list[dict]:
        app, title = _foreground()
        now = time.time()
        delta = now - self._last
        self._last = now
        # Faqat foydalanuvchi faol bo'lганда vaqt yig'iladi (idle emas)
        if self._cur is not None and idle_seconds() < self.IDLE_SEC:
            self._active += delta

        if not title:
            return []
        key = (app, title)
        if self._cur is None:
            self._cur, self._active = key, 0.0
            return []
        if key == self._cur:
            return []
        prev_app, prev_title = self._cur
        duration = int(self._active)
        self._cur, self._active = key, 0.0
        if duration < 1:
            return []
        return [{
            "type": "active_window", "severity": "info",
            "app": prev_app, "title": prev_title,
            "occurred_at": now_iso(),
            "details": {"duration_sec": duration},
        }]


# Kirish/tasdiqlash maydonlari: SMS/login kodi, 2FA, PIN, karta CVV, Telegram'ga kirish telefoni.
# Ular IsPassword emas, lekin yozib olinmasligi kerak (xodim akkauntiga kirish ma'lumoti).
_SENSITIVE_FIELD = None


def _sensitive_field(el) -> bool:
    global _SENSITIVE_FIELD
    if _SENSITIVE_FIELD is None:
        import re
        _SENSITIVE_FIELD = re.compile(
            r"(sign-in-(code|password|phone)|auth-?code|otp|one[- ]?time|verification|verify|"
            r"sms|2fa|two[- ]?(step|factor)|\bpin\b|cvv|cvc|security code|"
            r"код|пароль|parol|tasdiqlash)", re.IGNORECASE)
    try:
        hay = " ".join(filter(None, [el.AutomationId, el.Name, el.ClassName]))
    except Exception:  # noqa: BLE001
        return False
    return bool(hay and _SENSITIVE_FIELD.search(hay))


class WindowsKeyboard(Collector):
    """Terilgan matnni to'playdi va BUTUN GAP sifatida yuboradi — HAR BIR OYNA/CHAT uchun alohida.

    Har tugma bosilganda o'sha paytdagi faol oyna (dastur + sarlavha, Telegram'da sarlavha = chat)
    aniqlanadi: Word'da yozib, Telegram'ga o'tib yozilsa — ikki alohida hodisa (Word / Telegram chati).
    Matn quyidagi hollarda yuboriladi (bo'laklanmaydi):
      - Enter bosilganda (chatda xabar yuborildi),
      - yozishdan to'xtaganda (idle, ~5s),
      - boshqa oyna/chatga o'tib yozilganda (oldingi bo'lak yakunlanadi),
      - bo'lak juda kattalashganda.
    Backspace hisobga olinadi; boshqaruv belgilari (Ctrl+C/V) o'tkazib yuboriladi.

    Maxfiylik: PAROL va kirish-kod maydonlarida terilgan belgilar YOZILMAYDI —
    fon oqimi har 250 ms da fokusdagi maydonni tekshiradi.
    """
    name = "keyboard"

    def __init__(self, idle_sec: float = 5.0, max_chars: int = 500):
        self.idle_sec = idle_sec
        self.max_chars = max_chars
        self._segs: list[dict] = []        # [{"ctx": (hwnd, title), "app", "title", "buf": [], "done": bool}]
        self._lock = threading.Lock()
        self._last_key = time.time()
        self._flush_pending = False        # Enter / parol maydoni -> joriy bo'lak yakunlanadi
        self._in_password = False
        self._apps: dict[int, str] = {}    # hwnd -> dastur nomi (kesh, tugma ishlovchisi tez bo'lishi uchun)
        self._start_password_watch()
        self._start_listener()

    # --- qaysi oynada yozilmoqda ---
    def _context(self):
        try:
            import win32gui
            import win32process
            hwnd = win32gui.GetForegroundWindow()
            title = win32gui.GetWindowText(hwnd) or ""
            app = self._apps.get(hwnd)
            if app is None:
                try:
                    import os
                    import psutil
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    # agentning o'z oynasi (bloklash ekrani — ochish kodi) yozilmaydi
                    app = "__self__" if pid == os.getpid() else psutil.Process(pid).name()
                except Exception:  # noqa: BLE001
                    app = ""
                if len(self._apps) > 500:
                    self._apps.clear()
                self._apps[hwnd] = app
            return hwnd, title, app
        except Exception:  # noqa: BLE001
            return 0, "", ""

    def _current_seg(self):
        """Joriy oyna/chat uchun bo'lak (kerak bo'lsa yangisini ochadi). Lock ichida chaqiriladi.

        Bo'lak kaliti — OYNA (hwnd). Sarlavha faqat messenjerlarda hisobga olinadi (sarlavha = chat nomi):
        oddiy dasturlarda sarlavha yozish paytida o'zgaradi (Windows 11 Notepad sarlavhasida matnning o'zi,
        Word'da "saqlanmagan" belgisi) — bu yangi bo'lak EMAS."""
        hwnd, title, app = self._context()
        messenger = any(p in (app or "").lower() for p in _TG_PROCS)
        ctx = (hwnd, title) if messenger else (hwnd, None)
        if self._segs and not self._segs[-1]["done"] and self._segs[-1]["ctx"] == ctx:
            if not messenger and title:
                self._segs[-1]["title"] = title      # oxirgi sarlavha (hujjat nomi saqlangandan keyin)
            return self._segs[-1]
        if self._segs and not self._segs[-1]["buf"]:
            self._segs.pop()                       # bo'sh bo'lakni almashtiramiz
        elif self._segs:
            self._segs[-1]["done"] = True          # oyna almashdi -> oldingi bo'lak tayyor
        seg = {"ctx": ctx, "app": app, "title": title, "buf": [], "done": False, "t": now_iso()}
        self._segs.append(seg)
        return seg

    def _start_password_watch(self):
        """Fokusdagi element parol/kirish-kod maydonimi — fon oqimida (UIA COM shu oqimda ishga tushiriladi)."""
        def loop():
            try:
                import uiautomation as auto
            except ImportError:
                return
            try:
                with auto.UIAutomationInitializerInThread():
                    while True:
                        try:
                            el = auto.GetFocusedControl()
                            pw = bool(el and (el.GetPropertyValue(auto.PropertyId.IsPasswordProperty)
                                              or _sensitive_field(el)))
                        except Exception:  # noqa: BLE001
                            pw = False
                        if pw and not self._in_password:
                            with self._lock:
                                self._flush_pending = True   # parolgacha yozilgan matn alohida yuborilsin
                        self._in_password = pw
                        time.sleep(0.25)
            except Exception as e:  # noqa: BLE001
                log.warning("Parol maydoni kuzatuvi ishlamadi: %s", e)
        threading.Thread(target=loop, daemon=True, name="pw-watch").start()

    def _handle_key(self, kind: str, char: str = ""):
        """Bitta tugma: kind = char | enter | backspace. Parol maydonida hech narsa yozilmaydi."""
        if self._in_password:
            return
        with self._lock:
            self._last_key = time.time()
            if self._context()[2] == "__self__":
                return
            if self._flush_pending:
                if self._segs:
                    self._segs[-1]["done"] = True
                self._flush_pending = False   # bo'lak bo'lmasa ham tozalanadi (keyingi harfni ajratmasin)
            if kind == "enter":
                if self._segs:
                    self._segs[-1]["done"] = True   # xabar yuborildi -> bo'lak tayyor
                return
            seg = self._current_seg()
            if kind == "backspace":
                if seg["buf"]:
                    seg["buf"].pop()
            else:
                seg["buf"].append(char)
            if len(seg["buf"]) >= self.max_chars:
                seg["done"] = True

    def _start_listener(self):
        try:
            from pynput import keyboard
        except ImportError as e:
            log.error("pynput yo'q — klaviatura ishlamaydi: %s", e)
            return

        def on_press(key):
            try:
                from pynput import keyboard as kb
                if key == kb.Key.enter:
                    self._handle_key("enter")
                elif key == kb.Key.space:
                    self._handle_key("char", " ")
                elif key == kb.Key.backspace:
                    self._handle_key("backspace")
                elif hasattr(key, "char") and key.char is not None and key.char.isprintable():
                    self._handle_key("char", key.char)
            except Exception:  # noqa: BLE001
                pass

        listener = keyboard.Listener(on_press=on_press)
        listener.daemon = True
        listener.start()
        log.info("Klaviatura tinglovchisi ishga tushdi")

    def poll(self) -> list[dict]:
        now = time.time()
        out = []
        with self._lock:
            if self._flush_pending and self._segs:
                self._segs[-1]["done"] = True
                self._flush_pending = False
            if self._segs and (now - self._last_key) >= self.idle_sec:
                self._segs[-1]["done"] = True
            ready = [s for s in self._segs if s["done"]]
            self._segs = [s for s in self._segs if not s["done"]]
        for s in ready:
            text = "".join(s["buf"]).strip()
            if text:
                out.append({
                    "type": "keyboard", "severity": "info",
                    "app": s["app"], "title": s["title"], "text": text,
                    "occurred_at": s["t"], "details": {},   # yozish BOSHLANGAN vaqt (tartib to'g'ri bo'lsin)
                })
        return out


class WindowsUsb(Collector):
    """Olinadigan (removable) disklarning ulanishi/uzilishini kuzatadi."""
    name = "usb"

    def __init__(self):
        self._known = self._scan()

    def _scan(self) -> dict[str, str]:
        drives: dict[str, str] = {}
        try:
            import win32file
            import win32api
            for letter in string.ascii_uppercase:
                root = f"{letter}:\\"
                try:
                    if win32file.GetDriveType(root) == win32file.DRIVE_REMOVABLE:
                        label = ""
                        try:
                            label = win32api.GetVolumeInformation(root)[0]
                        except Exception:  # noqa: BLE001
                            pass
                        drives[f"{letter}:"] = label or "USB disk"
                except Exception:  # noqa: BLE001
                    continue
        except ImportError as e:
            log.error("win32 yo'q — USB kuzatuvi ishlamaydi: %s", e)
        return drives

    def poll(self) -> list[dict]:
        current = self._scan()
        events: list[dict] = []
        for drive, label in current.items():
            if drive not in self._known:
                events.append({
                    "type": "usb", "channel": "usb", "severity": "warn",
                    "title": f"USB disk ulandi: {drive} ({label})",
                    "occurred_at": now_iso(),
                    "details": {"action": "connected", "drive": drive, "label": label},
                })
        for drive, label in self._known.items():
            if drive not in current:
                events.append({
                    "type": "usb", "channel": "usb", "severity": "info",
                    "title": f"USB disk uzildi: {drive} ({label})",
                    "occurred_at": now_iso(),
                    "details": {"action": "disconnected", "drive": drive, "label": label},
                })
        self._known = current
        return events


class WindowsPrinter(Collector):
    """Printer qo'shilishi/olib tashlanishini kuzatadi.

    Eslatma: chop etilgan hujjat mazmunini olish (spooler monitoringi) keyingi bosqichда.
    """
    name = "printer"

    def __init__(self):
        self._known = self._scan()

    def _scan(self) -> set[str]:
        try:
            import win32print
            flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
            return {p[2] for p in win32print.EnumPrinters(flags)}
        except Exception as e:  # noqa: BLE001
            log.debug("printerlar o'qilmadi: %s", e)
            return set()

    def poll(self) -> list[dict]:
        current = self._scan()
        events: list[dict] = []
        for name in current - self._known:
            events.append({
                "type": "printer", "channel": "print", "severity": "info",
                "title": f"Printer qo'shildi: {name}",
                "occurred_at": now_iso(), "details": {"action": "added", "printer": name},
            })
        for name in self._known - current:
            events.append({
                "type": "printer", "channel": "print", "severity": "info",
                "title": f"Printer olib tashlandi: {name}",
                "occurred_at": now_iso(), "details": {"action": "removed", "printer": name},
            })
        self._known = current
        return events


class WindowsSoftware(Collector):
    """O'rnatilgan dasturlar ro'yxatini registrdan o'qiydi va o'zgarishni (o'rnatish/o'chirish) qaytaradi.

    Birinchi ishga tushishda bazaviy ro'yxat eslab qolinadi, hodisa yuborilmaydi.
    Keyin faqat farqlar yuboriladi.
    """
    name = "software"

    def __init__(self, interval_sec: int = 300):
        self.interval_sec = interval_sec
        self._last_check = 0.0
        self._known = self._scan()  # bazaviy ro'yxat

    def _scan(self) -> dict[str, str]:
        apps: dict[str, str] = {}
        try:
            import winreg
        except ImportError:
            return apps
        roots = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]
        for hive, path in roots:
            try:
                key = winreg.OpenKey(hive, path)
            except OSError:
                continue
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    sub = winreg.OpenKey(key, winreg.EnumKey(key, i))
                    name = winreg.QueryValueEx(sub, "DisplayName")[0]
                    try:
                        ver = winreg.QueryValueEx(sub, "DisplayVersion")[0]
                    except OSError:
                        ver = ""
                    apps[name] = ver
                except OSError:
                    continue
        return apps

    def poll(self) -> list[dict]:
        now = time.time()
        if now - self._last_check < self.interval_sec:
            return []
        self._last_check = now
        current = self._scan()
        events: list[dict] = []
        for name, ver in current.items():
            if name not in self._known:
                events.append({
                    "type": "software", "severity": "warn",
                    "title": f"Yangi dastur o'rnatildi: {name} {ver}".strip(),
                    "occurred_at": now_iso(),
                    "details": {"action": "installed", "name": name, "version": ver},
                })
        for name in self._known:
            if name not in current:
                events.append({
                    "type": "software", "severity": "info",
                    "title": f"Dastur o'chirildi: {name}",
                    "occurred_at": now_iso(),
                    "details": {"action": "removed", "name": name},
                })
        self._known = current
        return events


class WindowsClipboard(Collector):
    """Clipboard (nusxa olingan matn) o'zgarishini kuzatadi."""
    name = "clipboard"

    def __init__(self):
        self._last = ""

    def poll(self) -> list[dict]:
        try:
            import win32clipboard
            win32clipboard.OpenClipboard()
            try:
                data = ""
                if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                    data = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT) or ""
            finally:
                win32clipboard.CloseClipboard()
        except Exception as e:  # noqa: BLE001
            log.debug("clipboard o'qilmadi: %s", e)
            return []

        data = (data or "").strip()
        if not data or data == self._last:
            return []
        self._last = data
        app, _ = _foreground()
        return [{
            "type": "clipboard", "channel": "clipboard", "severity": "info",
            "app": app, "text": data[:2000],
            "occurred_at": now_iso(), "details": {},
        }]


_TEMP_SUFFIXES = (".tmp", ".crdownload", ".partial", ".part", ".download")


class WindowsFileMonitor(Collector):
    """Foydalanuvchi papkalarida (Desktop, Documents, Downloads) fayl o'zgarishini kuzatadi.

    Dedup: bir fayl+harakat qisqa vaqtда (30s) bir marta yoziladi — yuklab olishда
    takrorlanadigan "o'zgartirildi" signallari birlashtiriladi.
    """
    name = "file_monitor"
    DEDUP_SEC = 30
    RENAME_PAIR_SEC = 2.0

    def __init__(self):
        self._buf: list[dict] = []
        self._last: dict = {}
        self._pending_del: dict = {}     # papka -> (o'chirilgan yo'l, vaqt)
        self._handler_cls = None
        self._lock = threading.Lock()
        self._start()

    def _start(self):
        try:
            import os
            from watchdog.observers import Observer
            from watchdog.events import FileSystemEventHandler
        except ImportError as e:
            log.error("watchdog yo'q — fayl monitoringi ishlamaydi: %s", e)
            return

        buf, lock, last, pend = self._buf, self._lock, self._last, self._pending_del
        dedup = self.DEDUP_SEC
        pair = self.RENAME_PAIR_SEC

        class Handler(FileSystemEventHandler):
            def _add(self, action, path, uz, sev="info", extra=None):
                name = os.path.basename(path)
                if name.startswith("~$") or name.lower().endswith(_TEMP_SUFFIXES):
                    return  # Office/brauzer vaqtinchalik fayllari — shovqin
                key = (path, action)
                now = time.time()
                with lock:
                    if last.get(key) and now - last[key] < dedup:
                        return  # yaqinda yozilган — takrorlamaymiz
                    last[key] = now
                    buf.append({
                        "type": "file_monitor", "channel": "file", "severity": sev,
                        "title": f"Fayl {uz}: {name}",
                        "occurred_at": now_iso(),
                        "details": {"action": action, "path": path, **(extra or {})},
                    })

            def on_created(self, e):
                if e.is_directory:
                    return
                # Tarmoq/umumiy papkalarda nom o'zgartirish "o'chirildi + yaratildi" bo'lib keladi —
                # shu papkada yaqinda o'chirilgan fayl bo'lsa, bu ko'chirish (nomini o'zgartirish)
                d = os.path.dirname(e.src_path)
                with lock:
                    old = pend.pop(d, None)
                if old and time.time() - old[1] <= pair:
                    self._add("moved", e.src_path, "ko'chirildi", "warn", {"from": old[0]})
                    return
                if old:
                    self._add("deleted", old[0], "o'chirildi", "warn")
                self._add("created", e.src_path, "yaratildi")

            # on_modified ATAYLAB YO'Q: fon dasturlar (indeksatsiya, sinxronizatsiya,
            # antivirus) fayllarni doim "o'zgartiradi" -> shovqin va soxta hodisalar.
            # Faqat foydalanuvchi aniq harakatlari qoladi: yaratish/o'chirish/ko'chirish.

            def on_deleted(self, e):
                if not e.is_directory:
                    # darhol yozmaymiz: ketidan "yaratildi" kelsa — bu nom o'zgartirish (poll'da yakunlanadi)
                    with lock:
                        prev = pend.get(os.path.dirname(e.src_path))
                        pend[os.path.dirname(e.src_path)] = (e.src_path, time.time())
                    if prev:
                        self._add("deleted", prev[0], "o'chirildi", "warn")

            def on_moved(self, e):
                if not e.is_directory:
                    self._add("moved", e.dest_path, "ko'chirildi", "warn", {"from": e.src_path})

        self._handler_cls = Handler

        observer = Observer()
        polling: list = []
        watched = []
        for path in user_folders(("Desktop", "Documents", "Downloads")):
            watched.append(f"{path} [{schedule_watch(path, Handler(), observer, polling)}]")
        observer.daemon = True
        observer.start()
        for po in polling:
            po.start()
        log.info("Fayl monitoringi ishga tushdi: %s", "; ".join(watched))

    def poll(self) -> list[dict]:
        # Juftsiz qolgan o'chirishlar (ketidan "yaratildi" kelmagan) — haqiqiy o'chirish
        now = time.time()
        with self._lock:
            stale = [d for d, (_, t) in self._pending_del.items() if now - t > self.RENAME_PAIR_SEC]
            stale_paths = [self._pending_del.pop(d)[0] for d in stale]
        if stale_paths and self._handler_cls:
            h = self._handler_cls()
            for path in stale_paths:
                h._add("deleted", path, "o'chirildi", "warn")
        with self._lock:
            if not self._buf:
                return []
            out = self._buf[:]
            self._buf.clear()
        return out


_BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe"}


import re as _re

# Brauzer nomi (sarlavha oxirida) — ruscha/inglizcha "profil", "yana N sahifa" bilan
_BROWSER_TAIL = _re.compile(
    r"\s*[—\-]\s*(?:Профиль\s*\d+\s*[:：]\s*)?"
    r"(Google\s*Chrome|Microsoft\s*Edge|Mozilla\s*Firefox|Opera|Brave)\s*$",
    _re.IGNORECASE,
)
# "... и еще N страниц(ы)" / "... and N more pages"
_MORE_PAGES = _re.compile(r"\s*(?:и еще|and)\s*\d+\s*(?:more pages?|страниц[аы]?|страниц)\s*$", _re.IGNORECASE)
# oxiridagi " - Поиск" / " - Search"
_SEARCH_TAIL = _re.compile(r"\s*[—\-]\s*(Поиск|Search)\s*$", _re.IGNORECASE)


def _clean_site(title: str) -> str:
    """Brauzer sarlavhasidan ortiqcha qismlarni olib tashlaydi.

    Masalan: 'masofaviyaudit.uz - Поиск и еще 3 страницы — Профиль 1: Microsoft Edge'
          -> 'masofaviyaudit.uz'
    """
    t = _re.sub(r"[‎‏‪-‮]", "", title or "").strip()
    prev = None
    # Takroriy qo'llash: dumlar ketma-ket bo'lishi mumkin
    while prev != t:
        prev = t
        t = _BROWSER_TAIL.sub("", t).strip()
        t = _MORE_PAGES.sub("", t).strip()
        t = _SEARCH_TAIL.sub("", t).strip()
    return t or (title or "").strip()


def _browser_url() -> str:
    """Faol brauzer oynasining manzil satridan TO'LIQ URLни o'qiydi (UIAutomation).

    Chrome/Edge/Firefox'да manzil satri — ValuePattern'ли Edit control. uiautomation
    kutubxonasi yo'q yoki o'qib bo'lmasa — bo'sh satr (sarlavha baribir yoziladi).
    Faqat tab almashganда chaqiriladi (tez-tez emas), shuning uchun sekinlik sezilmaydi.
    """
    try:
        import uiautomation as auto
    except ImportError:
        return ""
    try:
        import win32gui
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return ""
        win = auto.ControlFromHandle(hwnd)
        if not win:
            return ""
        edit = win.EditControl(searchDepth=12)   # manzil satri (Edge 2026: 9-qavat; Chrome ~6)
        if not edit.Exists(0.12, 0.03):
            return ""
        try:
            val = (edit.GetValuePattern().Value or "").strip()
        except Exception:  # noqa: BLE001
            return ""
        # Qidiruv matni (bo'sh yoki nuqtasiz bo'shliqли) — URL emas
        if not val or (" " in val and "." not in val):
            return ""
        # Brauzer sxemani yashirsa (http:// — "Not secure"), uni TO'QIB CHIQARMAYMIZ: https deb yozish
        # noto'g'ri dalil bo'lardi. Sxemasiz manzil o'z holicha saqlanadi.
        return val[:1000]
    except Exception as e:  # noqa: BLE001
        log.debug("URL o'qilmadi: %s", e)
        return ""


class WindowsWeb(Collector):
    """Brauzer faol oynasidan tashrif, TO'LIQ URL va unда o'tkazilgan vaqtни qayd etadi.

    Sahifa almashganда oldingi sahifада turган vaqt (duration_sec) va o'sha sahifaning
    to'liq URL'i (UIAutomation orqali manzil satriдан) yuboriladi.
    """
    name = "web"

    def __init__(self):
        self._cur = None       # (app, clean_title)
        self._cur_url = ""     # joriy tab URL'i (tab almashganда o'qiladi)
        self._since = time.time()

    def poll(self) -> list[dict]:
        app, title = _foreground()
        is_browser = app.lower() in _BROWSERS and bool(title)
        key = (app, _clean_site(title)) if is_browser else None

        if key == self._cur:
            return []

        out = []
        if self._cur is not None:
            prev_app, prev_site = self._cur
            duration = int(time.time() - self._since)
            if duration >= 2:  # juda qisqa ko'rinishlarni o'tkazib yuborish
                details = {"duration_sec": duration}
                if self._cur_url:
                    details["url"] = self._cur_url
                out.append({
                    "type": "web", "channel": "web", "severity": "info",
                    "app": prev_app, "title": prev_site,
                    "occurred_at": now_iso(), "details": details,
                })
        self._cur = key
        self._cur_url = _browser_url() if key is not None else ""   # yangi tab URL'i
        self._since = time.time()
        return out


# Telegram matnidан tashlab yuboriladigan shovqin (vaqt, umumiy tugma/holat so'zlari)
_TG_TIME = _re.compile(r"^\d{1,2}:\d{2}(\s*(AM|PM))?$", _re.IGNORECASE)
_TG_NOISE = {
    "saved messages", "online", "typing", "typing…", "typing...", "edited",
    "chat", "search", "settings", "forwarded message", "reply", "forward",
    "last seen recently", "bot", "channel", "group",
}


def _telegram_texts(hwnd, limit: int = 60) -> list[str]:
    """Telegram Desktop oynasиdан ko'rinayotган matnlarни (xabarlarни) yig'adi — UIAutomation.

    Telegram Qt'да chizilgani uchun BU BEST-EFFORT: ba'zi versiyalarда matn to'liq
    o'qiladi, ba'zilarида cheklangan. O'qib bo'lmasa — bo'sh ro'yxat (xato bermaydi).
    Daraxt kesib o'tish chegaralangan (tugun va chuqurlik bo'yicha) — sekinlashtirmaslik uchun.
    """
    try:
        import uiautomation as auto
    except ImportError:
        return []
    try:
        root = auto.ControlFromHandle(hwnd)
    except Exception:  # noqa: BLE001
        return []
    if not root:
        return []
    out: list[str] = []
    stack = [(root, 0)]
    visited = 0
    while stack and visited < 800:
        ctrl, depth = stack.pop()
        visited += 1
        try:
            name = (ctrl.Name or "").strip()
        except Exception:  # noqa: BLE001
            name = ""
        # Xabarга o'xshash matn: kamida 4 belgi va (bo'shliqли yoki uzun)
        if name and len(name) >= 4 and (" " in name or len(name) >= 10):
            low = name.lower()
            if low not in _TG_NOISE and not _TG_TIME.match(name):
                out.append(name[:2000])
                if len(out) >= limit:
                    break
        if depth < 30:
            try:
                for ch in ctrl.GetChildren():
                    stack.append((ch, depth + 1))
            except Exception:  # noqa: BLE001
                pass
    return out


_TG_PROCS = ("telegram", "ayugram", "kotatogram", "64gram", "unigram")
# Telegram'da YUBORILGAN fayllar: (ilova, chat, fayl nomi) — WindowsMessengerFiles diskdan topib yuboradi
import collections as _collections
_MESSENGER_SENT: "_collections.deque[tuple[str, str, str, float]]" = _collections.deque(maxlen=200)
_TG_UI_NOISE = {
    "block user", "add contact", "report spam", "forwarded from", "missed call", "video message",
    "voice message", "red heart", "pinned message", "search this chat", "more options",
    "return to chat list", "scroll to bottom", "write a message…", "write a message...", "message",
}


class WindowsTelegram(Collector):
    """Telegram yozishmalarini qayta tiklash (UI Automation).

    1) Telegram Air / web.telegram.org/a (Web A interfeysi) — TUZILMALI o'qish (`tg_weba`):
       har xabar o'z ID'si bilan BIR MARTA yuboriladi; yo'nalish (kiruvchi/chiquvchi), yuboruvchi,
       fayl nomi/hajmi, xabar vaqti (kun ajratgichi + soat) aniqlanadi; chatlar ro'yxati va
       interfeys yozuvlari olinmaydi.
    2) Telegram Desktop (Qt) — eski best-effort usul (ko'rinadigan matn), kuchli shovqin
       filtri va (chat, matn) bo'yicha takrorlanmaslik.
    Takrorlanmaslik kalitlari diskda saqlanadi — agent qayta ishga tushsa ham xabar qayta yuborilmaydi.
    UI daraxtini kesib o'tish ALOHIDA OQIMDA (asosiy sikl bloklanmaydi).
    """
    name = "telegram"
    SCAN_SEC = 3
    MAX_SEEN = 20000

    def __init__(self):
        import collections
        import os
        from core.config import _state_dir
        self._out = collections.deque(maxlen=2000)
        self._lock = threading.Lock()
        self._seen_path = os.path.join(_state_dir(), ".tg_seen")
        self._seen: "collections.OrderedDict[str, None]" = collections.OrderedDict()
        self._dirty = False
        self._last_save = 0.0
        self._prev_view: tuple[str, set] = ("", set())   # oldingi skan: (chat, xabar ID'lari)
        self._load_seen()
        threading.Thread(target=self._loop, daemon=True, name="telegram").start()

    # --- takrorlanmaslik ---
    def _load_seen(self):
        try:
            with open(self._seen_path, "r", encoding="utf-8") as f:
                for line in f:
                    k = line.rstrip("\n")
                    if k:
                        self._seen[k] = None
        except OSError:
            pass

    def _save_seen(self, force: bool = False):
        if not self._dirty or (not force and time.time() - self._last_save < 10):
            return
        try:
            tmp = self._seen_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write("\n".join(self._seen.keys()))
            import os
            os.replace(tmp, self._seen_path)
            self._dirty = False
            self._last_save = time.time()
        except OSError as e:
            log.debug("tg_seen saqlanmadi: %s", e)

    def _is_new(self, key: str) -> bool:
        if key in self._seen:
            return False
        self._seen[key] = None
        if len(self._seen) > self.MAX_SEEN:
            self._seen.popitem(last=False)
        self._dirty = True
        return True

    @staticmethod
    def _key(*parts: str) -> str:
        import hashlib
        return hashlib.sha1("\x1f".join(parts).encode("utf-8", "ignore")).hexdigest()[:20]

    # --- skan ---
    def _loop(self):
        try:
            import uiautomation as auto
        except ImportError:
            log.warning("uiautomation yo'q — Telegram o'qilmaydi")
            return
        with auto.UIAutomationInitializerInThread():
            while True:
                try:
                    self._scan(auto)
                except Exception as e:  # noqa: BLE001
                    log.debug("telegram skan xato: %s", e)
                self._save_seen()
                time.sleep(self.SCAN_SEC)

    def _scan(self, auto):
        import win32gui
        from .tg_weba import UiaNode, find_by_aid, parse_middle_column
        app, title = _foreground()
        low_app, low_title = app.lower(), (title or "").lower()
        is_tg_app = any(p in low_app for p in _TG_PROCS)
        is_tg_web = low_app in _BROWSERS and "telegram" in low_title
        if not (is_tg_app or is_tg_web):
            return
        hwnd = win32gui.GetForegroundWindow()
        root = auto.ControlFromHandle(hwnd)
        if not root:
            return
        node = UiaNode(root)
        middle = find_by_aid(node, "MiddleColumn")
        if middle is not None:
            chat, msgs = parse_middle_column(middle)
            self._handle_view(app, (chat or title or "").strip(), msgs)
            return
        self._prev_view = ("", set())
        if is_tg_web or find_by_aid(node, "RootWebArea") is not None:
            return   # Web interfeys, lekin chat ochilmagan (login/ro'yxat) — hech narsa yozilmaydi
        self._emit_qt(app, title, hwnd)

    def _handle_view(self, app: str, chat: str, msgs):
        """Chat almashayotganda (animatsiya ~0.3 s) sarlavha YANGI chatniki, xabarlar ro'yxati hali ESKI
        chatniki bo'lishi mumkin. Xabar noto'g'ri chatga yozilmasligi uchun faqat KETMA-KET IKKI skanerda
        bir xil chat nomi bilan ko'ringan xabarlar yuboriladi."""
        ids = {m.msg_id for m in msgs}
        prev_chat, prev_ids = self._prev_view
        self._prev_view = (chat, ids)
        if chat != prev_chat:
            return
        self._emit_weba(app, chat, [m for m in msgs if m.msg_id in prev_ids])

    def _emit_weba(self, app: str, chat: str, msgs):
        import datetime as dt
        from .tg_weba import message_datetime
        chat = (chat or "").strip() or "?"
        new = []
        for m in msgs:
            if not self._is_new(self._key("weba", chat, m.msg_id)):
                continue
            local = message_datetime(m.day, m.time)
            occurred = (local.astimezone(dt.timezone.utc).isoformat() if local else now_iso())
            text = m.text or "; ".join(f["name"] for f in m.files)
            details = {"chat": chat, "direction": m.direction, "msg_id": m.msg_id, "kind": m.kind,
                       "source": "weba"}
            if m.sender:
                details["sender"] = m.sender
            if m.forwarded_from:
                details["forwarded_from"] = m.forwarded_from
            if m.files:
                details["files"] = m.files
                # faqat YANGI yuborilgan fayl (chat tarixidagi eski fayllar diskdan qidirilmaydi)
                fresh = local is None or abs((dt.datetime.now() - local).total_seconds()) < 3600
                if m.direction == "out" and fresh:
                    for f in m.files:
                        _MESSENGER_SENT.append((app, chat, f["name"], time.time()))
            if m.day:
                details["day"] = m.day
            if m.time:
                details["time"] = m.time
            new.append({"type": "telegram", "channel": "telegram", "severity": "info",
                        "app": app, "title": chat, "text": text or f"[{m.kind}]",
                        "occurred_at": occurred, "details": details})
        if new:
            with self._lock:
                self._out.extend(new)

    def _emit_qt(self, app: str, title: str, hwnd):
        chat = _re.sub(r"\s*[—\-]\s*Telegram.*$", "", title or "", flags=_re.IGNORECASE).strip()
        chat = _re.sub(r"^\(\d+\)\s*", "", chat) or "?"
        new = []
        for msg in _telegram_texts(hwnd):
            norm = " ".join(msg.split()).lower()
            if norm in _TG_UI_NOISE or len(norm) < 2 or chat.lower() == norm:
                continue
            if not self._is_new(self._key("qt", chat, norm)):
                continue
            new.append({"type": "telegram", "channel": "telegram", "severity": "info",
                        "app": app, "title": chat, "text": msg, "occurred_at": now_iso(),
                        "details": {"chat": chat, "source": "uia"}})
        if new:
            with self._lock:
                self._out.extend(new)

    def poll(self) -> list[dict]:
        with self._lock:
            if not self._out:
                return []
            out = list(self._out)
            self._out.clear()
        return out


class WindowsMessengerFiles(FileProvider):
    """Telegram orqali YUBORILGAN faylning o'zini ushlaydi.

    Fayl 📎 orqali yuborilganda u diskdan o'qiladi — Downloads/USB kuzatuvi buni ko'rmaydi.
    Telegram kolektori chiquvchi fayl xabarini ko'rgach, fayl nomi bo'yicha diskdan qidiriladi:
      1) Windows "Recent" (fayl tanlash oynasi orqali ochilgan fayllar yorliqlari),
      2) foydalanuvchi papkalari (Desktop, Documents, Downloads, Pictures, Videos) — eng yangisi.
    """
    name = "messenger_files"
    MAX_SIZE = 20 * 1024 * 1024
    MAX_AGE_SEC = 600

    def __init__(self):
        import os
        self._dirs = user_folders()
        self._sent: dict[tuple, float] = {}   # (yo'l, hajm, mtime) -> vaqt: bir faylni qayta-qayta olmaslik
        self._recent = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Recent")
        self._pending: list[tuple[str, str, str, float, int]] = []   # (+ urinishlar soni)

    def _from_recent(self, fname: str) -> str | None:
        import os
        stem = os.path.splitext(fname)[0]
        for lnk_name in (fname + ".lnk", stem + ".lnk"):
            lnk = os.path.join(self._recent, lnk_name)
            if not os.path.exists(lnk):
                continue
            try:
                import pythoncom
                import win32com.client
                pythoncom.CoInitialize()
                target = win32com.client.Dispatch("WScript.Shell").CreateShortcut(lnk).TargetPath
                if target and os.path.basename(target).lower() == fname.lower() and os.path.isfile(target):
                    return target
            except Exception as e:  # noqa: BLE001
                log.debug("lnk o'qilmadi: %s", e)
        return None

    def _search(self, fname: str) -> str | None:
        import os
        best, best_m = None, 0.0
        low = fname.lower()
        for root_dir in self._dirs:
            budget = 4000
            for cur, dirs, files in os.walk(root_dir):
                budget -= len(files) + 1
                if budget <= 0 or cur.count(os.sep) - root_dir.count(os.sep) > 4:
                    dirs[:] = []
                for f in files:
                    if f.lower() == low:
                        p = os.path.join(cur, f)
                        try:
                            mt = os.path.getmtime(p)
                        except OSError:
                            continue
                        if mt > best_m:
                            best, best_m = p, mt
        return best

    def capture(self):
        import mimetypes
        import os
        while _MESSENGER_SENT:
            app, chat, fname, ts = _MESSENGER_SENT.popleft()
            self._pending.append((app, chat, fname, ts, 0))
        keep = []
        result = None
        for app, chat, fname, ts, tries in self._pending:
            if result is not None or time.time() - ts > self.MAX_AGE_SEC:
                if result is not None:
                    keep.append((app, chat, fname, ts, tries))
                continue
            path = self._from_recent(fname) or self._search(fname)
            if not path:
                if tries < 5:
                    keep.append((app, chat, fname, ts, tries + 1))
                else:
                    log.info("Yuborilgan fayl diskda topilmadi: %s", fname)
                continue
            try:
                st = os.stat(path)
                key = (path.lower(), st.st_size, int(st.st_mtime))
                if time.time() - self._sent.get(key, 0) < 600:
                    continue   # aynan shu fayl yaqinda olingan (chat tarixida bir necha marta ko'rindi)
                self._sent[key] = time.time()
                if os.path.getsize(path) > self.MAX_SIZE:
                    log.info("Yuborilgan fayl juda katta, olinmadi: %s", path)
                    continue
                with open(path, "rb") as fh:
                    data = fh.read()
            except OSError:
                keep.append((app, chat, fname, ts, tries + 1))
                continue
            result = {
                "data": data, "filename": fname,
                "mime": mimetypes.guess_type(fname)[0] or "application/octet-stream",
                "channel": "telegram_out", "source_path": path,
                "context_app": app, "context_title": chat,
            }
        self._pending = keep
        return result


class WindowsFiles(FileProvider):
    """Diskka tushgan (qabul qilingan/yuklab olingan) va USB'ga ko'chirilган fayllarni
    ushlab, serverga yuboradi (DLP tekshiruvi uchun).

    Kuzatiladi: foydalanuvchi papkalari (Downloads, Desktop, Documents, Pictures, Videos)
    va ULANGAN BARCHA USB disklar (yangi ulanganlari ham avtomatik qo'shiladi).

    Shunday qilib: brauzer/Telegram/pochta orqali YUKLAB OLINGAN fayllar va
    USB'ga KO'CHIRILGAN (chiqarilган) fayllar ushlanadi.
    """
    name = "files"
    MAX_SIZE = 20 * 1024 * 1024  # 20 MB
    SKIP_EXT = {".tmp", ".crdownload", ".part", ".lnk", ".ini", ".db", ".log", ".dll", ".sys"}

    def __init__(self):
        import collections
        self._queue = collections.deque(maxlen=1000)
        self._seen: dict[str, tuple] = {}
        self._lock = threading.Lock()
        self._observer = None
        self._watched_drives: set[str] = set()
        self._start()

    def _handler(self):
        from watchdog.events import FileSystemEventHandler
        import os
        queue, lock = self._queue, self._lock

        class Handler(FileSystemEventHandler):
            def _enq(self, path):
                if not path:
                    return
                if os.path.splitext(path)[1].lower() in WindowsFiles.SKIP_EXT:
                    return
                # DLP agentining o'z fayllarini (exe/msi/.new/.old) o'tkazib yuborish
                if "hp-dlp-agent" in os.path.basename(path).lower():
                    return
                with lock:
                    queue.append(path)

            def on_created(self, e):
                if not e.is_directory:
                    self._enq(e.src_path)

            def on_modified(self, e):
                if not e.is_directory:
                    self._enq(e.src_path)

            def on_moved(self, e):
                if not e.is_directory:
                    self._enq(getattr(e, "dest_path", None))

        return Handler()

    def _start(self):
        try:
            import os
            from watchdog.observers import Observer
        except ImportError as e:
            log.error("watchdog yo'q — fayl ushlash ishlamaydi: %s", e)
            return

        self._observer = Observer()
        polling: list = []
        watched = []
        for path in user_folders():
            try:
                watched.append(f"{path} [{schedule_watch(path, self._handler(), self._observer, polling)}]")
            except Exception as e:  # noqa: BLE001
                log.debug("kuzatuv qo'shilmadi %s: %s", path, e)
        self._observer.daemon = True
        self._observer.start()
        for po in polling:
            po.start()
        log.info("Fayl ushlash ishga tushdi (USB kuzatuvi ham): %s", "; ".join(watched))

        # USB disklarni dinamik kuzatish (yangi ulanganini ham)
        t = threading.Thread(target=self._watch_usb_loop, daemon=True)
        t.start()

    def _removable_drives(self) -> list[str]:
        drives = []
        try:
            import win32file
            import string
            for letter in string.ascii_uppercase:
                root = f"{letter}:\\"
                try:
                    if win32file.GetDriveType(root) == win32file.DRIVE_REMOVABLE and __import__("os").path.exists(root):
                        drives.append(root)
                except Exception:  # noqa: BLE001
                    continue
        except ImportError:
            pass
        return drives

    def _watch_usb_loop(self):
        import time as _t
        while True:
            try:
                for root in self._removable_drives():
                    if root not in self._watched_drives and self._observer is not None:
                        try:
                            self._observer.schedule(self._handler(), root, recursive=True)
                            self._watched_drives.add(root)
                            log.info("USB disk kuzatuvga olindi: %s", root)
                        except Exception:  # noqa: BLE001
                            pass
            except Exception:  # noqa: BLE001
                pass
            _t.sleep(8)

    def _channel_for(self, path: str) -> str:
        """Fayl USB diskdami yoki oddiy papkadami."""
        try:
            import win32file
            root = path[:3]  # "E:\\"
            if win32file.GetDriveType(root) == win32file.DRIVE_REMOVABLE:
                return "usb"
        except Exception:  # noqa: BLE001
            pass
        return "file"

    def _zone_url(self, path: str) -> str:
        """Brauzer yuklaган faylда Windows manba URL'ini saqlaydi (NTFS Zone.Identifier)."""
        try:
            host, ref = "", ""
            with open(path + ":Zone.Identifier", "r", encoding="utf-8", errors="ignore") as z:
                for line in z:
                    low = line.strip().lower()
                    if low.startswith("hosturl="):
                        host = line.strip().split("=", 1)[1]
                    elif low.startswith("referrerurl="):
                        ref = line.strip().split("=", 1)[1]
            return host or ref
        except OSError:
            return ""

    def capture(self):
        import os
        import mimetypes
        while True:
            with self._lock:
                if not self._queue:
                    return None
                path = self._queue.popleft()
            try:
                if not os.path.isfile(path):
                    continue
                st = os.stat(path)
                if st.st_size == 0 or st.st_size > self.MAX_SIZE:
                    continue
                sig = (st.st_size, int(st.st_mtime))
                if self._seen.get(path) == sig:
                    continue  # shu fayl shu holatда allaqachon yuborilган
                with open(path, "rb") as f:
                    data = f.read()
                self._seen[path] = sig
                name = os.path.basename(path)
                mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
                ctx_app, ctx_title = _foreground()
                return {
                    "data": data, "filename": name, "mime": mime,
                    "channel": self._channel_for(path), "source_path": path,
                    "source_url": self._zone_url(path),
                    "context_app": ctx_app, "context_title": ctx_title,
                }
            except (OSError, PermissionError):
                continue  # fayl band yoki o'chirilган — keyingisi


class WindowsClipboardFiles(FileProvider):
    """Clipboard orqali NUSXALANGAN fayl (CF_HDROP) va RASM (CF_DIB) ni ushlaydi.

    Foydalanuvchi Explorer'да faylni Ctrl+C qilib, Telegram/pochta/chat oynasiga
    Ctrl+V qilsa — WindowsFiles (papka/USB kuzatuvi) buni KO'RMAYDI, chunki fayl
    diskда yangi joyда paydo bo'lmaydi. Shu provider clipboarddagi faylni/rasmни
    o'qib, DLP tekshiruvi uchun serverga yuboradi.

    Kanal = "clipboard". Kontekst = nusxa olingan paytdagi faol oyna.
    O'zgarishni arzon aniqlash uchun GetClipboardSequenceNumber ishlatiladi.
    """
    name = "clipboard_files"
    MAX_SIZE = WindowsFiles.MAX_SIZE
    SKIP_EXT = WindowsFiles.SKIP_EXT

    def __init__(self):
        import collections
        self._queue = collections.deque(maxlen=200)
        self._last_seq = -1
        self._seen: dict[str, tuple] = {}   # fayl path -> (size, mtime)
        self._last_img_hash = ""

    def _seq(self) -> int:
        """Clipboard versiya raqami — har o'zgarishда ortadi (arzon tekshiruv)."""
        try:
            import ctypes
            return int(ctypes.windll.user32.GetClipboardSequenceNumber())
        except Exception:  # noqa: BLE001
            return -1

    def _enqueue_file(self, path: str):
        import os
        import mimetypes
        if not isinstance(path, str) or not os.path.isfile(path):
            return
        if os.path.splitext(path)[1].lower() in self.SKIP_EXT:
            return
        if "hp-dlp-agent" in os.path.basename(path).lower():
            return
        try:
            st = os.stat(path)
        except OSError:
            return
        if st.st_size == 0 or st.st_size > self.MAX_SIZE:
            return
        sig = (st.st_size, int(st.st_mtime))
        if self._seen.get(path) == sig:
            return  # shu fayl shu holatда allaqachon yuborilган
        try:
            with open(path, "rb") as f:
                data = f.read()
        except (OSError, PermissionError):
            return
        self._seen[path] = sig
        name = os.path.basename(path)
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        ctx_app, ctx_title = _foreground()
        self._queue.append({
            "data": data, "filename": name, "mime": mime,
            "channel": "clipboard", "source_path": path, "source_url": "",
            "context_app": ctx_app, "context_title": ctx_title,
        })

    def _enqueue_image(self, img):
        import io
        import time as _t
        import hashlib
        try:
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="PNG")
            data = buf.getvalue()
        except Exception as e:  # noqa: BLE001
            log.debug("clipboard rasm saqlanmadi: %s", e)
            return
        if not data or len(data) > self.MAX_SIZE:
            return
        h = hashlib.sha256(data).hexdigest()
        if h == self._last_img_hash:
            return  # xuddi shu rasm allaqachon yuborilган
        self._last_img_hash = h
        name = _t.strftime("clipboard_%Y%m%d_%H%M%S.png")
        ctx_app, ctx_title = _foreground()
        self._queue.append({
            "data": data, "filename": name, "mime": "image/png",
            "channel": "clipboard", "source_path": "(clipboard)", "source_url": "",
            "context_app": ctx_app, "context_title": ctx_title,
        })

    def _scan(self):
        """Clipboard o'zgarган bo'lsa — fayl(lar)ni yoki rasmni navbatга qo'yadi."""
        try:
            from PIL import ImageGrab
        except ImportError:
            return
        try:
            obj = ImageGrab.grabclipboard()
        except Exception as e:  # noqa: BLE001
            log.debug("clipboard grab xato: %s", e)
            return
        if isinstance(obj, list):            # CF_HDROP — nusxalangan fayllar ro'yxati
            for path in obj:
                self._enqueue_file(path)
        elif obj is not None and hasattr(obj, "save"):  # CF_DIB — rasm (PIL Image)
            self._enqueue_image(obj)

    def capture(self):
        seq = self._seq()
        if seq != self._last_seq:
            self._last_seq = seq
            try:
                self._scan()
            except Exception as e:  # noqa: BLE001
                log.debug("clipboard_files scan xato: %s", e)
        if self._queue:
            return self._queue.popleft()
        return None
