"""Rasm ichidagi matnni o'qish (OCR) — tesseract + pytesseract.

Maqsad: clipboard orqali nusxalangan rasm, yuklab olingan rasm va skrinshot
ichidagi matnни (pasport, karta, kalit so'zlar) o'qib, DLP skaniga berish.

tesseract o'rnatilmagan bo'lsa — bo'sh matn qaytaradi, xato bermaydi
(backend OCR'siz ham ishlayveradi).
"""
import io
import logging

log = logging.getLogger("ocr")

# O'rnatilган traineddata'ga qarab tillar. uzb+rus+eng — bizning hujjatlar shu tillarда.
_LANGS = "uzb+uzb_cyrl+rus+eng"

_IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".gif")

_available: bool | None = None   # tesseract bor-yo'qligi (bir marta tekshiriladi)
OCR_TIMEOUT = 40                 # bitta rasm uchun soniya (DoS himoyasi)
MAX_PIXELS = 25_000_000          # juda katta rasmni kichraytirib OCR qilamiz


def _check() -> bool:
    global _available
    if _available is not None:
        return _available
    try:
        import pytesseract
        from PIL import Image  # noqa: F401
        pytesseract.get_tesseract_version()
        _available = True
        log.info("OCR tayyor (tesseract topildi)")
    except Exception as e:  # noqa: BLE001
        _available = False
        log.warning("OCR o'chirilган — tesseract topilmadi: %s", e)
    return _available


def is_image(mime: str | None, filename: str | None) -> bool:
    """Fayl rasm formatidami (mime yoki kengaytmaga qarab)."""
    if mime and mime.startswith("image/"):
        return True
    return (filename or "").lower().endswith(_IMAGE_EXT)


def ocr_image(img, lang: str = _LANGS) -> str:
    """PIL rasm obyektidan matn (skan PDF sahifalari uchun). OCR yo'q bo'lsa — bo'sh."""
    if img is None or not _check():
        return ""
    try:
        import pytesseract
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        if img.width * img.height > MAX_PIXELS:
            k = (MAX_PIXELS / (img.width * img.height)) ** 0.5
            img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))))
        try:
            text = pytesseract.image_to_string(img, lang=lang, timeout=OCR_TIMEOUT)
        except pytesseract.TesseractError:
            text = pytesseract.image_to_string(img, timeout=OCR_TIMEOUT)
        except RuntimeError:            # timeout
            log.warning("OCR vaqt chegarasidan oshdi")
            return ""
        return (text or "").strip()
    except Exception as e:  # noqa: BLE001
        log.debug("OCR xato: %s", e)
        return ""


def extract_text(data: bytes, lang: str = _LANGS) -> str:
    """Rasm baytlaridan matn ajratadi. OCR yo'q yoki xato bo'lsa — bo'sh satr."""
    if not data or not _check():
        return ""
    try:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = 150_000_000          # "dekompressiya bombasi" rasmlariga qarshi
        img = Image.open(io.BytesIO(data))
        return ocr_image(img, lang)
    except Exception as e:  # noqa: BLE001
        log.debug("OCR xato: %s", e)
        return ""
