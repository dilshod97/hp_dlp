"""Masofadan bloklash (agent, foydalanuvchi sessiyasi): butun ekranni qoplaydigan oyna.

- Server holati (/ingest/live javobidagi "control") LiveStreamer orqali har ~3 s keladi -> apply().
- Holat diskda saqlanadi (.lock.json): qayta yuklash / agent o'ldirilib qayta yoqilsa / server bilan aloqa
  bo'lmasa ham bloklash darhol qaytadi.
- Klaviatura qisqa yo'llari to'siladi: Win, Alt+Tab, Alt+F4, Alt+Esc, Ctrl+Esc, Ctrl+Shift+Esc.
  Ctrl+Alt+Del'ni hech bir dastur to'sa olmaydi (Windows himoyasi) — xodim Task Manager orqali agentni
  o'ldirsa, himoya vazifasi (protect.ps1) uni ~1 daqiqada qayta yoqadi va bloklash qaytadan tushadi.
- Ochish: paneldan yoki bir martalik 8 raqamli kod bilan (kod xeshi tekshiriladi, kodning o'zi agentda yo'q).
"""
import hashlib
import json
import logging
import os
import threading
import time

log = logging.getLogger("agent.lock")


def code_hash(agent_uid: str, code: str) -> str:
    return hashlib.sha256(f"hp-dlp-unlock|{agent_uid}|{code}".encode()).hexdigest()


class LockController:
    def __init__(self, state_dir: str, agent_uid: str, report):
        self.path = os.path.join(state_dir, ".lock.json")
        self.agent_uid = agent_uid
        self.report = report                  # report(seq, state, code=None, detail=None)
        self._lock = threading.Lock()
        self.state = self._load()
        self._ui = None                       # _LockWindow (oqim)
        if self.state.get("screen"):
            self._show()

    # --- holat ---
    def _load(self) -> dict:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:  # noqa: BLE001
            return {}

    def _save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.state, f)
            os.replace(tmp, self.path)
        except OSError as e:
            log.warning("bloklash holati saqlanmadi: %s", e)

    def apply(self, control: dict | None):
        """Serverdan kelgan holat."""
        if not control:
            return
        seq = int(control.get("seq") or 0)
        want = bool(control.get("screen"))
        with self._lock:
            # Shu bloklash (seq) oflayn kod bilan ochilgan — server hali bilmasa ham qayta bloklamaymiz
            if want and seq and seq == self.state.get("unlocked_seq"):
                return
            if want:
                changed = not self.state.get("screen") or self.state.get("seq") != seq
                self.state.update({"screen": True, "seq": seq, "message": control.get("message") or "",
                                   "reason": control.get("reason") or "", "code_hash": control.get("code_hash") or ""})
                self._save()
            else:
                changed = bool(self.state.get("screen"))
                if changed:
                    self.state = {"unlocked_seq": self.state.get("unlocked_seq")}
                    self._save()
        if want and changed:
            log.warning("Kompyuter bloklandi (seq=%s)", seq)
            self._show()
            self.report(seq, "applied")
        elif not want and changed:
            log.info("Bloklash paneldan ochildi")
            self._hide()

    def try_code(self, code: str) -> bool:
        with self._lock:
            h = self.state.get("code_hash")
            seq = self.state.get("seq")
            ok = bool(h and code and code_hash(self.agent_uid, code.strip()) == h)
            if ok:
                self.state = {"unlocked_seq": seq}
                self._save()
        if ok:
            log.info("Bloklash bir martalik kod bilan ochildi")
            self.report(seq, "unlocked_by_code", code=code.strip())
            self._hide()
        return ok

    # --- oyna ---
    def _show(self):
        if self._ui is None or not self._ui.alive:
            self._ui = _LockWindow(self)
            self._ui.start()
        else:
            self._ui.refresh()

    def _hide(self):
        if self._ui is not None:
            self._ui.close()
            self._ui = None


class _LockWindow(threading.Thread):
    """Tkinter to'liq ekran oynasi (barcha monitorlar) + klaviatura qisqa yo'llarini to'sish."""

    def __init__(self, ctl: LockController):
        super().__init__(daemon=True, name="lockscreen")
        self.ctl = ctl
        self.alive = True
        self.hwnd = 0              # bloklash oynasining yuqori darajadagi HWND
        self._close = threading.Event()
        self._refresh = threading.Event()
        self._kb = None

    def refresh(self):
        self._refresh.set()

    def close(self):
        self._close.set()

    def _block_shortcuts(self):
        try:
            from pynput import keyboard
        except ImportError:
            return
        VK_TAB, VK_F4, VK_ESC, VK_LWIN, VK_RWIN, VK_CTRL = 0x09, 0x73, 0x1B, 0x5B, 0x5C, 0x11
        LLKHF_ALTDOWN = 0x20
        state = {"ctrl": False}

        import ctypes
        u32 = ctypes.windll.user32

        def flt(msg, data):
            vk = data.vkCode
            if vk in (0xA2, 0xA3, VK_CTRL):
                state["ctrl"] = msg in (0x0100, 0x0104)
            alt = bool(data.flags & LLKHF_ALTDOWN)
            if vk in (VK_LWIN, VK_RWIN) or (alt and vk in (VK_TAB, VK_F4, VK_ESC)) or (state["ctrl"] and vk == VK_ESC):
                self._kb.suppress_event()
            # Bloklash oynasi fokusda bo'lmasa — HECH BIR tugma orqadagi dasturga o'tmaydi (ko'r-ko'rona yozishga
            # qarshi), fokus bloklash oynasiga qaytariladi (kiritish hodisasini olgan jarayon fokusni ola oladi)
            if self.hwnd and u32.GetForegroundWindow() != self.hwnd:
                try:
                    u32.SetForegroundWindow(self.hwnd)
                except Exception:  # noqa: BLE001
                    pass
                self._kb.suppress_event()
            return True

        self._kb = keyboard.Listener(win32_event_filter=flt)
        self._kb.daemon = True
        self._kb.start()

    @staticmethod
    def _taskbars(show: bool):
        """Windows paneli va uning eskiz/menyulari bloklash ustidan chiqmasligi uchun panelni yashiradi."""
        try:
            import ctypes
            u32 = ctypes.windll.user32
            for cls in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
                hwnd = u32.FindWindowW(cls, None)
                while hwnd:
                    u32.ShowWindow(hwnd, 5 if show else 0)        # SW_SHOW / SW_HIDE
                    hwnd = u32.FindWindowExW(None, hwnd, cls, None)
        except Exception:  # noqa: BLE001
            pass

    def run(self):
        try:
            import ctypes
            import tkinter as tk
        except Exception as e:  # noqa: BLE001
            log.error("Bloklash oynasi ochilmadi: %s", e)
            self.ctl.report(self.ctl.state.get("seq", 0), "apply_failed", detail=str(e)[:200])
            self.alive = False
            return
        self._block_shortcuts()
        u32 = ctypes.windll.user32
        x, y = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)          # virtual ekran (barcha monitorlar)
        w, h = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
        root = tk.Tk()
        root.title("HP DLP")
        root.overrideredirect(True)
        root.geometry(f"{w}x{h}{x:+d}{y:+d}")
        root.configure(bg="#0b1f1d")
        root.attributes("-topmost", True)
        root.protocol("WM_DELETE_WINDOW", lambda: None)
        frame = tk.Frame(root, bg="#0b1f1d")
        frame.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(frame, text="🔒", font=("Segoe UI Emoji", 64), bg="#0b1f1d", fg="#ffffff").pack()
        msg = tk.Label(frame, font=("Segoe UI", 22, "bold"), bg="#0b1f1d", fg="#ffffff", wraplength=900, justify="center")
        msg.pack(pady=(10, 6))
        reason = tk.Label(frame, font=("Segoe UI", 13), bg="#0b1f1d", fg="#9fd8cf", wraplength=900, justify="center")
        reason.pack(pady=(0, 24))
        tk.Label(frame, text="Bir martalik ochish kodi (xavfsizlik bo'limidan):", font=("Segoe UI", 12),
                 bg="#0b1f1d", fg="#cfe9e4").pack()
        code = tk.Entry(frame, font=("Consolas", 22), width=10, justify="center", show="•")
        code.pack(pady=8)
        err = tk.Label(frame, text="", font=("Segoe UI", 11), bg="#0b1f1d", fg="#ff8a80")
        err.pack()

        def submit(_e=None):
            if self.ctl.try_code(code.get()):
                return
            err.configure(text="Kod noto'g'ri")
            code.delete(0, "end")

        code.bind("<Return>", submit)
        tk.Button(frame, text="Ochish", font=("Segoe UI", 12), command=submit).pack(pady=6)
        tk.Label(root, text="HP DLP", font=("Segoe UI", 10), bg="#0b1f1d", fg="#4f8f86").place(relx=0.5, rely=0.97, anchor="s")

        def paint():
            st = self.ctl.state
            msg.configure(text=st.get("message") or "Kompyuter bloklandi")
            reason.configure(text=f"Sabab: {st['reason']}" if st.get("reason") else "")

        paint()

        def tick():
            if self._close.is_set():
                root.destroy()
                return
            if self._refresh.is_set():
                self._refresh.clear()
                paint()
            try:   # doim eng ustda va fokusda; Windows paneli yashirin (Explorer qayta ishga tushsa ham)
                self._taskbars(False)
                root.attributes("-topmost", True)
                root.lift()
                if root.focus_get() is None or u32.GetForegroundWindow() != self.hwnd:
                    u32.SetForegroundWindow(self.hwnd)
                    root.focus_force()
                    code.focus_set()
            except Exception:  # noqa: BLE001
                pass
            root.after(400, tick)

        root.update_idletasks()
        self.hwnd = u32.GetAncestor(root.winfo_id(), 2) or root.winfo_id()     # GA_ROOT
        root.after(200, lambda: (root.focus_force(), code.focus_set()))
        root.after(400, tick)
        try:
            root.mainloop()
        finally:
            self.alive = False
            self._taskbars(True)
            if self._kb is not None:
                try:
                    self._kb.stop()
                except Exception:  # noqa: BLE001
                    pass
