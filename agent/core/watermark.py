"""Ekran suv belgisi (watermark) — xodim ekraniga xira, bosib bo'lmaydigan yozuv.

Maqsad: DLP fayl orqali chiqishni to'sadi, lekin xodim ekranni TELEFONDA suratga olib chiqishi mumkin.
Ekranda xodim ismi + kompyuter + sana-vaqt xira suv belgisi bo'lsa — suratga ham tushadi, ya'ni:
  - qaytaruvchi (xodim biladi: surat olsa kim ekani bilinadi);
  - dalil (sizib chiqqan suratdagi yozuv kimligini ko'rsatadi).

Oyna: eng ustda, butun ekran, XIRA (alpha), bosganda ostidagi oynaga o'tadi (click-through,
WS_EX_TRANSPARENT), fokusni olmaydi, alt-tab/taskbar'da ko'rinmaydi. Matn diagonal takrorlanadi,
vaqt har daqiqa yangilanadi. `--watermark` rejimida alohida jarayon bo'lib ishlaydi (agent boshqaradi).
Bitta nusxa (mutex) — agent qayta ishga tushsa ikkinchi oyna ochilmaydi.
"""
import logging
import time

log = logging.getLogger("agent.watermark")

# Windows kengaytirilgan oyna uslublari (click-through + fokussiz + ro'yxatsiz)
_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_WS_EX_TRANSPARENT = 0x00000020     # sichqoncha bosishi ostidagi oynaga o'tadi
_WS_EX_TOOLWINDOW = 0x00000080      # alt-tab/taskbar'da ko'rinmaydi
_WS_EX_NOACTIVATE = 0x08000000      # fokusni o'g'irlamaydi
_KEY = "#010101"                    # shu rang to'liq shaffof (click-through) bo'ladi


def run_watermark(text: str, alpha: float = 0.05, color: str = "#9aa0a0") -> None:
    """Suv belgisi oynasini chizadi (bloklovchi — alohida jarayonda chaqiriladi).

    alpha — ko'rinish (0..1): past = foydalanuvchiga deyarli ko'rinmas, lekin ekran suratida/suratda qoladi.
            admin panelдан (watermark_opacity %) boshqariladi. color — matn rangi (hex).
    """
    from core.guard import single_instance
    if not single_instance("Global\\HP-DLP-Watermark"):
        return
    alpha = min(0.6, max(0.01, float(alpha)))      # xavfsiz oraliq
    try:
        import ctypes
        import tkinter as tk
    except Exception as e:  # noqa: BLE001
        log.error("watermark: oyna kutubxonasi yo'q: %s", e)
        return
    u32 = ctypes.windll.user32
    vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)      # virtual ekran (barcha monitorlar)
    vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)

    root = tk.Tk()
    root.title("HP DLP")
    root.overrideredirect(True)
    root.geometry(f"{vw}x{vh}{vx:+d}{vy:+d}")
    root.configure(bg=_KEY)
    root.attributes("-topmost", True)
    try:
        root.attributes("-transparentcolor", _KEY)     # fon shaffof + click-through
        root.attributes("-alpha", alpha)               # ko'rinish (admin sozlaydi)
    except Exception:  # noqa: BLE001
        pass
    canvas = tk.Canvas(root, bg=_KEY, highlightthickness=0, bd=0)
    canvas.pack(fill="both", expand=True)

    def draw(label: str) -> None:
        canvas.delete("all")
        step_x, step_y = 430, 190
        row = 0
        yy = -20
        while yy < vh + step_y:
            xx = (-step_x // 2) if row % 2 else (-step_x)
            while xx < vw + step_x:
                canvas.create_text(xx, yy, text=label, fill=color,
                                   font=("Segoe UI", 15, "bold"), angle=30, anchor="nw")
                xx += step_x
            yy += step_y
            row += 1

    def _hwnd() -> int:
        return u32.GetAncestor(root.winfo_id(), 2) or root.winfo_id()      # GA_ROOT

    def make_clickthrough() -> None:
        h = _hwnd()
        cur = u32.GetWindowLongW(h, _GWL_EXSTYLE)
        u32.SetWindowLongW(h, _GWL_EXSTYLE,
                           cur | _WS_EX_LAYERED | _WS_EX_TRANSPARENT | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE)

    def tick() -> None:
        draw(f"{text}   {time.strftime('%Y-%m-%d %H:%M')}")
        try:
            root.attributes("-topmost", True)
            root.lift()
        except Exception:  # noqa: BLE001
            pass
        root.after(30000, tick)

    root.update_idletasks()
    make_clickthrough()
    draw(f"{text}   {time.strftime('%Y-%m-%d %H:%M')}")
    root.after(30000, tick)
    log.info("Suv belgisi yoqildi: %s", text)
    try:
        root.mainloop()
    except Exception as e:  # noqa: BLE001
        log.error("watermark xatosi: %s", e)
