"""HP DLP smoke-test: haqiqiy agent (exe yoki python) serverga ma'lumot yetkazdimi — API orqali tekshiradi.

Foydalanish:
  python check.py --base http://127.0.0.1:8000 --marker ABC123 --expect-version 0.6.3 [--ocr] [--timeout 240]

Natija: jadval (stdout), JSON hisobot (--report), GitHub Actions bo'lsa — Step Summary.
Biror majburiy tekshiruv FAIL bo'lsa — exit 1. WARN — ma'lumot uchun (muhit cheklovi).
"""
import argparse
import atexit
import json
import traceback
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

P = argparse.ArgumentParser()
P.add_argument("--base", default="http://127.0.0.1:8000")
P.add_argument("--user", default="admin")
P.add_argument("--password", default="admin123")
P.add_argument("--marker", required=True)
P.add_argument("--expect-version", default="")
P.add_argument("--ocr", action="store_true", help="tesseract bor: skan PDF OCR majburiy tekshiriladi")
P.add_argument("--timeout", type=int, default=240)
P.add_argument("--report", default="smoke-report.json")
A = P.parse_args()

results: list[dict] = []


GH = os.environ.get("GITHUB_ACTIONS") == "true"


def add(name, status, detail=""):
    results.append({"check": name, "status": status, "detail": str(detail)[:300]})
    print(f"[{status:4}] {name}: {detail}", flush=True)
    if GH and status in ("FAIL", "WARN"):
        # Annotatsiya — log'ga kirmasdan ham (login'siz) GitHub sahifasida ko'rinadi
        level = "error" if status == "FAIL" else "warning"
        msg = str(detail).replace("%", "%25").replace("\r", "").replace("\n", "%0A")[:500]
        print(f"::{level} title=Smoke: {name}::{msg}", flush=True)


def write_report():
    """Har qanday holatda (erta chiqish, xato) hisobot va Step Summary yoziladi."""
    fails = [r for r in results if r["status"] == "FAIL"]
    try:
        with open(A.report, "w", encoding="utf-8") as f:
            json.dump({"marker": A.marker, "results": results, "failed": len(fails)}, f, ensure_ascii=False, indent=2)
    except OSError:
        pass
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        icon = {"PASS": "✅", "FAIL": "❌", "WARN": "⚠️"}
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"## HP DLP — haqiqiy agent smoke-test ({'MUVAFFAQIYATLI' if not fails else f'{len(fails)} ta XATO'})\n\n")
            f.write("| | Tekshiruv | Tafsilot |\n|---|---|---|\n")
            for r in results:
                f.write(f"| {icon[r['status']]} | {r['check']} | {r['detail'].replace('|', '/')} |\n")
    print(f"\nJami: {len(results)} tekshiruv, {len(fails)} FAIL, {sum(r['status'] == 'WARN' for r in results)} WARN")


atexit.register(write_report)


def _crash(exc_type, exc, tb):
    add("Tekshiruv skripti xatosi", "FAIL", "".join(traceback.format_exception(exc_type, exc, tb))[-400:])
    sys.exit(1)


sys.excepthook = _crash


def http(path, token=None, method="GET", body=None, raw=False):
    hdr = {"Content-Type": "application/json"}
    if token:
        hdr["Authorization"] = "Bearer " + token
    req = urllib.request.Request(A.base + path, method=method, headers=hdr,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
            return r.status, (data if raw else json.loads(data or b"null"))
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception as e:  # noqa: BLE001
        return 0, str(e)


def wait_for(fn, timeout, every=5):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = fn()
        if last:
            return last
        time.sleep(every)
    return last


# 1) Server
st = wait_for(lambda: http("/health")[0] == 200, 60, 2)
add("Server ishlayapti (/health)", "PASS" if st else "FAIL")
if not st:
    sys.exit(1)

code, tok = http("/api/v1/auth/login", method="POST", body={"username": A.user, "password": A.password})
tok = (tok or {}).get("token") if code == 200 else None
add("Panelga kirish (login)", "PASS" if tok else "FAIL", code)
if not tok:
    sys.exit(1)

# 2) Agent ro'yxatdan o'tdimi
def agent_seen():
    c, d = http("/api/v1/agents?limit=50", tok)
    return d["items"] if c == 200 and d and d["items"] else None

agents = wait_for(agent_seen, 120)
if agents:
    a = agents[0]
    add("Agent ro'yxatdan o'tdi", "PASS", f"{a['hostname']} · {a.get('os_name')} · v{a.get('agent_version')}")
    if A.expect_version:
        add("Agent versiyasi", "PASS" if a.get("agent_version") == A.expect_version else "FAIL",
            f"kutilgan {A.expect_version}, kelgan {a.get('agent_version')}")
else:
    add("Agent ro'yxatdan o'tdi", "FAIL", "120 s ichida agent ko'rinmadi")

# 3) Hodisalar oqimi
def events_seen():
    c, d = http("/api/v1/stats/event-types?hours=24", tok)
    return d if c == 200 and d else None

et = wait_for(events_seen, 90)
add("Hodisalar kelmoqda", "PASS" if et else "FAIL",
    ", ".join(f"{x['type']}={x['count']}" for x in (et or [])) or "hodisa yo'q")

# 4) Fayllar ushlandi, hujjat matni o'qildi
expected = {"ariza.docx": "docx", "xarita.xlsx": "xlsx", "matnli.pdf": "pdf", "skan.pdf": "ocr-pdf"}

def files_seen():
    c, d = http("/api/v1/files?" + urllib.parse.urlencode({"limit": 50, "q": A.marker}), tok)
    if c != 200 or not d:
        return None
    names = {f["filename"]: f for f in d["items"]}
    got = [k for k in expected if any(n.endswith(k) for n in names)]
    return names if len(got) >= 3 else None

files = wait_for(files_seen, A.timeout) or {}
if not files:   # oxirgi holat
    c, d = http("/api/v1/files?" + urllib.parse.urlencode({"limit": 50, "q": A.marker}), tok)
    files = {f["filename"]: f for f in (d or {}).get("items", [])}

for suffix, method in expected.items():
    f = next((v for n, v in files.items() if n.endswith(suffix)), None)
    soft = suffix == "skan.pdf" and not A.ocr
    if not f:
        add(f"Fayl ushlandi: {suffix}", "WARN" if soft else "FAIL", "server'ga kelmadi")
        continue
    add(f"Fayl ushlandi: {suffix}", "PASS", f"{f['size']} bayt · kanal={f.get('channel')}")
    ok = f.get("extract_method") == method
    add(f"Hujjat matni o'qildi: {suffix}", "PASS" if ok else ("WARN" if soft else "FAIL"),
        f"usul={f.get('extract_method')} (kutilgan {method})" + (" — runner'da tesseract yo'q" if soft and not ok else ""))
    if suffix != "skan.pdf" or ok:
        add(f"DLP aniqladi (maxfiy): {suffix}", "PASS" if f.get("severity") == "crit" else "FAIL", f"daraja={f.get('severity')}")

# 5) Global qidiruv hujjat ICHIDAN
c, d = http("/api/v1/search?" + urllib.parse.urlencode({"q": f"ARIZA {A.marker}", "limit": 5}), tok)
hit = next((x for x in (d or {}).get("items", []) if x.get("source") == "file"), None) if c == 200 else None
add("Global qidiruv hujjat ichidan topdi", "PASS" if hit and hit.get("snippet") else "FAIL",
    (hit or {}).get("snippet") or f"http {c}")

# 6) Yuklab olish (token bilan) — hajm mos
any_file = next(iter(files.values()), None)
if any_file:
    c, body = http(f"/api/v1/files/{any_file['id']}/download", tok, raw=True)
    add("Faylni yuklab olish (token bilan)", "PASS" if c == 200 and len(body or b"") == any_file["size"] else "FAIL",
        f"http {c}, {len(body or b'')} / {any_file['size']} bayt")
    # 7) Xavfsizlik: tokensiz kirish yopiqmi
    c1, _ = http(f"/api/v1/files/{any_file['id']}/download")
    add("Xavfsizlik: tokensiz yuklab olish taqiqlangan", "PASS" if c1 in (401, 403) else "FAIL", f"http {c1}")
    # Media faqat imzolangan qisqa muddatli havola orqali: imzosiz/buzilgan imzo/eski ochiq yo'l — rad
    url = any_file["url"]
    path = url.split("?")[0]
    c_unsigned, _ = http(path, raw=True)
    c_tampered, _ = http(url[:-3] + "AAA", raw=True)
    old_path = "/media/" + path.split("/api/v1/media/")[-1]
    c_old, _ = http(old_path, raw=True)
    c_signed, _ = http(url, raw=True)
    ok = c_unsigned in (401, 403) and c_tampered in (401, 403) and c_old in (401, 403, 404) and c_signed == 200
    add("Xavfsizlik: media faqat imzolangan havola orqali", "PASS" if ok else "FAIL",
        f"imzosiz={c_unsigned}, buzilgan={c_tampered}, eski /media={c_old}, imzoli={c_signed}")
c3, _ = http("/api/v1/events?limit=1")
add("Xavfsizlik: API tokensiz yopiq", "PASS" if c3 in (401, 403) else "FAIL", f"http {c3}")

# 8) Skrinshot (CI runner'da ekran bo'lmasligi mumkin — ma'lumot uchun)
c, d = http("/api/v1/screenshots?limit=1", tok)
n = (d or {}).get("total", 0) if c == 200 else 0
add("Skrinshot olindi", "PASS" if n else "WARN", f"{n} ta" + ("" if n else " — CI runner'da interaktiv ekran yo'q bo'lishi mumkin"))

# --- Natija (hisobotni atexit yozadi) ---
sys.exit(1 if any(r["status"] == "FAIL" for r in results) else 0)
