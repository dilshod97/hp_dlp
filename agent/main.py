"""Agentning asosiy tsikli: kolektorlardan yig'ib, serverga yuboradi."""
import logging
import platform
import time

from core.config import load_config
from core.client import ServerClient
from core.version import VERSION
from core import updater
from collectors.factory import build_collectors

def _setup_logging():
    """Loglarni faylга yozadi (oynasiz exe uchun) va konsol bo'lsa unga ham."""
    import os
    from logging.handlers import RotatingFileHandler
    handlers = []
    try:
        from core.config import _state_dir
        path = os.path.join(_state_dir(), "agent.log")
        handlers.append(RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    try:
        import sys
        if sys.stderr is not None:
            handlers.append(logging.StreamHandler())
    except Exception:  # noqa: BLE001
        pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers or None,
    )


_setup_logging()
log = logging.getLogger("agent")


def main() -> None:
    from core.guard import RunMarker, single_instance
    import sys
    if not single_instance(wait_sec=30 if "--after-update" in sys.argv else 0):
        log.info("Agent allaqachon ishlayapti — ikkinchi nusxa yopiladi")
        return
    cfg = load_config()
    log.info("Agent ishga tushdi. v%s uid=%s host=%s os=%s",
             VERSION, cfg.agent_uid[:8], cfg.hostname, platform.system())

    updater.cleanup_old()  # oldingi yangilanish qoldig'ini tozalash

    from core.config import _state_dir
    client = ServerClient(cfg.server_url, cfg.api_key, cfg.agent_uid, state_dir=_state_dir())
    os_name = f"{platform.system()} {platform.release()}"
    if platform.system() == "Windows":
        try:   # Python Windows 11'ni ham "10" deb qaytaradi — build raqami bo'yicha aniqlaymiz
            build = int(platform.version().split(".")[-1])
            os_name = f"Windows {'11' if build >= 22000 else platform.release()} (build {build})"
        except (ValueError, IndexError):
            pass

    def do_hello() -> bool:
        return client.hello(cfg.hostname, cfg.full_name, os_name,
                            ip_address=cfg.ip_address or None, agent_version=VERSION)

    registered = do_hello()

    # Oldingi nusxa toza yopilmagan bo'lsa (o'chirilgan / kompyuter o'chgan) — serverga iz
    from core.config import _state_dir
    marker = RunMarker(_state_dir())
    stop_event = marker.previous_unclean_stop()
    marker.touch(force=True)
    if stop_event:
        log.warning("Oldingi ishga tushish toza yopilmagan: %s", stop_event["title"])
        client.send_events([stop_event])

    # Ishga tushganda yangilanishni tekshirish
    if registered and updater.check_and_update(client, VERSION):
        marker.clear()
        return  # qayta ishga tushmoqda

    collectors, screenshot, file_providers = build_collectors(
        cfg.enabled_collectors, cfg.screenshot_max_width, cfg.screenshot_quality)

    # Jonli kuzatuv (skrinshot yoqilgan bo'lsa) + masofadan bloklash (har doim)
    from core.live import LiveStreamer
    LiveStreamer(cfg.server_url, cfg.api_key, cfg.agent_uid, state_dir=_state_dir(),
                 allow_stream="screenshot" in cfg.enabled_collectors).start()

    # Ekran suv belgisi (DLP siyosati: watermark) — alohida click-through oyna, siyosatga qarab yoqiladi.
    # Alohida jarayon: agent o'ldirilsa ham suv belgisi qoladi; vazifa agentni qayta yoqadi (bitta nusxa — mutex).
    import os as _os
    import subprocess as _sp
    import sys as _sys
    _wm_text = f"{cfg.hostname} · {getattr(client, 'os_user', '') or cfg.full_name or cfg.agent_uid[:8]}"

    def _wm_running() -> bool:
        try:
            import psutil
            for p in psutil.process_iter(["cmdline"]):
                try:
                    if "--watermark" in (p.info["cmdline"] or []):
                        return True
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        except Exception:  # noqa: BLE001
            pass
        return False

    def _wm_kill() -> None:
        import psutil
        for p in psutil.process_iter(["cmdline"]):
            try:
                if "--watermark" in (p.info["cmdline"] or []):
                    p.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

    _wm_sig = {"v": None}

    def _wm_spawn(alpha: float, color: str) -> None:
        env = {k: v for k, v in _os.environ.items() if not k.startswith(("_MEI", "_PYI"))}
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        env["HP_WM_TEXT"] = _wm_text
        env["HP_WM_ALPHA"] = str(alpha)
        env["HP_WM_COLOR"] = color
        _sp.Popen([_sys.executable, "--watermark"], env=env, close_fds=True,
                  creationflags=0x00000008 | 0x00000200)   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP

    def reconcile_watermark() -> None:
        if platform.system() != "Windows":
            return
        try:
            want = bool(client.policy.get("watermark"))
            op = int(client.policy.get("watermark_opacity") or 5)
            color = client.policy.get("watermark_color") or "#9aa0a0"
            sig = (want, op, color)
            if sig == _wm_sig["v"] and _wm_running() == want:
                return
            _wm_sig["v"] = sig
            _wm_kill()                          # sozlama o'zgargan bo'lsa eski oynani yopamiz
            if want:
                _wm_spawn(op / 100.0, color)    # % -> 0..1
        except Exception as e:  # noqa: BLE001
            log.error("suv belgisi xatosi: %s", e)

    reconcile_watermark()

    # Fayl tanlash/yuklash oynasini aniqlovchi + idle (faqat Windows)
    dialog_detector = None
    idle_fn = lambda: 0.0  # noqa: E731 — Windows bo'lmasa har doim "faol"
    if platform.system() == "Windows" and screenshot is not None:
        try:
            from collectors.windows import file_dialog_title as dialog_detector
            from collectors.windows import idle_seconds as idle_fn
        except Exception:  # noqa: BLE001
            dialog_detector = None

    last_screenshot = 0.0
    last_sig, last_sent_shot = None, 0.0   # ekran o'zgarmasa davriy surat yuborilmaydi (10 daqiqada bir nazorat)
    from collectors.screenshot import same_screen, screen_signature
    last_file = 0.0
    last_dialog_shot = 0.0
    last_hello = time.time()
    last_update_check = time.time()

    try:
        while True:
            # 0) Ro'yxatdan o'tmagan bo'lsa, avval qayta urinib ko'rish
            if not registered:
                registered = do_hello()

            # 1) Hodisalarni yig'ish
            events: list[dict] = []
            for c in collectors:
                try:
                    events.extend(c.poll())
                except Exception as e:  # noqa: BLE001
                    log.warning("%s kolektori xato berdi: %s", c.name, e)
            # Har doim DISKDAGI navbatga yoziladi; server bo'lsa darhol yuboriladi (bo'lmasa keyin)
            client.send_events(events)

            # 2) Skrinshot (o'z davrida) — foydalanuvchi FAOL bo'lganда (idle emas)
            now = time.time()
            if screenshot and now - last_screenshot >= cfg.screenshot_interval_sec and idle_fn() < 120:
                shot = screenshot.capture()
                if shot:
                    data, app, title = shot
                    sig = screen_signature(data)
                    keep = int(client.policy.get("dedupe_sec") or 300)   # siyosat: takrorni saqlamaslik oralig'i
                    if not same_screen(sig, last_sig) or now - last_sent_shot >= max(60, keep):
                        client.send_screenshot(data, app, title)
                        last_sig, last_sent_shot = sig, now
                last_screenshot = now

            # 2c) Fayl yuborish lahzasi: "fayl tanlash/yuklash" oynasi ochilsa skrinshot
            if screenshot and dialog_detector:
                dtitle = dialog_detector()
                if dtitle and now - last_dialog_shot >= 8:
                    shot = screenshot.capture()
                    if shot:
                        client.send_screenshot(shot[0], "Fayl yuborish (tanlash)", dtitle)
                    last_dialog_shot = now

            # 2b) Ushlangan fayllar (har ~8s): papka/USB + clipboard provayderlari
            if file_providers and now - last_file >= 8:
                for fp in file_providers:
                    for _ in range(10):  # har provayderдан 10 tagacha fayl
                        f = fp.capture()
                        if not f:
                            break
                        client.send_file(
                            f["data"], f["filename"], f.get("mime", "application/octet-stream"),
                            f.get("channel", ""), f.get("source_path", ""),
                            f.get("source_url", ""), f.get("context_app", ""), f.get("context_title", ""),
                        )
                last_file = now

            # 3) Vaqti-vaqti bilan "men tirikman" (har 60s). Server yangi versiya borligini aytsa — darhol yangilanish
            if now - last_hello >= 60:
                client.hello(cfg.hostname, cfg.full_name, os_name,
                            ip_address=cfg.ip_address or None, agent_version=VERSION)
                last_hello = now
                reconcile_watermark()   # siyosat o'zgargan bo'lsa — suv belgisini yoqadi/o'chiradi
                latest = client.policy.get("latest_version") or ""
                if registered and latest and updater._ver_tuple(latest) > updater._ver_tuple(VERSION):
                    last_update_check = now
                    if updater.check_and_update(client, VERSION):
                        marker.clear()
                        return  # qayta ishga tushmoqda

            # 4) Yangilanishni tekshirish (har 1 soat)
            if registered and now - last_update_check >= 3600:
                last_update_check = now
                if updater.check_and_update(client, VERSION):
                    marker.clear()
                    return  # qayta ishga tushmoqda

            marker.touch()
            time.sleep(cfg.poll_interval_sec)
    except KeyboardInterrupt:
        marker.clear()
        log.info("Agent to'xtatildi.")


if __name__ == "__main__":
    import os
    import sys
    if "--watermark" in sys.argv:        # alohida jarayon: ekran suv belgisi oynasi (agent boshqaradi)
        try:
            from core.watermark import run_watermark
            run_watermark(os.environ.get("HP_WM_TEXT", "HP DLP"),
                          alpha=float(os.environ.get("HP_WM_ALPHA", "0.05")),
                          color=os.environ.get("HP_WM_COLOR", "#9aa0a0"))
        except Exception:  # noqa: BLE001 — xato faqat logga, foydalanuvchiga oyna ko'rsatilmaydi
            log.exception("Suv belgisi xatosi")
        sys.exit(0)
    if "--isolate-off" in sys.argv:      # favqulodda: tarmoqdan ajratish + USB blokini qo'lda bekor qilish
        from core.isolate import isolate_off, usb_block_off
        print(isolate_off())
        try:
            usb_block_off()
        except Exception:  # noqa: BLE001
            pass
        sys.exit(0)
    if "--guard" in sys.argv:            # SYSTEM yordamchi: tarmoqdan ajratish (protect.ps1 o'rnatadi)
        from core.isolate import run_guard
        try:
            run_guard()
        except Exception:  # noqa: BLE001
            log.exception("Guard xatosi")
        sys.exit(0)
    try:
        main()
    except Exception:  # noqa: BLE001
        # Xato faqat agent.log'ga yoziladi. Foydalanuvchiga OYNA KO'RSATILMAYDI (stealth).
        log.exception("Agent ishga tushishда xato")
