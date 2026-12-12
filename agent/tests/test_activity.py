"""Faoliyat izlari: dastur ochildi/yopildi (ilova darajasida, shovqinsiz), qulf va faolsiz davrlar."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collectors.activity import ProcessActivity, SessionActivity  # noqa: E402


def P(pid, name, t=100.0):
    return {"pid": pid, "name": name, "exe": f"C:\\\\{name}", "create_time": t}


def test_process_started_stopped_app_level():
    procs = [P(1, "explorer.exe"), P(2, "conhost.exe")]
    pa = ProcessActivity(list_procs=lambda: procs)
    assert pa.poll() == []                                    # bazaviy holat
    procs += [P(3, "WINWORD.EXE"), P(4, "msedge.exe"), P(5, "msedge.exe"), P(6, "Taskmgr.exe"), P(7, "dllhost.exe")]
    out = {(e["details"]["action"], e["app"], e["severity"]) for e in pa.poll()}
    assert out == {("started", "WINWORD.EXE", "info"), ("started", "msedge.exe", "info"),
                   ("started", "Taskmgr.exe", "warn")}           # brauzer bir marta, shovqin yo'q, Task Manager — warn
    procs[:] = [p for p in procs if p["pid"] != 4]               # brauzerning bitta jarayoni yopildi — ilova hali ochiq
    assert pa.poll() == []
    procs[:] = [p for p in procs if p["name"] not in ("msedge.exe", "WINWORD.EXE")]
    out = {(e["details"]["action"], e["app"]) for e in pa.poll()}
    assert out == {("stopped", "msedge.exe"), ("stopped", "WINWORD.EXE")}


def test_lock_and_idle():
    st = {"locked": False, "idle": 0.0, "now": 1000.0}
    sa = SessionActivity(is_locked=lambda: st["locked"], idle=lambda: st["idle"], clock=lambda: st["now"])
    assert sa.poll() == []
    st.update(locked=True, now=1010)
    assert [e["details"]["action"] for e in sa.poll()] == ["locked"]
    st.update(locked=False, now=1130)
    ev = sa.poll()
    assert ev[0]["details"] == {"action": "unlocked", "locked_sec": 120}
    st.update(idle=400, now=1600)                                # 400 s harakatsiz
    assert sa.poll() == []
    st.update(idle=1, now=1700)                                  # qaytdi
    ev = sa.poll()
    assert ev[0]["details"]["action"] == "idle" and ev[0]["details"]["idle_sec"] == 500
