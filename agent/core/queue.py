"""Diskdagi navbat: hodisalar, fayllar, skrinshotlar — server bilan aloqa bo'lmasa ham YO'QOLMAYDI.

- Har yozuv avval diskka yoziladi (qayta yuklash, agent o'ldirilishi, elektr uzilishidan keyin ham saqlanadi),
  keyin tartib bilan yuboriladi; server qabul qilgandan KEYIN o'chiriladi.
- Har yozuvga ketma-ket raqam (seq) va navbat "davri" (epoch) beriladi. Server shu bo'yicha:
  takror yuborilganini tashlaydi (javob yo'qolgan bo'lsa ham dublikat bo'lmaydi), raqamlar orasida bo'shliq
  bo'lsa — "navbatdan yozuvlar yo'qolgan" ogohlantirishi; davr o'zgarsa — "navbat qayta boshlangan"
  (xodim navbat papkasini o'chirgan bo'lishi mumkin) ogohlantirishi yozadi.
- Hajm chegarasi oshsa eng eskilari o'chiriladi va bu ham serverga xabar qilinadi.
"""
import json
import logging
import os
import threading
import time
import uuid

log = logging.getLogger("agent.queue")

MAX_BYTES = 500 * 1024 * 1024
MAX_ITEMS = 50000


class DiskQueue:
    def __init__(self, folder: str, max_bytes: int = MAX_BYTES, max_items: int = MAX_ITEMS):
        self.dir = folder
        os.makedirs(self.dir, exist_ok=True)
        self.max_bytes, self.max_items = max_bytes, max_items
        self._lock = threading.Lock()
        st = self._read_json(os.path.join(self.dir, "state.json")) or {}
        self.epoch = st.get("epoch") or uuid.uuid4().hex[:16]
        self.seq = int(st.get("seq") or 0)
        self.dropped = int(st.get("dropped") or 0)
        self._save_state()

    # --- ichki ---
    @staticmethod
    def _read_json(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:  # noqa: BLE001
            return None

    def _write(self, path, data: bytes):
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def _save_state(self):
        self._write(os.path.join(self.dir, "state.json"),
                    json.dumps({"epoch": self.epoch, "seq": self.seq, "dropped": self.dropped}).encode())

    def _items(self) -> list[str]:
        return sorted(n for n in os.listdir(self.dir) if n.endswith(".item.json"))

    def _size(self) -> int:
        total = 0
        for n in os.listdir(self.dir):
            try:
                total += os.path.getsize(os.path.join(self.dir, n))
            except OSError:
                pass
        return total

    def _trim(self):
        items = self._items()
        while items and (len(items) > self.max_items or self._size() > self.max_bytes):
            self._remove(items.pop(0))
            self.dropped += 1

    def _remove(self, name: str):
        meta = self._read_json(os.path.join(self.dir, name)) or {}
        for n in (name, meta.get("blob")):
            if n:
                try:
                    os.remove(os.path.join(self.dir, n))
                except OSError:
                    pass

    # --- tashqi ---
    def put(self, kind: str, payload: dict, blob: bytes | None = None, count: int = 1) -> None:
        """kind: events (payload={"events": [...]}) | file | screenshot (blob — fayl/rasm baytlari)."""
        with self._lock:
            first = self.seq + 1
            self.seq += count
            name = f"{first:012d}.item.json"
            meta = {"kind": kind, "seq": first, "count": count, "payload": payload, "t": time.time()}
            if blob is not None:
                meta["blob"] = f"{first:012d}.bin"
                self._write(os.path.join(self.dir, meta["blob"]), blob)
            self._write(os.path.join(self.dir, name), json.dumps(meta, ensure_ascii=False).encode("utf-8"))
            self._save_state()
            self._trim()
            self._save_state()

    def peek(self, limit: int = 50) -> list[tuple[str, dict, bytes | None]]:
        out = []
        for name in self._items()[:limit]:
            meta = self._read_json(os.path.join(self.dir, name))
            if not meta:
                self._remove(name)          # buzilgan (yarim yozilgan) yozuv
                continue
            blob = None
            if meta.get("blob"):
                try:
                    with open(os.path.join(self.dir, meta["blob"]), "rb") as f:
                        blob = f.read()
                except OSError:
                    self._remove(name)
                    continue
            out.append((name, meta, blob))
        return out

    def done(self, name: str) -> None:
        with self._lock:
            self._remove(name)

    def take_dropped(self) -> int:
        with self._lock:
            n, self.dropped = self.dropped, 0
            self._save_state()
            return n

    def __len__(self):
        return len(self._items())
