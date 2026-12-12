"""Telegram Web A parseri — Windows VM'dagi Telegram Air'dan olingan haqiqiy UIA tuzilmasi asosida."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collectors.tg_weba import find_by_aid, message_datetime, parse_middle_column  # noqa: E402


class N:
    def __init__(self, ctype="Group", cls="", aid="", name="", kids=()):
        self.ctype, self.cls, self.aid, self.name, self._k = ctype, cls, aid, name, list(kids)

    def children(self):
        return self._k


def T(name):
    return N("Text", name=name)


def msg(mid, own=False, text=(), title=None, fwd=None, file=None, reply=None, reactions=None, meta=None,
        time_outside=None):
    content = []
    if title:
        content.append(N(cls="message-title", kids=[N("Button", cls="message-title-name", name=title)]))
    if fwd:
        content.append(N(cls="message-title forward-title", kids=[T("Forwarded from"), N("Button", cls="forward-sender", name=fwd)]))
    if reply:
        content.append(N(cls="EmbeddedMessage", kids=[T(reply)]))
    if file:
        content.append(N(cls="File interactive", kids=[N(cls="file-info", kids=[
            N(cls="file-title", name=file[0], kids=[T(file[0])]), N(cls="file-subtitle", kids=[T(file[1])])])]))
    if meta:
        content.append(N(cls="MessageMeta", kids=[T(meta)]))
    if time_outside:   # haqiqiy Telegram Air: fayl xabarida vaqt message-content ichida alohida Text
        content.append(T(time_outside))
    if text:
        content.append(N(cls="text-content clearfix with-meta" + (" with-outgoing-icon" if own else ""),
                         kids=[T(x) for x in text]))
    if reactions:
        content.append(N(cls="Reactions", kids=[N("Button", name=reactions)]))
    content.append(N(cls="message-action-buttons", kids=[N("Button", name="Forward")]))
    cls = "Message message-list-item allow-selection" + (" own" if own else "")
    return N(cls="sender-group-container", aid=f"message-group-{mid}", kids=[
        N(cls=cls, aid=f"message-{mid}", kids=[
            N(cls="message-select-control"),
            N(cls="message-content", kids=content),
            N("Image", cls="Avatar", name="Sender avatar")])])


def middle(*items):
    return N(cls="ui-ready", aid="MiddleColumn", kids=[
        N(cls="messages-layout", kids=[
            N(cls="MiddleHeader", kids=[N("Button", cls="fullName _8IVW", name="Ish guruhi")]),
            N(cls="HeaderPinnedMessageWrapper", kids=[T("Pinned message #6"), T("pinned text")]),
            N(cls="Transition MessageList custom-scroll", kids=list(items)),
        ])])


LEFT = N(aid="LeftColumn", kids=[N(cls="ListItem Chat", kids=[N("Button", cls="ListItem-button", name="Boshqa chat preview")])])


def test_full_chat():
    root = N(aid="root", kids=[LEFT, middle(
        N(cls="sticky-date interactive", kids=[T("November 21")]),
        msg("100", text=["Salom, hisobot ", "tayyormi?", "13:09"], title="Ali Valiyev"),
        msg("101", own=True, text=["Ha, ", "yubordim", "edited", "13:15"], reactions="Red Heart"),
        N(cls="sticky-date interactive", kids=[T("Today")]),
        msg("102", own=True, file=("maxfiy_shartnoma.docx", "41.4 KB · docx"), meta="09:30"),
        msg("103", text=["javob matni", "10:01"], reply="iqtibos — takrorlanmasin"),
        msg("104", fwd="Kanal nomi", text=["uzatilgan xabar", "10:05"]),
        msg("105", own=True, file=("hisobot.pdf", "14.0 KB"), time_outside="10:07"),
    )])
    mid = find_by_aid(root, "MiddleColumn")
    chat, msgs = parse_middle_column(mid)
    assert chat == "Ish guruhi"
    assert [m.msg_id for m in msgs] == ["100", "101", "102", "103", "104", "105"]
    m0, m1, m2, m3, m4, m5 = msgs
    assert m5.kind == "file" and m5.time == "10:07" and m5.direction == "out" and m5.files[0]["name"] == "hisobot.pdf"
    assert (m0.direction, m0.text, m0.time, m0.sender, m0.day) == ("in", "Salom, hisobot tayyormi?", "13:09", "Ali Valiyev", "November 21")
    assert (m1.direction, m1.text, m1.time) == ("out", "Ha, yubordim", "13:15")     # "edited" va reaksiya yo'q
    assert m2.direction == "out" and m2.kind == "file" and m2.text == "" and m2.day == "Today"
    assert m2.files == [{"name": "maxfiy_shartnoma.docx", "size": "41.4 KB"}] and m2.time == "09:30"
    assert m3.text == "javob matni"                                                  # iqtibos qo'shilmadi
    assert m4.forwarded_from == "Kanal nomi" and m4.text == "uzatilgan xabar"
    # chatlar ro'yxati, pinned, tugmalar matni hech bir xabarda yo'q
    joined = " ".join(m.text for m in msgs)
    for noise in ("Boshqa chat preview", "pinned text", "Forward", "Red Heart", "Sender avatar"):
        assert noise not in joined


def test_no_chat_open():
    root = N(aid="root", kids=[LEFT])
    assert find_by_aid(root, "MiddleColumn") is None


def test_message_datetime():
    now = dt.datetime(2026, 12, 12, 11, 0)                    # shanba
    assert message_datetime("Today", "13:09", now) == dt.datetime(2026, 12, 12, 13, 9)
    assert message_datetime("Yesterday", "1:05 PM", now) == dt.datetime(2026, 12, 11, 13, 5)
    assert message_datetime("Tuesday", "20:27", now) == dt.datetime(2026, 12, 8, 20, 27)
    assert message_datetime("November 21", "13:09", now) == dt.datetime(2026, 11, 21, 13, 9)
    assert message_datetime("21 ноября", "13:09", now) == dt.datetime(2026, 11, 21, 13, 9)
    assert message_datetime("December 25", "10:00", now) == dt.datetime(2025, 12, 25, 10, 0)   # kelajak -> o'tgan yil
    assert message_datetime("March 3, 2024", "", now) == dt.datetime(2024, 3, 3, 0, 0)
    assert message_datetime("", "13:09", now) is None


def test_chat_switch_race_not_misattributed(tmp_path):
    """Chat almashish animatsiyasi: sarlavha yangi chat, ro'yxat eski chat — xabar yangi chatga yozilmasligi kerak."""
    import collections
    import threading
    from collectors.tg_weba import TgMessage
    from collectors.windows import WindowsTelegram

    tg = WindowsTelegram.__new__(WindowsTelegram)        # oqim va UIA'siz
    tg._out, tg._lock = collections.deque(), threading.Lock()
    tg._seen, tg._dirty, tg._prev_view = collections.OrderedDict(), False, ("", set())

    def m(i, chat):
        return TgMessage(msg_id=str(i), chat=chat, direction="out", text=f"xabar {i}", day="Today", time="11:36")

    saved = [m(1, "Saved Messages"), m(2, "Saved Messages")]
    tg._handle_view("telegram_air.exe", "Saved Messages", saved)
    tg._handle_view("telegram_air.exe", "Saved Messages", saved)          # 2-skan: tasdiqlandi
    assert [e["title"] for e in tg.poll()] == ["Saved Messages", "Saved Messages"]
    # almashish: sarlavha "Boshqa kanal", ro'yxat hali eski (1, 2) -> hech narsa yozilmaydi
    tg._handle_view("telegram_air.exe", "Boshqa kanal", saved)
    assert tg.poll() == []
    # yangi chat ro'yxati yuklandi: (10, 11) — ikki skandan keyin yoziladi, eski xabarlar emas
    new = [m(10, "Boshqa kanal"), m(11, "Boshqa kanal")]
    tg._handle_view("telegram_air.exe", "Boshqa kanal", new)
    tg._handle_view("telegram_air.exe", "Boshqa kanal", new)
    got = tg.poll()
    assert [(e["title"], e["details"]["msg_id"]) for e in got] == [("Boshqa kanal", "10"), ("Boshqa kanal", "11")]
