"""VM ichida foydalanuvchi harakatlarini avtomatlashtirish (UI Automation) — HP DLP sinovi uchun.

  python vm_auto.py tg_saved                 — Telegram Air'da Saved Messages'ni ochish (pastga)
  python vm_auto.py tg_text "matn"           — Saved Messages'ga matn yuborish
  python vm_auto.py tg_file C:\\path\\f.docx   — Saved Messages'ga fayl yuborish (bufer orqali)
  python vm_auto.py notepad "matn"           — Notepad'da yozish + Enter
  python vm_auto.py edge URL                 — Edge'da sahifani ochish (manzil satriga yozib)
  python vm_auto.py type "matn"              — faol oynaga yozish
  python vm_auto.py focus_html ID "matn"     — Edge'dagi sahifada id=ID maydoniga bosib yozish
  python vm_auto.py tree                     — faol oynaning qisqa daraxti
"""
import subprocess
import sys
import time

import psutil
import uiautomation as auto

auto.SetGlobalSearchTimeout(5)


def tg_window():
    for w in auto.GetRootControl().GetChildren():
        try:
            if "telegram" in psutil.Process(w.ProcessId).name().lower() and w.ClassName == "Tauri Window":
                return w
        except Exception:
            pass
    raise SystemExit("Telegram oynasi topilmadi")


def activate(w):
    try:
        if w.IsMinimize():
            w.ShowWindow(auto.SW.Restore)
    except Exception:
        pass
    w.SetActive()
    w.SetTopmost(True)
    time.sleep(0.3)
    w.SetTopmost(False)
    time.sleep(0.5)


def fg_process() -> str:
    try:
        return psutil.Process(auto.GetForegroundControl().ProcessId).name().lower()
    except Exception:
        return ""


def require_fg(*procs):
    """XAVFSIZLIK: faol oyna kutilgan dasturga tegishli bo'lmasa — hech narsa yozmaymiz (begona chat/oynaga
    yozib yuborishning oldini olish)."""
    p = fg_process()
    if not any(x in p for x in procs):
        raise SystemExit(f"TO'XTATILDI: faol oyna '{p}', kutilgan {procs} — yozilmaydi")


def saved_open(w) -> bool:
    """Telegram'da hozir AYNAN 'Saved Messages' chati ochiqmi (sarlavha bo'yicha)."""
    mid = by_aid(w, "MiddleColumn", timeout=3)
    if not mid:
        return False
    head = mid.Control(searchDepth=12, Compare=lambda c, d: "fullName" in (c.ClassName or ""))
    return head.Exists(2, 0.2) and (head.Name or "").strip() == "Saved Messages"


def invoke(c):
    """Sichqonchasiz bosish (Invoke) — kursorni joyidan siljitmaydi; bo'lmasa oddiy bosish."""
    try:
        c.GetInvokePattern().Invoke()
        return
    except Exception:
        pass
    try:
        c.GetLegacyIAccessiblePattern().DoDefaultAction()
        return
    except Exception:
        pass
    c.Click(simulateMove=False)


def type_slow(text, interval=0.06):
    auto.SendKeys(text.replace("{", "{{").replace("}", "}}"), interval=interval, waitTime=0.3)


def by_aid(root, aid, timeout=5):
    c = root.Control(searchDepth=40, AutomationId=aid)
    return c if c.Exists(timeout, 0.2) else None


def tg_saved():
    w = tg_window()
    activate(w)
    left = by_aid(w, "LeftColumn")
    item = left.Control(searchDepth=25, Compare=lambda c, d: (c.ClassName or "").startswith("ListItem-button")
                        and "Saved Mess" in (c.Name or ""))
    if not item.Exists(3, 0.2):
        # Ro'yxatda ko'rinmayapti (yangi xabarli chatlar uni pastga surgan) — Telegram qidiruvi orqali ochamiz.
        # Qidiruv maydoniga yozish hech kimga xabar yubormaydi.
        search = by_aid(w, "telegram-search-input", timeout=3)
        if not search:
            raise SystemExit("Saved Messages ro'yxatda ham, qidiruvda ham topilmadi")
        search.SetFocus()
        time.sleep(0.3)
        require_fg("telegram")
        type_slow("Saved Messages")
        time.sleep(2)
        item = left.Control(searchDepth=30, Compare=lambda c, d: (c.ClassName or "").startswith("ListItem-button")
                            and "Saved Mess" in (c.Name or ""))
        if not item.Exists(4, 0.2):
            auto.SendKeys("{Esc}", waitTime=0.5)
            raise SystemExit("Saved Messages qidiruvda ham topilmadi")
    invoke(item)
    time.sleep(1.5)
    # pastga: "Scroll to bottom" tugmasi bo'lsa bosamiz
    mid = by_aid(w, "MiddleColumn")
    btn = mid.ButtonControl(searchDepth=25, Compare=lambda c, d: (c.Name or "").strip().lower() == "go to bottom")
    if btn.Exists(1, 0.2):
        invoke(btn)
        time.sleep(1)
    if not saved_open(w):
        raise SystemExit("TO'XTATILDI: Saved Messages ochilmadi — Telegram'ga hech narsa yozilmaydi")
    print("ok saved")
    return w


def composer(w):
    c = by_aid(w, "editable-message-text")
    if not c:
        raise SystemExit("composer topilmadi")
    return c


def tg_text(text):
    w = tg_saved()
    c = composer(w)
    c.SetFocus()
    time.sleep(0.3)
    require_fg("telegram")
    type_slow(text)
    time.sleep(0.5)
    # Enter'dan OLDIN yana tekshiramiz: chat almashgan bo'lsa — matn o'chiriladi, yuborilmaydi
    if not saved_open(w) or "telegram" not in fg_process():
        auto.SendKeys("{Ctrl}a{Delete}", waitTime=0.5)
        raise SystemExit("TO'XTATILDI: yozish paytida chat/oyna almashdi — xabar yuborilmadi")
    auto.SendKeys("{Enter}", waitTime=1)
    print("ok text")


def set_clipboard_file(path):
    ps = f"Set-Clipboard -Path '{path}'"
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


def tg_file(path):
    w = tg_saved()
    c = composer(w)
    c.SetFocus()
    set_clipboard_file(path)
    time.sleep(0.5)
    require_fg("telegram")
    if not saved_open(w):
        raise SystemExit("TO'XTATILDI: Saved Messages emas — fayl yuborilmaydi")
    auto.SendKeys("{Ctrl}v", waitTime=2)
    # Biriktirma oynasi: "Send" tugmasi
    send = w.ButtonControl(searchDepth=40, Compare=lambda c, d: (c.Name or "").strip().lower() in ("send", "отправить", "yuborish"))
    if not saved_open(w):
        auto.SendKeys("{Esc}", waitTime=0.5)
        raise SystemExit("TO'XTATILDI: chat almashdi — fayl yuborilmadi")
    if send.Exists(6, 0.3):
        invoke(send)
    else:
        auto.SendKeys("{Enter}", waitTime=1)
    time.sleep(2)
    print("ok file")


def kb_split(word_text, tg_text_):
    """Notepad'da yozish (Enter'siz) -> darhol Telegram Saved Messages'ga o'tib yozish + Enter.
    Ikki matn ALOHIDA hodisa (Notepad / Telegram chati) bo'lib tushishi kerak."""
    p = subprocess.Popen(["notepad.exe"])
    time.sleep(2)
    w = auto.WindowControl(searchDepth=1, Compare=lambda c, d: c.ProcessId == p.pid or "Notepad" in (c.Name or ""))
    if w.Exists(5, 0.3):
        activate(w)
    require_fg("notepad")
    type_slow(word_text)                      # Enter YO'Q, kutish YO'Q
    tw = tg_saved()
    c = composer(tw)
    c.SetFocus()
    time.sleep(0.3)
    require_fg("telegram")
    type_slow(tg_text_)
    if not saved_open(tw) or "telegram" not in fg_process():
        auto.SendKeys("{Ctrl}a{Delete}", waitTime=0.5)
        raise SystemExit("TO'XTATILDI: chat almashdi — xabar yuborilmadi")
    auto.SendKeys("{Enter}", waitTime=1)
    print("ok kb_split")


def unlock_code(code):
    """Bloklash oynasidagi kod maydoniga kodni yozib Enter (xodim kod kiritgandek)."""
    w = None
    for c in auto.GetRootControl().GetChildren():
        if (c.Name or "") == "HP DLP" and "Tk" in (c.ClassName or ""):
            w = c
            break
    if not w:
        raise SystemExit("Bloklash oynasi topilmadi")
    # Tk vidjetlari UI Automation'da ko'rinmaydi: oynani faollashtiramiz — kod maydoni o'zi fokusda.
    # Bloklash oynasi fokusda bo'lmasa birinchi tugma yutiladi va fokus qaytariladi — shuning uchun avval Shift.
    activate(w)
    auto.SendKeys("{Shift}", waitTime=1)
    # Kod FAQAT bloklash oynasi faol bo'lsa yoziladi (boshqa joyga — masalan Telegram'ga — tushmasin)
    if auto.GetForegroundControl().NativeWindowHandle != w.NativeWindowHandle:
        raise SystemExit("TO'XTATILDI: bloklash oynasi faol emas — kod yozilmadi")
    auto.SendKeys(code + "{Enter}", interval=0.08, waitTime=1)
    print("ok kod yuborildi")


def notepad(text):
    p = subprocess.Popen(["notepad.exe"])
    time.sleep(2)
    w = auto.WindowControl(searchDepth=1, Compare=lambda c, d: c.ProcessId == p.pid or "Notepad" in (c.Name or ""))
    if w.Exists(5, 0.3):
        activate(w)
    require_fg("notepad")
    type_slow(text)
    auto.SendKeys("{Enter}", waitTime=1)
    print("ok notepad", p.pid)


def _edge_windows():
    return {w.NativeWindowHandle: w for w in auto.GetRootControl().GetChildren()
            if w.ClassName == "Chrome_WidgetWin_1" and "Edge" in (w.Name or "")}


def edge(url):
    """Yangi Edge oynasida ochadi va uni FAOL qiladi (fon jarayonidan ochilgan oyna orqada qolmasin)."""
    before = set(_edge_windows())
    subprocess.Popen(["cmd", "/c", "start", "msedge", "--new-window", url])
    new = None
    for _ in range(30):
        time.sleep(0.5)
        cur = _edge_windows()
        fresh = [w for h, w in cur.items() if h not in before]
        if fresh:
            new = fresh[0]
            break
    time.sleep(3)
    if new:
        activate(new)
    print("ok edge", "faol" if new else "yangi oyna topilmadi")


def focus_html(elem_id, text):
    """Edge'dagi sahifada id bo'yicha input'ga bosib yozadi (parol/OTP sinovi)."""
    edge_w = None
    for w in auto.GetRootControl().GetChildren():
        if w.ClassName == "Chrome_WidgetWin_1" and "parol sinovi" in (w.Name or ""):
            edge_w = w
            break
    if not edge_w:
        raise SystemExit("Edge oynasi yo'q")
    activate(edge_w)
    el = by_aid(edge_w, elem_id, timeout=8)
    if not el:
        raise SystemExit(f"#{elem_id} topilmadi")
    el.SetFocus()
    time.sleep(0.8)
    require_fg("msedge")
    type_slow(text)
    time.sleep(1.5)
    print("ok typed into", elem_id)


def tree():
    w = auto.GetForegroundControl()
    def walk(c, d):
        if d > 6:
            return
        print("  " * d, c.ControlTypeName, repr(c.ClassName)[:40], repr(c.AutomationId)[:30], repr((c.Name or "")[:30]))
        for ch in c.GetChildren():
            walk(ch, d + 1)
    walk(w, 0)


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    {"tg_saved": tg_saved, "tg_text": tg_text, "tg_file": tg_file, "notepad": notepad, "kb_split": kb_split, "unlock_code": unlock_code, "edge": edge,
     "type": lambda t: type_slow(t), "keys": lambda k: auto.SendKeys(k, waitTime=1), "focus_html": focus_html, "tree": tree,
     "close_notepad": lambda: subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)}[cmd](*args)
