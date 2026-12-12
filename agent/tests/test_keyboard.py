"""Klaviatura: matn oyna/chat bo'yicha to'g'ri ajratiladi (Windows'siz, oyna konteksti soxtalashtiriladi)."""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collectors.windows import WindowsKeyboard  # noqa: E402


def make(ctx):
    kb = WindowsKeyboard.__new__(WindowsKeyboard)       # pynput/UIA'siz
    kb.idle_sec, kb.max_chars = 5.0, 500
    kb._segs, kb._lock, kb._last_key = [], threading.Lock(), time.time()
    kb._flush_pending, kb._in_password, kb._apps = False, False, {}
    kb._context = lambda: ctx["now"]
    return kb


def typ(kb, text):
    for ch in text:
        kb._handle_key("char", ch)


def test_notepad_title_changes_do_not_split():
    ctx = {"now": (1, "Untitled - Notepad", "Notepad.exe")}
    kb = make(ctx)
    for i, ch in enumerate("salom dunyo"):
        ctx["now"] = (1, f"*{'salom dunyo'[:i]} - Notepad", "Notepad.exe")   # Win11 Notepad sarlavhasi o'zgaradi
        kb._handle_key("char", ch)
    kb._handle_key("enter")
    out = kb.poll()
    assert [e["text"] for e in out] == ["salom dunyo"]
    assert out[0]["app"] == "Notepad.exe"


def test_word_then_telegram_split_and_chat_switch():
    ctx = {"now": (10, "Hisobot.docx - Word", "WINWORD.EXE")}
    kb = make(ctx)
    typ(kb, "word matni")                                     # Enter'siz, darhol Telegram'ga
    ctx["now"] = (20, "Ali Valiyev", "telegram_air.exe")
    typ(kb, "salom ali")
    kb._handle_key("enter")
    ctx["now"] = (20, "Buxgalteriya", "telegram_air.exe")     # o'sha oyna, boshqa chat
    typ(kb, "hisobot tayyor")
    kb._handle_key("enter")
    out = [(e["app"], e["title"], e["text"]) for e in kb.poll()]
    assert out == [("WINWORD.EXE", "Hisobot.docx - Word", "word matni"),
                   ("telegram_air.exe", "Ali Valiyev", "salom ali"),
                   ("telegram_air.exe", "Buxgalteriya", "hisobot tayyor")]


def test_password_field_and_stale_flush():
    ctx = {"now": (5, "Login - Edge", "msedge.exe")}
    kb = make(ctx)
    kb._flush_pending = True              # parol maydonidan qolgan belgi, bo'lak hali yo'q
    typ(kb, "oddiy")
    kb._in_password = True
    typ(kb, "MAXFIY-PAROL")
    kb._in_password = False
    typ(kb, " matn")
    kb._last_key -= 10                    # idle
    texts = [e["text"] for e in kb.poll()]
    assert texts == ["oddiy matn"]        # birinchi harf ajralmagan, parol yo'q


def test_own_lock_window_not_logged():
    ctx = {"now": (7, "HP DLP", "__self__")}            # bloklash oynasi (agentning o'zi)
    kb = make(ctx)
    typ(kb, "12345678")
    kb._handle_key("enter")
    assert kb.poll() == []
