"""Jonli kuzatuv: panelda kimdir xodim ekranini ochganda kadrlarni (JPEG) serverga uzatadi.

Kuzatuv bo'lmaganda faqat har 3 s da yengil so'rov ("kimdir kuzatyaptimi?") yuboriladi —
ekran OLINMAYDI va hech narsa yuborilmaydi. Kadrlar serverda ham faqat xotirada turadi.
Alohida oqimda ishlaydi (asosiy sikl va hodisalar navbati bloklanmaydi).
"""
import io
import logging
import threading
import time

import requests

log = logging.getLogger("agent.live")

# Admin jonli kuzatmaganда server "kuzatuv kerakmi?" so'rovi shu oraliqда (bo'sh so'rovlar kam bo'lsin).
# Kuzatuv boshlansa ~shu qadar kechikadi — maqbul. Yukни yengillashtirish uchun 3s dan 8s ga oshirildi.
IDLE_POLL_SEC = 8.0


class LiveStreamer:
    """Jonli kuzatuv + masofadan boshqaruv (bloklash) holatini olish.

    allow_stream=False bo'lsa (skrinshot o'chiq siyosat) ekran uzatilmaydi, lekin bloklash buyrug'i baribir keladi.
    """

    def __init__(self, server_url: str, api_key: str, agent_uid: str, state_dir: str = "", allow_stream: bool = True):
        import collections
        self.base = server_url
        self.agent_uid = agent_uid
        self.allow_stream = allow_stream
        self.session = requests.Session()
        self.session.headers.update({"X-API-Key": api_key})
        self._reports = collections.deque(maxlen=50)     # bloklash hisobotlari (oflayn bo'lsa kutadi)
        self.lock = None
        if state_dir:
            try:
                from core.lockscreen import LockController
                self.lock = LockController(state_dir, agent_uid, self._queue_report)
            except Exception as e:  # noqa: BLE001
                log.warning("Bloklash moduli yuklanmadi: %s", e)
        self._thread = threading.Thread(target=self._run, daemon=True, name="live")

    def _queue_report(self, seq, state, code=None, detail=None):
        self._reports.append({"agent_uid": self.agent_uid, "seq": seq, "state": state, "code": code, "detail": detail})

    def _flush_reports(self):
        while self._reports:
            body = self._reports[0]
            try:
                r = self.session.post(f"{self.base}/api/v1/ingest/lock-report", json=body, timeout=8)
                if r.status_code >= 500:
                    return
            except requests.RequestException:
                return
            self._reports.popleft()

    def start(self):
        self._thread.start()

    def _config(self) -> dict | None:
        try:
            r = self.session.get(f"{self.base}/api/v1/ingest/live", params={"agent_uid": self.agent_uid}, timeout=8)
            if r.status_code == 404:
                return None   # server eski (jonli kuzatuv yo'q) yoki agent hali ro'yxatda emas
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            return None

    def _run(self):
        try:
            import mss
            from PIL import Image
        except ImportError as e:
            log.warning("Jonli kuzatuv o'chiq (mss/Pillow yo'q): %s", e)
            self.allow_stream = False      # bloklash buyruqlari baribir ishlaydi
        sct = None
        streaming = False
        while True:
            cfg = self._config()
            if cfg and self.lock is not None:
                try:
                    self.lock.apply(cfg.get("control"))
                except Exception as e:  # noqa: BLE001
                    log.warning("bloklash holati qo'llanmadi: %s", e)
            if cfg is not None:
                self._flush_reports()
            if not cfg or not cfg.get("active") or not self.allow_stream:
                if streaming:
                    log.info("Jonli kuzatuv tugadi")
                    streaming = False
                if sct is not None:
                    sct.close()
                    sct = None
                time.sleep(IDLE_POLL_SEC if cfg is not None else IDLE_POLL_SEC * 5)
                continue
            if not streaming:
                log.info("Jonli kuzatuv boshlandi")
                streaming = True
            interval = max(0.3, cfg.get("interval_ms", 1000) / 1000)
            max_w = int(cfg.get("max_width", 1280))
            quality = int(cfg.get("quality", 55))
            # Faol bo'lsa: ~10 s davomida kadr yuboramiz, keyin konfiguratsiyani qayta so'raymiz
            until = time.time() + 10
            try:
                if sct is None:
                    sct = mss.mss()
                while time.time() < until:
                    t0 = time.time()
                    raw = sct.grab(sct.monitors[0])
                    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                    if img.width > max_w:
                        img = img.resize((max_w, int(img.height * max_w / img.width)))
                    buf = io.BytesIO()
                    img.save(buf, format="JPEG", quality=quality)
                    r = self.session.post(f"{self.base}/api/v1/ingest/live/frame",
                                          data={"agent_uid": self.agent_uid},
                                          files={"file": ("frame.jpg", buf.getvalue(), "image/jpeg")}, timeout=10)
                    if r.ok and not r.json().get("active", True):
                        break   # panel yopildi
                    time.sleep(max(0.0, interval - (time.time() - t0)))
            except Exception as e:  # noqa: BLE001
                log.debug("jonli kadr xatosi: %s", e)
                if sct is not None:
                    try:
                        sct.close()
                    except Exception:  # noqa: BLE001
                        pass
                    sct = None
                time.sleep(2)
