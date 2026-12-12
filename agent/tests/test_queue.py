"""Diskdagi navbat: server/internet yo'q bo'lsa ham hodisa, fayl, skrinshot yo'qolmaydi; agent qayta ishga
tushsa ham saqlanadi; server qabul qilgandan keyingina o'chiriladi."""
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.client import ServerClient  # noqa: E402


class Resp:
    def __init__(self, code=200):
        self.status_code, self.text = code, ""

    def json(self):
        return {}


class FakeSession:
    def __init__(self):
        self.online, self.posts, self.headers = False, [], {}

    def post(self, url, **kw):
        if not self.online:
            raise requests.ConnectionError("tarmoq yo'q")
        self.posts.append((url.rsplit("/", 1)[-1], kw))
        return Resp(200)


def make(tmp_path, sess):
    c = ServerClient("http://srv", "k", "uid-12345678", state_dir=str(tmp_path))
    c.session, c.online = sess, True
    return c


def test_offline_restart_then_deliver_in_order(tmp_path):
    s = FakeSession()
    c = make(tmp_path, s)
    c.send_events([{"type": "keyboard", "text": "oflayn 1"}])
    c.send_file(b"MAXFIY", "hisobot.docx", channel="usb")
    c.send_screenshot(b"\xff\xd8jpg")
    c.send_events([{"type": "keyboard", "text": "oflayn 2"}])
    assert len(c.queue) == 4 and s.posts == []
    # agent o'ldirildi / kompyuter qayta yoqildi — yangi jarayon, o'sha papka
    s2 = FakeSession()
    c2 = make(tmp_path, s2)
    assert len(c2.queue) == 4 and c2.queue.epoch == c.queue.epoch
    s2.online = True
    assert c2.flush() is True and len(c2.queue) == 0
    kinds = [p[0] for p in s2.posts]
    assert kinds == ["events", "file", "screenshot", "events"]           # tartib saqlangan
    assert s2.posts[0][1]["json"]["q_seqs"] == [1] and s2.posts[1][1]["data"]["q_seq"] == "2"
    assert s2.posts[1][1]["files"]["file"][1] == b"MAXFIY"               # faylning o'zi diskdan
    assert s2.posts[3][1]["json"]["q_seqs"] == [4]


def test_consecutive_event_batches_merged(tmp_path):
    s = FakeSession()
    c = make(tmp_path, s)
    for i in range(5):
        c.send_events([{"type": "web", "title": f"s{i}"}, {"type": "web", "title": f"t{i}"}])
    s.online = True
    c.flush()
    assert len(s.posts) == 1 and s.posts[0][1]["json"]["q_seqs"] == list(range(1, 11))


def test_queue_limit_reports_dropped(tmp_path):
    s = FakeSession()
    c = make(tmp_path, s)
    c.queue.max_items = 3
    for i in range(5):
        c.send_events([{"type": "keyboard", "text": f"e{i}"}])
    s.online = True
    c.flush()
    titles = [e.get("title", "") for p in s.posts for e in p[1]["json"]["events"]]
    assert any("2 ta eng eski yozuv o'chirildi" in t for t in titles)


def test_unchanged_screen_detected():
    import io

    from PIL import Image

    from collectors.screenshot import same_screen, screen_signature

    def jpg(color, box=None):
        im = Image.new("RGB", (640, 360), color)
        if box:
            Image.Image.paste(im, (255, 0, 0), box)
        b = io.BytesIO()
        im.save(b, format="JPEG", quality=60)
        return b.getvalue()

    a, a2 = screen_signature(jpg((20, 40, 60))), screen_signature(jpg((20, 40, 60)))
    changed = screen_signature(jpg((20, 40, 60), (0, 0, 320, 360)))      # ekranning yarmi o'zgardi
    assert same_screen(a, a2) and not same_screen(a, changed)
