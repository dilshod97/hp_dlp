"""Agentni avtomatik yangilash.

Serverdan eng yangi versiyani so'raydi; yangiroq bo'lsa, exe'ni yuklab,
SHA256 va VENDOR IMZOSINI (Ed25519) tekshirib, o'zini almashtiradi va qayta ishga tushadi.

Xavfsizlik: imzo agentga JOYLANGAN ochiq kalit (RELEASE_PUBKEY_B64) bilan tekshiriladi.
Server buzilsa yoki tarmoqda aloqa o'rtada tutilsa ham — vendor maxfiy kalitisiz
soxta exe o'rnatilmaydi. Kalit joylanmagan bo'lsa — avtomatik yangilanish O'CHIQ (xavfsiz standart).

Faqat PyInstaller bilan .exe qilingan Windows agentda haqiqiy almashtirish bo'ladi.
Boshqa holatda (dev/mock) faqat "yangilanish bor" deb log yoziladi.
"""
import hashlib
import logging
import os
import subprocess
import sys

log = logging.getLogger("agent.updater")

# Vendor reliz imzolash kalitining OCHIQ qismi (base64, 32 bayt). Build paytida exe ICHIGA joylanadi:
# agent/release_pubkey.txt (tools/license_mint.py genkey -> public.b64; repoga qo'shilmaydi) +
# PyInstaller --add-data. Bo'sh bo'lsa avtomatik yangilanish ishlamaydi.
RELEASE_PUBKEY_B64 = ""

IS_FROZEN = getattr(sys, "frozen", False)
IS_WINDOWS = sys.platform.startswith("win")

_PROTECTED_WARNED = False


def _ver_tuple(v: str) -> tuple:
    try:
        return tuple(int(x) for x in v.strip().split("."))
    except Exception:  # noqa: BLE001
        return (0,)


def cleanup_old() -> None:
    """Oldingi yangilanishdan qolgan .old faylni o'chiradi."""
    if not IS_FROZEN:
        return
    old = sys.executable + ".old"
    try:
        if os.path.exists(old):
            os.remove(old)
    except OSError:
        pass


def _pubkey() -> str:
    """Exe ichiga joylangan kalit. Muhit o'zgaruvchisi faqat dev rejimida (exe'da foydalanuvchi uni o'zgartira
    olardi — o'z kaliti bilan soxta "yangilanish" o'rnatishga yo'l bo'lardi)."""
    if RELEASE_PUBKEY_B64:
        return RELEASE_PUBKEY_B64.strip()
    if IS_FROZEN:
        try:
            with open(os.path.join(getattr(sys, "_MEIPASS", ""), "release_pubkey.txt"), "r", encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            return ""
    return os.environ.get("HP_RELEASE_PUBKEY", "").strip()


def verify_signature(sha256_hex: str, signature_b64: str, pubkey_b64: str) -> bool:
    try:
        import base64
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        Ed25519PublicKey.from_public_bytes(base64.b64decode(pubkey_b64)).verify(
            base64.b64decode(signature_b64), sha256_hex.encode())
        return True
    except Exception:  # noqa: BLE001
        return False


def check_and_update(client, current_version: str) -> bool:
    """Yangilanish bo'lsa bajaradi. True qaytarsa — jarayon qayta ishga tushirilmoqda."""
    info = client.get_latest_version()
    if not info or not info.get("version"):
        return False
    latest = info["version"]
    if _ver_tuple(latest) <= _ver_tuple(current_version):
        return False

    log.info("Yangi versiya mavjud: %s (joriy %s)", latest, current_version)

    # perMachine/GPO: exe C:\Program Files da bo'lsa, oddiy foydalanuvchi uni almashtira olmaydi.
    # Bunda o'zini yangilamaydi — yangilanish GPO/MSI (yangiroq paket) orqali markazdan boshqariladi.
    if IS_FROZEN and IS_WINDOWS:
        from core.config import _writable
        exedir = os.path.dirname(sys.executable)
        if not _writable(exedir):
            global _PROTECTED_WARNED
            if not _PROTECTED_WARNED:
                log.info("Exe himoyalangan papkada (%s) — o'zini almashtirmaydi; "
                         "yangilanish GPO/MSI orqali tarqatiladi.", exedir)
                _PROTECTED_WARNED = True
            return False

    pub = _pubkey()
    expected = (info.get("sha256") or "").lower()
    signature = info.get("signature") or ""
    if not pub:
        log.warning("Reliz ochiq kaliti joylanmagan — avtomatik yangilanish o'chiq (xavfsizlik)")
        return False
    if not expected or not signature:
        log.error("Relizda sha256 yoki imzo yo'q — yangilanish rad etildi")
        return False
    if not verify_signature(expected, signature, pub):
        log.error("Reliz IMZOSI noto'g'ri — yangilanish rad etildi (soxta exe bo'lishi mumkin)")
        return False

    data = client.download_update(info.get("url", ""))
    if not data:
        return False

    # Butunlikni tekshirish: yuklangan fayl imzolangan sha256 ga mos bo'lishi shart
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        log.error("SHA256 mos kelmadi — yangilanish bekor qilindi")
        return False

    if not (IS_FROZEN and IS_WINDOWS):
        log.info("Yangilanish yuklandi va tekshirildi, lekin bu muhit (dev/mock) "
                 "o'zini almashtira olmaydi. Haqiqiy Windows exe'da almashadi.")
        return False

    exe = sys.executable
    new, old = exe + ".new", exe + ".old"
    try:
        with open(new, "wb") as f:
            f.write(data)
        if os.path.exists(old):
            os.remove(old)
        os.rename(exe, old)      # ishlab turgan exe'ni nomlash mumkin
        os.rename(new, exe)      # yangisini joyiga qo'yish
        log.info("Yangilandi -> %s. Qayta ishga tushmoqda.", latest)
        # Yangi exe MUSTAQIL jarayon bo'lib ishga tushishi kerak: PyInstaller (onefile) o'z muhit o'zgaruvchilarini
        # bolaga meros qoldiradi — ular bilan yangi exe o'zini eskisining "bolasi" deb, eski versiyaning (o'chib
        # ketayotgan) fayllaridan ishga tushmoqchi bo'ladi va osilib qoladi. PYINSTALLER_RESET_ENVIRONMENT=1 buni
        # oldini oladi. --after-update: yangi nusxa eski jarayon (bitta-nusxa qulfi) yopilishini kutadi.
        env = {k: v for k, v in os.environ.items() if not k.startswith(("_MEI", "_PYI"))}
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        subprocess.Popen([exe, "--after-update"], cwd=os.path.dirname(exe), env=env, close_fds=True,
                         creationflags=0x00000008 | 0x00000200)   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        return True
    except Exception as e:  # noqa: BLE001
        log.error("Almashtirishda xato: %s", e)
        # orqaga qaytarish
        try:
            if not os.path.exists(exe) and os.path.exists(old):
                os.rename(old, exe)
        except OSError:
            pass
        return False
