"""Telegram "Web A" interfeysidan (Telegram Air ilovasi, web.telegram.org/a brauzerda) xabarlarni
UI Automation daraxti orqali TUZILMALI o'qish.

Web A — HTML ilova; Chromium/WebView2 UI Automation'da HTML `class` va `id` atributlarini
ClassName / AutomationId sifatida beradi. Shu sabab ekrandagi matnni "taxmin qilish" o'rniga
aniq elementlar o'qiladi:

  #MiddleColumn                      — ochiq chat (chap ustundagi chatlar ro'yxati O'QILMAYDI)
    .MiddleHeader .fullName          — chat nomi
    .sticky-date                     — kun ajratgichi ("November 21", "Today")
    .Message#message-<id>            — bitta xabar (id — dedup kaliti)
      .own                           — chiquvchi (xodim yuborgan)
      .message-title / -name         — guruhda yuboruvchi
      .forward / "Forwarded from"    — uzatilgan xabar
      .text-content                  — xabar matni (oxiridagi vaqt "13:09" olib tashlanadi)
      .File .file-title              — fayl nomi, .file-subtitle — hajmi
      .EmbeddedMessage               — javob iqtibosi (matnga QO'SHILMAYDI — takror bo'lmasin)
      .Reactions, tugmalar, avatar   — tashlab yuboriladi

Modul platformaga bog'liq emas: daraxt `Node` interfeysi orqali o'qiladi (Windows'da
uiautomation Control, testda — oddiy obyekt).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_TIME_RE = re.compile(r"^((edited|изменено|tahrirlangan)\s+)?\d{1,2}:\d{2}(\s*[AP]M)?$", re.IGNORECASE)
_META_WORD = re.compile(r"^(edited|изменено|tahrirlangan)$", re.IGNORECASE)
_TIME_FIND = re.compile(r"\b(\d{1,2}):(\d{2})\s*([AP]M)?", re.IGNORECASE)

# Bu klasslar ostidagi butun shox o'tkazib yuboriladi (matn emas)
_SKIP_SUBTREE = (
    "EmbeddedMessage", "Reactions", "message-action-buttons", "message-select-control",
    "Avatar", "ripple-container", "svg-appendix", "CommentButton", "MessageMeta",
    "message-reaction", "reactions-container",
)

MAX_NODES = 3000


@dataclass
class TgMessage:
    msg_id: str
    chat: str
    direction: str                 # "out" | "in"
    text: str = ""
    sender: str = ""
    forwarded_from: str = ""
    kind: str = "text"             # text | file | photo | video | voice | sticker | service
    files: list[dict] = field(default_factory=list)   # [{"name":..., "size":...}]
    day: str = ""                  # sticky-date matni
    time: str = ""                 # "13:09"


def _has(cls: str, word: str) -> bool:
    return word in cls.split()


def _contains(cls: str, *parts: str) -> bool:
    return any(p in cls for p in parts)


def _children(node):
    try:
        return node.children()
    except Exception:  # noqa: BLE001
        return []


def find_by_aid(node, aid: str, max_nodes: int = MAX_NODES):
    """AutomationId bo'yicha birinchi elementni topadi.

    Windows'da UIA'ning o'z FindFirst qidiruvi (tez, COM ichida); aks holda kenglik bo'yicha cheklangan qidiruv.
    """
    native = getattr(node, "find_aid", None)
    if native:
        found = native(aid)
        if found is not None:
            return found
    queue = [node]
    seen = 0
    while queue and seen < max_nodes:
        n = queue.pop(0)
        seen += 1
        if n.aid == aid:
            return n
        queue.extend(_children(n))
    return None


def _chat_name(middle) -> str:
    stack = [middle]
    seen = 0
    while stack and seen < 400:
        n = stack.pop()
        seen += 1
        if _contains(n.cls, "MessageList"):
            continue  # sarlavha xabarlar ro'yxatidan oldin
        if _has(n.cls, "fullName") or _contains(n.cls, "fullName"):
            return (n.name or "").strip()
        stack.extend(reversed(_children(n)))
    return ""


def _parse_message(node, chat: str, day: str) -> TgMessage | None:
    msg_id = node.aid[len("message-"):]
    cls = node.cls
    m = TgMessage(msg_id=msg_id, chat=chat, day=day,
                  direction="out" if _has(cls, "own") else "in")
    if _contains(cls, "ActionMessage"):
        m.kind = "service"

    runs: list[str] = []
    stack = [(node, False)]
    seen = 0
    while stack and seen < 600:
        n, in_text = stack.pop()
        seen += 1
        ncls = n.cls or ""
        if n is not node and _contains(ncls, "MessageMeta"):
            tm = _TIME_FIND.search(_leaf_text(n))   # fayl/rasm xabarlarida vaqt shu yerda
            if tm and not m.time:
                m.time = tm.group(0).strip()
            continue
        if n is not node and _contains(ncls, *_SKIP_SUBTREE):
            continue
        if _contains(ncls, "with-outgoing-icon"):
            m.direction = "out"     # yuborilganlik belgisi (✓) faqat o'z xabarlarida bo'ladi
        if _contains(ncls, "forward"):
            name = (n.name or "").strip()
            if name and not m.forwarded_from and name.lower() != "forwarded from":
                m.forwarded_from = name
        elif _contains(ncls, "message-title-name", "sender-title") or _has(ncls, "message-title"):
            name = (n.name or "").strip()
            if name and not m.sender:
                m.sender = name
        if _has(ncls, "File") or _contains(ncls, "File ", "document"):
            if m.kind == "text":
                m.kind = "file"
        if _contains(ncls, "file-title"):
            fname = (n.name or "").strip() or _leaf_text(n)
            if fname:
                m.files.append({"name": fname, "size": ""})
        elif _contains(ncls, "file-subtitle") and m.files:
            sub = (n.name or "").strip() or _leaf_text(n)
            m.files[-1]["size"] = sub.split("·")[0].strip()
        if m.kind == "text":
            if _contains(ncls, "media-inner", "Photo", "Album"):
                m.kind = "photo"
            elif _contains(ncls, "RoundVideo", "Video"):
                m.kind = "video"
            elif _contains(ncls, "Audio", "voice"):
                m.kind = "voice"
            elif _contains(ncls, "sticker", "AnimatedSticker"):
                m.kind = "sticker"
        now_in_text = in_text or _contains(ncls, "text-content")
        if now_in_text and n.ctype == "Text" and n.name:
            runs.append(n.name)
        elif n.ctype == "Text" and n.name and not m.time and _TIME_RE.match(n.name.strip()):
            m.time = n.name.strip().split()[-1]     # fayl/rasm xabarida vaqt matndan tashqarida turadi
        stack.extend((ch, now_in_text) for ch in reversed(_children(n)))

    # Oxiridagi vaqt ("13:09", "edited 13:09") — meta, matn emas
    while runs and (_TIME_RE.match(runs[-1].strip()) or _META_WORD.match(runs[-1].strip())):
        t = runs.pop().strip()
        if not _META_WORD.match(t):
            m.time = m.time or t.split()[-1]
    m.text = "".join(runs).strip()
    if m.files and m.text in {f["name"] for f in m.files}:
        m.text = ""
    if not m.text and not m.files and m.kind == "text":
        return None
    return m


def parse_middle_column(middle) -> tuple[str, list[TgMessage]]:
    """#MiddleColumn ichidan (chat_nomi, xabarlar) — ekranda ko'rinib turgan tartibda."""
    chat = _chat_name(middle)
    out: list[TgMessage] = []
    day = ""
    stack = [middle]
    seen = 0
    while stack and seen < MAX_NODES:
        n = stack.pop()
        seen += 1
        cls = n.cls or ""
        if _contains(cls, "sticky-date"):
            day = _leaf_text(n) or (n.name or "").strip()
            continue
        if n.aid.startswith("message-") and not n.aid.startswith("message-group-"):
            msg = _parse_message(n, chat, day)
            if msg:
                if not msg.time and out and out[-1].day == msg.day:
                    msg.time = out[-1].time          # vaqt topilmasa — shu kundagi oldingi xabar vaqti
                out.append(msg)
            continue
        if _contains(cls, "MiddleHeader", "HeaderPinned", "middle-column-portals", "Composer"):
            continue
        stack.extend(reversed(_children(n)))
    return chat, out


_MONTHS = {
    # inglizcha, ruscha (qaratqich), o'zbekcha
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6, "июля": 7,
    "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
    "yanvar": 1, "fevral": 2, "mart": 3, "aprel": 4, "iyun": 6, "iyul": 7,
    "avgust": 8, "sentabr": 9, "oktabr": 10, "noyabr": 11, "dekabr": 12,
}
_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
    "понедельник": 0, "вторник": 1, "среда": 2, "четверг": 3, "пятница": 4, "суббота": 5, "воскресенье": 6,
    "dushanba": 0, "seshanba": 1, "chorshanba": 2, "payshanba": 3, "juma": 4, "shanba": 5, "yakshanba": 6,
}


def message_datetime(day: str, hhmm: str, now=None):
    """Kun ajratgichi ("Today", "November 21", "Tuesday", "21 ноября 2025") va vaqt ("13:09") dan
    MAHALLIY datetime. Aniqlab bo'lmasa — None (chaqiruvchi hozirgi vaqtni oladi)."""
    import datetime as dt
    now = now or dt.datetime.now()
    d = (day or "").strip().lower().replace(",", " ")
    date = None
    if d in ("today", "сегодня", "bugun"):
        date = now.date()
    elif d in ("yesterday", "вчера", "kecha"):
        date = now.date() - dt.timedelta(days=1)
    elif d in _WEEKDAYS:
        back = (now.weekday() - _WEEKDAYS[d]) % 7 or 7
        date = now.date() - dt.timedelta(days=back)
    else:
        words = d.split()
        month = next((_MONTHS[w] for w in words if w in _MONTHS), None)
        nums = [int(w) for w in words if w.isdigit()]
        dayn = next((x for x in nums if 1 <= x <= 31), None)
        year = next((x for x in nums if x > 1900), None)
        if month and dayn:
            year = year or now.year
            try:
                date = dt.date(year, month, dayn)
            except ValueError:
                return None
            if date > now.date() and not any(x > 1900 for x in nums):
                date = date.replace(year=year - 1)   # yil ko'rsatilmagan va kelajak — o'tgan yil
    if date is None:
        return None
    tm = _TIME_FIND.search(hhmm or "")
    if not tm:
        return dt.datetime.combine(date, dt.time(0, 0))
    h, mi = int(tm.group(1)), int(tm.group(2))
    ampm = (tm.group(3) or "").upper()
    if ampm == "PM" and h < 12:
        h += 12
    elif ampm == "AM" and h == 12:
        h = 0
    try:
        return dt.datetime.combine(date, dt.time(h % 24, mi))
    except ValueError:
        return None


def _leaf_text(node) -> str:
    parts: list[str] = []
    stack = [node]
    seen = 0
    while stack and seen < 50:
        n = stack.pop()
        seen += 1
        if n.ctype == "Text" and n.name:
            parts.append(n.name)
        stack.extend(reversed(_children(n)))
    return "".join(parts).strip()


class UiaNode:
    """uiautomation.Control ustidan yengil o'ram (xususiyatlar bir marta o'qiladi)."""
    __slots__ = ("_c", "cls", "aid", "name", "ctype")

    def __init__(self, ctrl):
        self._c = ctrl
        try:
            self.cls = ctrl.ClassName or ""
        except Exception:  # noqa: BLE001
            self.cls = ""
        try:
            self.aid = ctrl.AutomationId or ""
        except Exception:  # noqa: BLE001
            self.aid = ""
        try:
            self.name = ctrl.Name or ""
        except Exception:  # noqa: BLE001
            self.name = ""
        try:
            self.ctype = (ctrl.ControlTypeName or "").replace("Control", "")
        except Exception:  # noqa: BLE001
            self.ctype = ""

    def children(self):
        return [UiaNode(c) for c in self._c.GetChildren()]

    def find_aid(self, aid: str):
        try:
            import uiautomation as auto
            uia = auto._AutomationClient.instance().IUIAutomation
            cond = uia.CreatePropertyCondition(auto.PropertyId.AutomationIdProperty, aid)
            el = self._c.Element.FindFirst(auto.TreeScope.Descendants, cond)
            if el:
                return UiaNode(auto.Control.CreateControlFromElement(el))
        except Exception:  # noqa: BLE001
            pass
        return None
