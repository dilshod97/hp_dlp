"""Tarmoqdan ajratish (izolyatsiya) — SYSTEM huquqli yordamchi: `hp-dlp-agent.exe --guard`.

protect.ps1 (administrator) o'rnatadi:
  - exe nusxasi: C:\\Program Files\\HP-DLP\\hp-dlp-agent.exe (oddiy foydalanuvchi o'zgartira olmaydi — SYSTEM
    foydalanuvchi yozadigan papkadagi faylni ishga tushirmasligi kerak);
  - sozlama: C:\\ProgramData\\HP-DLP\\guard.json {server_url, api_key, agent_uid} (faqat SYSTEM/Administratorlar);
  - "\\HP DLP\\Guard" vazifasi: SYSTEM, kompyuter yoqilganda + har daqiqa (bitta nusxa).
Ish: har 5 s da serverdan holatni so'raydi; isolate=True bo'lsa Windows Firewall'da barcha chiquvchi aloqa
yopiladi, faqat DLP serveri (va DNS/DHCP) ochiq qoladi. Holat diskda saqlanadi — server bilan aloqa yo'q bo'lsa
ham izolyatsiya saqlanadi. Ochilganda oldingi firewall sozlamasi tiklanadi.
"""
import json
import logging
import os
import socket
import subprocess
import time
import urllib.parse

import requests

log = logging.getLogger("agent.guard")

PD = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "HP-DLP")
CFG = os.path.join(PD, "guard.json")
STATE = os.path.join(PD, "isolation.json")
RULE = "HP-DLP izolyatsiya: DLP serveri"
RULE_DNS = "HP-DLP izolyatsiya: DNS/DHCP"
POLL_SEC = 5
PRINT_STATE = os.path.join(PD, "print.json")
PRINT_LOG = "Microsoft-Windows-PrintService/Operational"


def enable_print_log():
    """Windows chop etish jurnalini yoqadi (standart holatda o'chiq) — har chop etish (hodisa 307) yoziladi."""
    _ps(f"wevtutil sl {PRINT_LOG} /e:true")


def new_print_jobs() -> tuple[list[dict], int]:
    """Oxirgi tekshiruvdan keyin chop etilgan hujjatlar (hodisa 307: hujjat, egasi, printer, hajm, sahifalar)."""
    st = _load(PRINT_STATE, None)
    cmd = (f"$e = @(Get-WinEvent -FilterHashtable @{{LogName='{PRINT_LOG}'; Id=307}} -MaxEvents 100 "
           f"-ErrorAction SilentlyContinue); "
           "@($e | ForEach-Object { [pscustomobject]@{id=$_.RecordId; t=$_.TimeCreated.ToUniversalTime().ToString('o'); "
           "p=@($_.Properties | ForEach-Object { [string]$_.Value })} }) | ConvertTo-Json -Depth 3 -Compress")
    rc, out = _ps(cmd)
    if rc != 0 or not out.strip():
        rows = []
    else:
        try:
            rows = json.loads(out)
            rows = rows if isinstance(rows, list) else [rows]
        except ValueError:
            rows = []
    top = max([r.get("id", 0) for r in rows] + [0])
    if st is None:                       # birinchi ishga tushish — bazaviy holat (eski jurnal yuborilmaydi)
        _save(PRINT_STATE, {"last": top})
        return [], top
    last = st.get("last", 0)
    fresh = sorted((r for r in rows if r.get("id", 0) > last), key=lambda r: r["id"])
    out_ev = []
    for r in fresh:
        p = (r.get("p") or []) + [""] * 8
        doc, owner, client, printer, port, size, pages = p[1], p[2], p[3], p[4], p[5], p[6], p[7]
        out_ev.append({"type": "print", "channel": "print", "severity": "info", "app": "spooler",
                       "title": f"Chop etildi: {doc or '?'}", "text": doc or None, "occurred_at": r.get("t"),
                       "details": {"action": "printed", "printer": printer, "port": port, "owner": owner,
                                   "client": client, "pages": _int(pages), "bytes": _int(size), "job_id": p[0]}})
    return out_ev, top


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _ps(cmd: str) -> tuple[int, str]:
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                       capture_output=True, text=True, timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, (r.stdout + r.stderr).strip()


def _load(path, default):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:   # PowerShell 5 BOM bilan yozishi mumkin
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception as e:  # noqa: BLE001
        log.error("%s o'qilmadi: %s", path, e)
        return default


def _save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _server_ips(server_url: str) -> list[str]:
    host = urllib.parse.urlparse(server_url).hostname or ""
    try:
        return sorted({ai[4][0] for ai in socket.getaddrinfo(host, None, socket.AF_INET)})
    except OSError:
        return [host] if host else []


def isolate_on(server_url: str) -> str:
    st = _load(STATE, {})
    if st.get("on"):
        return "allaqachon"
    # Oldingi sozlamani eslab qolamiz (ochilganda tiklash uchun)
    _, prev = _ps("Get-NetFirewallProfile | ForEach-Object { \"$($_.Name)=$($_.DefaultOutboundAction)|$($_.Enabled)\" }")
    ips = _server_ips(server_url)
    port = urllib.parse.urlparse(server_url).port or (443 if server_url.startswith("https") else 80)
    cmds = [
        f"Remove-NetFirewallRule -DisplayName '{RULE}' -ErrorAction SilentlyContinue",
        f"Remove-NetFirewallRule -DisplayName '{RULE_DNS}' -ErrorAction SilentlyContinue",
        f"New-NetFirewallRule -DisplayName '{RULE}' -Direction Outbound -Action Allow -Protocol TCP "
        f"-RemoteAddress {','.join(ips)} -RemotePort {port} | Out-Null",
        f"New-NetFirewallRule -DisplayName '{RULE_DNS}' -Direction Outbound -Action Allow -Protocol UDP "
        f"-RemotePort 53,67,68 | Out-Null",
        "Set-NetFirewallProfile -All -Enabled True -DefaultOutboundAction Block",
    ]
    rc, out = _ps("; ".join(cmds))
    if rc != 0:
        raise RuntimeError(out[:300])
    _save(STATE, {"on": True, "prev": prev, "since": time.time()})
    return f"yoqildi (ruxsat: {','.join(ips)}:{port})"


def isolate_off() -> str:
    st = _load(STATE, {})
    if not st.get("on"):
        return "allaqachon o'chiq"
    restore = []
    for line in (st.get("prev") or "").splitlines():
        try:
            name, rest = line.strip().split("=", 1)
            action, enabled = rest.split("|")
        except ValueError:
            continue
        action = "Allow" if action in ("NotConfigured", "Allow", "") else action
        restore.append(f"Set-NetFirewallProfile -Name {name} -DefaultOutboundAction {action} -Enabled {enabled}")
    if not restore:
        restore = ["Set-NetFirewallProfile -All -DefaultOutboundAction Allow"]
    rc, out = _ps("; ".join(restore + [
        f"Remove-NetFirewallRule -DisplayName '{RULE}' -ErrorAction SilentlyContinue",
        f"Remove-NetFirewallRule -DisplayName '{RULE_DNS}' -ErrorAction SilentlyContinue"]))
    if rc != 0:
        raise RuntimeError(out[:300])
    _save(STATE, {"on": False})
    return "o'chirildi"


# --- USB/olib yuriladigan disklarga YOZISHNI bloklash (faqat o'qish) ---
# HKLM\SYSTEM\CurrentControlSet\Control\StorageDevicePolicies\WriteProtect=1 -> barcha olib yuriladigan
# disklar faqat o'qiladi (nusxa ko'chirib bo'lmaydi). SYSTEM huquqi kerak (guard'да bor). Yangi ulanган
# qurilmaларда darhol ishlaydi; ulanган qurilma qayta ulanганда amal qiladi.
_SDP_KEY = r"SYSTEM\CurrentControlSet\Control\StorageDevicePolicies"


def usb_block_state() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _SDP_KEY) as k:
            return bool(winreg.QueryValueEx(k, "WriteProtect")[0])
    except OSError:
        return False


def _set_usb_block(on: bool) -> None:
    import winreg
    k = winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, _SDP_KEY, 0, winreg.KEY_SET_VALUE)
    try:
        winreg.SetValueEx(k, "WriteProtect", 0, winreg.REG_DWORD, 1 if on else 0)
    finally:
        winreg.CloseKey(k)


def usb_block_on() -> None:
    _set_usb_block(True)
    log.warning("USB/olib yuriladigan disklarga yozish BLOKLANDI (faqat o'qish)")


def usb_block_off() -> None:
    _set_usb_block(False)
    log.info("USB yozuv bloki olib tashlandi")


def run_guard():
    """SYSTEM yordamchi sikli (bitta nusxa)."""
    from core.guard import single_instance
    if not single_instance("Global\\HP-DLP-Guard"):
        return
    cfg = _load(CFG, None)
    if not cfg:
        log.error("guard.json topilmadi yoki buzuq: %s", CFG)
        return
    s = requests.Session()
    s.headers.update({"X-API-Key": cfg["api_key"]})
    base, uid = cfg["server_url"].rstrip("/"), cfg["agent_uid"]
    log.info("Guard ishga tushdi (izolyatsiya holati: %s)", _load(STATE, {}).get("on", False))
    enable_print_log()
    last_print = 0.0
    while True:
        # Chop etilgan hujjatlar (har ~10 s) — SYSTEM jurnalidan, xodim o'chira olmaydi
        if time.time() - last_print >= 10:
            last_print = time.time()
            try:
                jobs, top = new_print_jobs()
                if jobs:
                    r = s.post(f"{base}/api/v1/ingest/events", json={"agent_uid": uid, "events": jobs}, timeout=15)
                    if r.ok:              # faqat server qabul qilgandan keyin — aks holda keyingi safar qayta
                        _save(PRINT_STATE, {"last": top})
                        log.info("%d ta chop etish hodisasi yuborildi", len(jobs))
            except Exception as e:  # noqa: BLE001
                log.warning("chop etish jurnali o'qilmadi: %s", e)
        try:
            r = s.get(f"{base}/api/v1/ingest/live", params={"agent_uid": uid}, timeout=8)
            ctl = r.json().get("control", {}) if r.ok else None
        except Exception:  # noqa: BLE001
            ctl = None              # server bilan aloqa yo'q — joriy holat saqlanadi
        if ctl is not None:
            want = bool(ctl.get("isolate"))
            have = bool(_load(STATE, {}).get("on"))
            try:
                if want and not have:
                    res = isolate_on(base)
                    log.warning("Tarmoqdan ajratish %s", res)
                    _report(s, base, uid, ctl.get("seq", 0), "applied", f"tarmoq: {res}")
                elif not want and have:
                    log.info("Tarmoqdan ajratish %s", isolate_off())
            except Exception as e:  # noqa: BLE001
                log.error("Izolyatsiya xatosi: %s", e)
                _report(s, base, uid, ctl.get("seq", 0), "apply_failed", f"tarmoq: {e}"[:300])
            # USB/olib yuriladigan disklarga yozishni bloklash (DLP siyosati block_usb)
            try:
                want_usb = bool(ctl.get("block_usb"))
                if want_usb != usb_block_state():
                    usb_block_on() if want_usb else usb_block_off()
            except Exception as e:  # noqa: BLE001
                log.error("USB blok xatosi: %s", e)
        time.sleep(POLL_SEC)


def _report(s, base, uid, seq, state, detail):
    try:
        s.post(f"{base}/api/v1/ingest/lock-report", json={"agent_uid": uid, "seq": seq, "state": state,
                                                          "detail": detail}, timeout=8)
    except Exception:  # noqa: BLE001
        pass
