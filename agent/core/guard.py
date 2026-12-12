"""Agent yaxlitligi: bitta nusxa (mutex) va "kutilmagan to'xtash" izini qoldirish.

- Bitta nusxa: avtomatik qayta ishga tushiruvchi (Task Scheduler, har daqiqa) agent ishlab turganda
  ikkinchi nusxani ochmasligi uchun.
- Iz: agent ishlayotganda holat faylini (.running) yangilab turadi. Keyingi ishga tushishda fayl qolgan
  bo'lsa — oldingi nusxa toza yopilmagan:
    * fayl kompyuter yoqilishidan OLDIN yangilangan  -> kompyuter o'chirilgan/qayta yoqilgan (info)
    * fayl kompyuter yoqilgandan KEYIN yangilangan   -> agent jarayoni to'xtatilgan (warn — tamper)
  Bu serverga hodisa sifatida yuboriladi (panelda "Agent holati").
"""
import json
import logging
import os
import sys
import time

from collectors.base import now_iso

log = logging.getLogger("agent.guard")

_MUTEX = None


def single_instance(name: str = "Local\\HP-DLP-Agent", wait_sec: float = 0) -> bool:
    """True — bu yagona nusxa. wait_sec — eski nusxa yopilishini kutish (yangilanishdan keyin). Windows bo'lmasa True."""
    global _MUTEX
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        deadline = time.time() + wait_sec
        while True:
            _MUTEX = k32.CreateMutexW(None, False, name)
            if k32.GetLastError() != 183:            # ERROR_ALREADY_EXISTS emas
                return True
            k32.CloseHandle(_MUTEX)
            _MUTEX = None
            if time.time() >= deadline:
                return False
            time.sleep(0.5)
    except Exception:  # noqa: BLE001
        return True


class RunMarker:
    def __init__(self, state_dir: str):
        self.path = os.path.join(state_dir, ".running")
        self._last = 0.0

    def previous_unclean_stop(self) -> dict | None:
        """Oldingi ishga tushishdan qolgan iz -> hodisa (yoki None)."""
        if not os.path.exists(self.path):
            return None
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:  # noqa: BLE001
            data = {}
        last_alive = data.get("t") or os.path.getmtime(self.path)
        boot = _boot_time()
        stopped_at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last_alive))
        if boot and last_alive < boot:
            return {"type": "agent", "severity": "info", "app": "hp-dlp-agent",
                    "title": "Kompyuter o'chirilgan yoki qayta yoqilgan edi",
                    "occurred_at": now_iso(),
                    "details": {"action": "reboot", "last_alive": stopped_at, "pid": data.get("pid")}}
        gap = int(time.time() - last_alive)
        return {"type": "agent", "severity": "warn", "app": "hp-dlp-agent",
                "title": f"Agent kutilmaganda to'xtatilgan edi (~{gap} s ishlamadi)",
                "occurred_at": now_iso(),
                "details": {"action": "killed", "last_alive": stopped_at, "gap_sec": gap, "pid": data.get("pid")}}

    def touch(self, force: bool = False):
        now = time.time()
        if not force and now - self._last < 20:
            return
        self._last = now
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"t": now, "pid": os.getpid()}, f)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def clear(self):
        """Toza yopilish (yangilanish uchun qayta ishga tushish va h.k.)."""
        try:
            os.remove(self.path)
        except OSError:
            pass


def _boot_time() -> float | None:
    try:
        import psutil
        return psutil.boot_time()
    except Exception:  # noqa: BLE001
        return None
