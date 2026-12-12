"""Server bilan aloqa. Xato bo'lsa hodisalarni navbatda saqlaydi va qayta yuboradi."""
import collections
import logging
import os

import requests

from collectors.base import now_iso
from core.queue import DiskQueue

log = logging.getLogger("agent.client")


def current_os_user() -> str:
    """Joriy Windows akkaunti: "DOMEN\\login" (domen bo'lmasa — kompyuter nomi)."""
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if not user:
        try:
            import getpass
            user = getpass.getuser()
        except Exception:  # noqa: BLE001
            user = ""
    dom = os.environ.get("USERDOMAIN") or ""
    return f"{dom}\\{user}" if dom and user else user


def _sysinfo() -> dict | None:
    try:
        from collectors.sysinfo import collect
        return collect()
    except Exception:  # noqa: BLE001
        return None


class ServerClient:
    def __init__(self, server_url: str, api_key: str, agent_uid: str, state_dir: str | None = None):
        self.base = server_url
        self.agent_uid = agent_uid
        self.session = requests.Session()
        self.session.headers.update({"X-API-Key": api_key})
        # Qaysi Windows akkaunti (bitta kompyuterda bir necha xodim / kompyuter boshqaga o'tganda ajratish uchun)
        self.os_user = current_os_user()
        # Hamma narsa avval DISKDAGI navbatga yoziladi (server/internet yo'q, qayta yuklash — yo'qolmaydi)
        if state_dir is None:
            import tempfile
            state_dir = tempfile.mkdtemp(prefix="hpdlp-")
        self.queue = DiskQueue(os.path.join(state_dir, "queue"))
        self.online = False          # hello muvaffaqiyatli bo'lgandan keyin yuboriladi
        self.policy: dict = {}       # serverdan (hello): dedupe_sec va h.k.

    def hello(self, hostname: str, full_name: str, os_name: str,
              ip_address: str | None = None, agent_version: str | None = None) -> bool:
        try:
            r = self.session.post(
                f"{self.base}/api/v1/ingest/hello",
                json={
                    "agent_uid": self.agent_uid, "hostname": hostname,
                    "full_name": full_name, "os_name": os_name, "ip_address": ip_address,
                    "agent_version": agent_version, "os_user": self.os_user,
                    "sysinfo": _sysinfo(),
                },
                timeout=10,
            )
            r.raise_for_status()
            log.info("Serverga ulanish muvaffaqiyatli: %s", r.json())
            self.policy = r.json()
            self.online = True
            return True
        except requests.RequestException as e:
            log.warning("hello xatosi: %s", e)
            self.online = False
            return False

    def get_latest_version(self) -> dict | None:
        try:
            r = self.session.get(f"{self.base}/api/v1/agent/version", timeout=10)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            log.debug("versiya so'rovida xato: %s", e)
            return None

    def download_update(self, url: str) -> bytes | None:
        try:
            # Faqat o'z serverimizdan, nisbiy yo'l orqali (begona manzilga yo'naltirishga qarshi)
            if not url.startswith("/api/v1/agent/download/"):
                log.warning("Yangilanish manzili rad etildi: %s", url[:120])
                return None
            full = f"{self.base}{url}"
            r = self.session.get(full, timeout=120)
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:
            log.warning("yangilanishni yuklab bo'lmadi: %s", e)
            return None

    # --- navbatga yozish (har doim) + yuborish (server bo'lsa) ---
    def send_events(self, events: list[dict]) -> None:
        if events:
            self.queue.put("events", {"events": events, "os_user": self.os_user}, count=len(events))
        self.flush()

    def send_file(self, data: bytes, filename: str, mime: str = "application/octet-stream",
                  channel: str = "", source_path: str = "",
                  source_url: str = "", context_app: str = "", context_title: str = "") -> None:
        self.queue.put("file", {"filename": filename, "mime": mime, "channel": channel, "source_path": source_path,
                                "source_url": source_url, "context_app": context_app,
                                "context_title": context_title, "os_user": self.os_user,
                                "captured_at": now_iso()}, blob=data)
        self.flush()

    def send_screenshot(self, jpeg_bytes: bytes, app: str = "", title: str = "") -> None:
        self.queue.put("screenshot", {"app": app, "title": title, "os_user": self.os_user,
                                      "captured_at": now_iso()}, blob=jpeg_bytes)
        self.flush()

    def flush(self, max_items: int = 200) -> bool:
        """Navbatni tartib bilan yuboradi; server QABUL QILGANDAN keyin o'chiradi. True — hammasi yuborildi."""
        if not self.online:
            return False
        dropped = self.queue.take_dropped()
        if dropped:
            self.queue.put("events", {"os_user": self.os_user, "events": [{
                "type": "agent", "severity": "warn", "app": "hp-dlp-agent",
                "title": f"Agent navbati to'lib, {dropped} ta eng eski yozuv o'chirildi",
                "details": {"action": "queue_dropped", "count": dropped}}]})
        items = self.queue.peek(max_items)
        i = 0
        sent = 0
        while i < len(items):
            name, meta, blob = items[i]
            names = [name]
            try:
                if meta["kind"] == "events":
                    # ketma-ket hodisa paketlarini bittaga birlashtiramiz (ko'pi bilan ~2000)
                    evs, seqs = [], []
                    j = i
                    while j < len(items) and items[j][1]["kind"] == "events" and len(evs) < 2000 \
                            and items[j][1]["payload"].get("os_user") == meta["payload"].get("os_user"):
                        m = items[j][1]
                        evs += m["payload"]["events"]
                        seqs += list(range(m["seq"], m["seq"] + len(m["payload"]["events"])))
                        if j > i:
                            names.append(items[j][0])
                        j += 1
                    r = self.session.post(f"{self.base}/api/v1/ingest/events", timeout=30, json={
                        "agent_uid": self.agent_uid, "os_user": meta["payload"].get("os_user"), "events": evs,
                        "q_epoch": self.queue.epoch, "q_seqs": seqs})
                    i = j
                else:
                    p = meta["payload"]
                    form = {"agent_uid": self.agent_uid, "os_user": p.get("os_user") or "",
                            "q_epoch": self.queue.epoch, "q_seq": str(meta["seq"]),
                            "captured_at": p.get("captured_at") or ""}   # oflayn navbatda turgan bo'lsa ham asl vaqt
                    if meta["kind"] == "file":
                        form.update({k: p.get(k) or "" for k in ("filename", "channel", "source_path", "source_url",
                                                                  "context_app", "context_title")})
                        r = self.session.post(f"{self.base}/api/v1/ingest/file", data=form, timeout=60,
                                              files={"file": (p["filename"], blob, p.get("mime") or "application/octet-stream")})
                    else:
                        form.update({"app": p.get("app") or "", "title": p.get("title") or ""})
                        r = self.session.post(f"{self.base}/api/v1/ingest/screenshot", data=form, timeout=30,
                                              files={"file": ("shot.jpg", blob, "image/jpeg")})
                    i += 1
            except requests.RequestException as e:
                log.warning("server bilan aloqa yo'q — navbatda %d ta yozuv kutmoqda: %s", len(self.queue), e)
                return False
            if r.status_code == 200:
                for n in names:
                    self.queue.done(n)
                sent += len(names)
            elif r.status_code in (400, 413, 422):
                log.error("server yozuvni rad etdi (%s) — navbatdan olib tashlandi: %s", r.status_code, r.text[:200])
                for n in names:
                    self.queue.done(n)
            else:   # 401/403 kalit, 404 ro'yxatdan o'tmagan, 429, 5xx — keyinroq qayta
                log.warning("server %s qaytardi — keyinroq qayta urinamiz", r.status_code)
                if r.status_code == 404:
                    self.online = False
                return False
        if sent:
            log.info("navbatdan %d ta yozuv yuborildi (qoldi: %d)", sent, len(self.queue))
        return len(self.queue) == 0
