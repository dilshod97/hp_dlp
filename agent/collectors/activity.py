"""Xodim faoliyati izlari: dasturlar ishga tushirilishi/yopilishi, kompyuter qulflanishi va faolsiz davrlar.

Mantiq platformaga bog'liq emas (tizim funksiyalari konstruktorda beriladi) — Mac'da unit-test qilinadi.
"""
import time

from .base import Collector, now_iso

# Foydalanuvchi sessiyasidagi tizim/fon jarayonlari — xodim harakati emas (shovqin)
_NOISE = {
    "conhost.exe", "runtimebroker.exe", "backgroundtaskhost.exe", "dllhost.exe", "smartscreen.exe",
    "shellexperiencehost.exe", "searchhost.exe", "searchprotocolhost.exe", "searchfilterhost.exe",
    "startmenuexperiencehost.exe", "textinputhost.exe", "ctfmon.exe", "sihost.exe", "taskhostw.exe",
    "widgets.exe", "widgetservice.exe", "useroobebroker.exe", "lockapp.exe", "systemsettingsbroker.exe",
    "applicationframehost.exe", "msedgewebview2.exe", "crashpad_handler.exe", "identity_helper.exe",
    "phoneexperiencehost.exe", "securityhealthsystray.exe", "onedrive.exe", "fontdrvhost.exe",
    "hp-dlp-agent.exe", "prl_tools.exe", "prl_cc.exe", "prl_tools_service.exe", "werfault.exe",
    "audiodg.exe", "msedge_pwa_launcher.exe", "filecoauth.exe", "gamebar.exe", "secHealthUI.exe".lower(),
}
# Xavfsizlik nuqtai nazaridan muhim vositalar — "warn" (agentni to'xtatishga urinish va h.k.)
_SENSITIVE = {"taskmgr.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "regedit.exe", "mmc.exe",
              "procexp.exe", "procexp64.exe", "processhacker.exe", "wt.exe", "windowsterminal.exe"}


class ProcessActivity(Collector):
    """Dastur (ilova darajasida) ishga tushirildi / yopildi.

    Bir dasturning bir nechta jarayoni (masalan brauzer) — bitta ilova: birinchisi ochilganda "ishga tushirildi",
    oxirgisi yopilganda "yopildi" (ishlagan vaqti bilan). Birinchi skan — bazaviy holat, hodisa yo'q.
    """
    name = "process"

    def __init__(self, list_procs=None):
        self._list = list_procs or _user_processes
        self._known: dict[str, dict] | None = None     # nom -> {"since": ts, "exe": str, "pids": set}

    def poll(self) -> list[dict]:
        now = time.time()
        cur: dict[str, dict] = {}
        for p in self._list():
            name = (p.get("name") or "").lower()
            if not name or name in _NOISE:
                continue
            e = cur.setdefault(name, {"since": p.get("create_time") or now, "exe": p.get("exe") or "",
                                      "pids": set(), "title": p.get("name")})
            e["pids"].add(p.get("pid"))
            e["since"] = min(e["since"], p.get("create_time") or now)
        if self._known is None:
            self._known = cur
            return []
        out = []
        for name in cur.keys() - self._known.keys():
            c = cur[name]
            out.append({"type": "process", "severity": "warn" if name in _SENSITIVE else "info",
                        "app": c["title"], "title": f"Dastur ishga tushirildi: {c['title']}",
                        "occurred_at": now_iso(),
                        "details": {"action": "started", "exe": c["exe"], "pids": sorted(x for x in c["pids"] if x)}})
        for name in self._known.keys() - cur.keys():
            k = self._known[name]
            out.append({"type": "process", "severity": "info", "app": k["title"],
                        "title": f"Dastur yopildi: {k['title']}", "occurred_at": now_iso(),
                        "details": {"action": "stopped", "exe": k["exe"],
                                    "duration_sec": max(0, int(now - k["since"]))}})
        self._known = cur
        return out


class SessionActivity(Collector):
    """Kompyuter qulflandi / qulfdan ochildi (Win+L, kutish rejimi) va faolsiz davrlar (>= 5 daqiqa)."""
    name = "session"
    IDLE_MIN_SEC = 300

    def __init__(self, is_locked=None, idle=None, clock=time.time):
        self._is_locked = is_locked or _workstation_locked
        self._idle = idle or _idle_seconds
        self._clock = clock
        self._locked_since: float | None = None
        self._idle_since: float | None = None

    def poll(self) -> list[dict]:
        now = self._clock()
        out = []
        locked = self._is_locked()
        if locked and self._locked_since is None:
            self._locked_since = now
            out.append({"type": "session", "severity": "info", "title": "Kompyuter qulflandi",
                        "occurred_at": now_iso(), "details": {"action": "locked"}})
        elif not locked and self._locked_since is not None:
            dur = int(now - self._locked_since)
            self._locked_since = None
            out.append({"type": "session", "severity": "info", "title": f"Kompyuter qulfdan ochildi ({_fmt(dur)} qulfda)",
                        "occurred_at": now_iso(), "details": {"action": "unlocked", "locked_sec": dur}})
        if locked:
            return out          # qulf paytidagi harakatsizlik — alohida "faolsiz" emas
        idle = self._idle()
        if idle >= self.IDLE_MIN_SEC and self._idle_since is None:
            self._idle_since = now - idle
        elif idle < self.IDLE_MIN_SEC and self._idle_since is not None:
            dur = int(now - self._idle_since)
            self._idle_since = None
            out.append({"type": "session", "severity": "info", "title": f"Faolsiz davr: {_fmt(dur)}",
                        "occurred_at": now_iso(), "details": {"action": "idle", "idle_sec": dur}})
        return out


def _fmt(sec: int) -> str:
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h} soat {m} daq" if h else (f"{m} daq {s} s" if m else f"{s} s")


def _user_processes() -> list[dict]:
    """Joriy foydalanuvchining jarayonlari (boshqa foydalanuvchi/tizim jarayonlari emas)."""
    import os
    import psutil
    me = (os.environ.get("USERNAME") or "").lower()
    out = []
    for p in psutil.process_iter(["pid", "name", "exe", "create_time", "username"]):
        info = p.info
        user = (info.get("username") or "").split("\\")[-1].lower()
        if me and user != me:
            continue
        out.append(info)
    return out


def _workstation_locked() -> bool:
    """Qulflanganda (Win+L) foydalanuvchi jarayoni kirish ish stolini ocha olmaydi."""
    try:
        import ctypes
        u32 = ctypes.windll.user32
        h = u32.OpenInputDesktop(0, False, 0x0100)   # DESKTOP_SWITCHDESKTOP
        if not h:
            return True
        ok = u32.SwitchDesktop(h)                    # qulf paytida False
        u32.CloseDesktop(h)
        return not ok
    except Exception:  # noqa: BLE001
        return False


def _idle_seconds() -> float:
    from .windows import idle_seconds
    return idle_seconds()
