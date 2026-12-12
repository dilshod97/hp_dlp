"""Agent yaxlitligi: kutilmagan to'xtash izi (o'chirilgan vs kompyuter qayta yoqilgan)."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import guard  # noqa: E402


def test_clean_exit_leaves_no_trace(tmp_path):
    m = guard.RunMarker(str(tmp_path))
    assert m.previous_unclean_stop() is None
    m.touch(force=True)
    m.clear()
    assert m.previous_unclean_stop() is None


def test_killed_vs_reboot(tmp_path, monkeypatch):
    m = guard.RunMarker(str(tmp_path))
    now = time.time()
    monkeypatch.setattr(guard, "_boot_time", lambda: now - 3600)        # kompyuter 1 soat oldin yoqilgan
    json.dump({"t": now - 120, "pid": 42}, open(m.path, "w"))           # agent 2 daqiqa oldin "tirik" edi
    e = m.previous_unclean_stop()
    assert e["type"] == "agent" and e["severity"] == "warn" and e["details"]["action"] == "killed"
    assert 100 <= e["details"]["gap_sec"] <= 140
    json.dump({"t": now - 7200, "pid": 42}, open(m.path, "w"))          # yoqilishdan OLDIN — reboot
    e = m.previous_unclean_stop()
    assert e["severity"] == "info" and e["details"]["action"] == "reboot"
