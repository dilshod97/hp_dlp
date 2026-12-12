"""Masofadan bloklash (agent): holat diskda saqlanadi, kod bilan ochish, ochilgan seq qayta bloklanmaydi."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import lockscreen  # noqa: E402


class FakeWin:
    def __init__(self, ctl):
        self.alive, self.shown = True, True

    def start(self):
        pass

    def refresh(self):
        pass

    def close(self):
        self.alive = False


def make(tmp_path, reports):
    lockscreen._LockWindow = FakeWin                      # Tk'siz
    return lockscreen.LockController(str(tmp_path), "uid-12345678", lambda *a, **k: reports.append((a, k)))


def test_lock_persist_and_code(tmp_path):
    reports = []
    ctl = make(tmp_path, reports)
    h = lockscreen.code_hash("uid-12345678", "12345678")
    ctl.apply({"screen": True, "isolate": False, "seq": 3, "message": "Bloklandi", "code_hash": h})
    assert ctl._ui and ctl._ui.alive and reports[-1][0] == (3, "applied")
    # agent qayta ishga tushdi (o'ldirildi/qayta yuklandi) — server bo'lmasa ham bloklash qaytadi
    again = make(tmp_path, [])
    assert again.state["screen"] and again._ui and again._ui.alive
    # noto'g'ri kod / to'g'ri kod
    assert again.try_code("00000000") is False and again._ui.alive
    assert again.try_code("12345678") is True and again._ui is None
    # server hali "bloklangan" deyapti (aloqa yo'q edi) — shu seq qayta bloklanmaydi
    again.apply({"screen": True, "seq": 3, "code_hash": h})
    assert again._ui is None
    # yangi bloklash (seq=4) — qayta bloklanadi; paneldan ochilsa — yopiladi
    again.apply({"screen": True, "seq": 4, "code_hash": h})
    assert again._ui and again._ui.alive
    again.apply({"screen": False, "seq": 4})
    assert again._ui is None and not again.state.get("screen")
