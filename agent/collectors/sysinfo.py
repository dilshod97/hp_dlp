"""Qurilma ma'lumotlari (inventar): protsessor, xotira, disk, Windows nashri, ishlab turgan vaqti, model, seriya, IP.

Admin panelda kompyuterlarni hisobga olish va muammoni tez topish uchun. Og'ir qismlar (model/seriya — WMI)
bir marta o'qilib keshlanadi; tez o'zgaradiganlar (bo'sh disk, uptime) har so'rovda yangilanadi.
"""
import logging
import platform
import socket
import time

log = logging.getLogger("agent.sysinfo")

_STATIC: dict | None = None


def _static() -> dict:
    global _STATIC
    if _STATIC is not None:
        return _STATIC
    info: dict = {"cpu": platform.processor() or "", "arch": platform.machine()}
    try:
        import psutil
        info["cores"] = psutil.cpu_count(logical=True)
        info["ram_gb"] = round(psutil.virtual_memory().total / 2**30, 1)
    except Exception:  # noqa: BLE001
        pass
    if platform.system() == "Windows":
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion")
            val = lambda n: winreg.QueryValueEx(k, n)[0]  # noqa: E731
            build = int(val("CurrentBuildNumber"))
            name = val("ProductName")
            if build >= 22000:                     # registr Windows 11'ni ham "Windows 10" deydi
                name = name.replace("Windows 10", "Windows 11")
            info["os"] = f"{name} {val('DisplayVersion')} (build {build}.{val('UBR')})"
        except Exception:  # noqa: BLE001
            pass
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            info["cpu"] = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except Exception:  # noqa: BLE001
            pass
        try:
            import wmi
            c = wmi.WMI()
            cs = c.Win32_ComputerSystem()[0]
            info["vendor"], info["model"] = (cs.Manufacturer or "").strip(), (cs.Model or "").strip()
            info["serial"] = (c.Win32_BIOS()[0].SerialNumber or "").strip()
        except Exception as e:  # noqa: BLE001
            log.debug("WMI o'qilmadi: %s", e)
    _STATIC = {k: v for k, v in info.items() if v not in (None, "")}
    return _STATIC


def collect() -> dict:
    out = dict(_static())
    try:
        import os

        import psutil
        root = os.environ.get("SystemDrive", "C:") + "\\" if platform.system() == "Windows" else "/"
        du = psutil.disk_usage(root)
        out["disk_total_gb"] = round(du.total / 2**30)
        out["disk_free_gb"] = round(du.free / 2**30)
        out["uptime_h"] = round((time.time() - psutil.boot_time()) / 3600, 1)
        ips = []
        for name, addrs in psutil.net_if_addrs().items():
            for a in addrs:
                if a.family == socket.AF_INET and not a.address.startswith(("127.", "169.254.")):
                    ips.append(a.address)
        out["ips"] = sorted(set(ips))[:8]
    except Exception:  # noqa: BLE001
        pass
    return out
