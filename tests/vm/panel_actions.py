"""VM sinovi: panel (admin) harakatlari — API orqali.

  python3 tests/vm/panel_actions.py live [kadr.jpg]        — jonli kuzatuvni ochib 2 kadr oladi
  python3 tests/vm/panel_actions.py transfer "F.I.Sh."     — VM kompyuterini yangi xodimga o'tkazadi
  python3 tests/vm/panel_actions.py lock screen|isolate|both — bloklaydi, ochish kodini ~/.hp-dlp-vmtest/unlock_code ga yozadi
  python3 tests/vm/panel_actions.py unlock                   — paneldan ochadi
  python3 tests/vm/panel_actions.py status                   — bloklash holati
"""
import json
import os
import sys
import time
import urllib.request

BASE = os.environ.get("HP_BASE", "http://10.211.55.2:8050")
STATE = os.environ.get("HP_VMTEST_DIR", os.path.expanduser("~/.hp-dlp-vmtest"))
env = dict(line.strip().split("=", 1) for line in open(os.path.join(STATE, "secrets.env")) if "=" in line)


def call(path, method="GET", tok=None, body=None):
    r = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                               headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + tok} if tok else {})})
    with urllib.request.urlopen(r, timeout=20) as resp:
        return resp.status, resp.headers, resp.read()


tok = json.loads(call("/api/v1/auth/login", "POST", body={"username": "admin", "password": env["ADMIN_PASSWORD"]})[2])["token"]
agent = json.loads(call("/api/v1/agents?limit=5", tok=tok)[2])["items"][0]
cmd = sys.argv[1]

if cmd == "live":
    call(f"/api/v1/live/{agent['id']}/start", "POST", tok)
    t0, seq, n = time.time(), 0, 0
    while time.time() - t0 < 20 and n < 2:
        st, h, data = call(f"/api/v1/live/{agent['id']}/frame?after={seq}", tok=tok)
        if st == 200:
            seq, n = int(h.get("x-frame-seq")), n + 1
            if len(sys.argv) > 2:
                open(sys.argv[2], "wb").write(data)
        time.sleep(0.4)
    call(f"/api/v1/live/{agent['id']}/stop", "POST", tok)
    print(f"jonli kadrlar: {n}")
elif cmd == "transfer":
    st, _, data = call(f"/api/v1/agents/{agent['id']}/transfer", "POST", tok, {
        "new_employee": {"full_name": sys.argv[2], "position": "Sinov"}, "reason": "VM sinovi: xodim almashdi",
        "deactivate_previous": True})
    print("o'tkazildi:", json.loads(data))
elif cmd == "lock":
    mode = sys.argv[2] if len(sys.argv) > 2 else "screen"
    body = {"screen": mode in ("screen", "both"), "isolate": mode in ("isolate", "both"),
            "reason": f"VM sinovi: {mode} bloklash"}
    res = json.loads(call(f"/api/v1/agents/{agent['id']}/lock", "POST", tok, body)[2])
    with open(os.path.join(STATE, "unlock_code"), "w") as f:
        f.write(res["unlock_code"])
    print("bloklandi seq=", res["seq"])
elif cmd == "unlock":
    print(json.loads(call(f"/api/v1/agents/{agent['id']}/unlock", "POST", tok)[2]))
elif cmd == "status":
    a = json.loads(call("/api/v1/agents?limit=5", tok=tok)[2])["items"][0]
    print({k: a.get(k) for k in ("lock_screen", "lock_isolate", "lock_applied_at", "lock_by")})
