"""Hujjat ichidagi matnni chiqarish — DLP kalit so'z tekshiruvi va Global qidiruv uchun.

Qo'llab-quvvatlanadi:
  - Matn: txt, csv, log, json, md, xml, html, rtf
  - Office (OOXML): docx, xlsx, pptx  (qo'shimcha kutubxonasiz — zip+XML)
  - OpenDocument: odt, ods, odp
  - PDF: matn qatlami (pypdf); matn yo'q bo'lsa — SKAN deb hisoblanib, sahifalar
    rasmga aylantiriladi (pypdfium2) va OCR qilinadi (tesseract)
  - Rasmlar: OCR
  - Eski doc/xls: taxminiy (binar ichidan o'qiladigan matn bo'laklari)

Natija: (matn, usul). Usul: "text" | "docx" | "xlsx" | "pptx" | "odf" | "pdf" | "ocr-pdf" | "ocr" | "legacy" | "".
Hech qachon xato tashlamaydi — o'qib bo'lmasa ("", "").
"""
import html
import io
import logging
import re
import zipfile

from .ocr import is_image, extract_text as ocr_bytes, ocr_image

log = logging.getLogger("extract")

MAX_TEXT = 500_000            # saqlanadigan matn chegarasi (belgi)
MAX_XML = 30 * 1024 * 1024    # zip ichidagi bitta XML uchun (zip-bomb himoyasi)
MAX_OCR_PAGES = 15            # skan PDF'da OCR qilinadigan sahifalar

_TEXT_EXT = (".txt", ".csv", ".log", ".json", ".md", ".xml", ".html", ".htm", ".ini", ".cfg", ".yaml", ".yml", ".sql")
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")


def _ext(name: str) -> str:
    n = (name or "").lower()
    return n[n.rfind("."):] if "." in n else ""


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1251"):
        try:
            s = data.decode(enc)
            if enc == "utf-16" and "\x00" in s[:200]:
                continue
            return s
        except UnicodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _clean(s: str) -> str:
    s = _WS.sub(" ", s)
    s = re.sub(r"\n\s*\n\s*\n+", "\n\n", s)
    return s.strip()[:MAX_TEXT]


def _xml_text(xml: str, para_tags: tuple[str, ...]) -> str:
    # paragraf/qator tugashini yangi qatorga aylantiramiz, qolgan teglarni olib tashlaymiz
    for tag in para_tags:
        xml = re.sub(rf"</{tag}>", "\n", xml)
    xml = re.sub(r"<w:tab/>|<w:br/>|<a:br/>", " ", xml)
    return html.unescape(_TAG.sub("", xml))


def _zip_read(z: zipfile.ZipFile, name: str) -> str:
    info = z.getinfo(name)
    if info.file_size > MAX_XML:
        return ""
    return z.read(name).decode("utf-8", errors="ignore")


def _docx(z: zipfile.ZipFile) -> str:
    parts = [n for n in z.namelist() if re.match(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml$", n)]
    parts.sort(key=lambda n: (0 if "document" in n else 1, n))
    return "\n".join(_xml_text(_zip_read(z, n), ("w:p", "w:tr")) for n in parts)


def _xlsx(z: zipfile.ZipFile) -> str:
    out = []
    if "xl/sharedStrings.xml" in z.namelist():
        sst = _zip_read(z, "xl/sharedStrings.xml")
        out += [html.unescape(_TAG.sub("", si)) for si in re.findall(r"<si>(.*?)</si>", sst, re.S)]
    for n in sorted(x for x in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", x)):
        sh = _zip_read(z, n)
        out += [html.unescape(v) for v in re.findall(r"<is>.*?<t[^>]*>(.*?)</t>", sh, re.S)]   # inline satrlar
        out += re.findall(r'<c [^>]*?(?<!t="s")>\s*<v>([^<]+)</v>', sh)                        # raqamlar
    return "\n".join(out)


def _pptx(z: zipfile.ZipFile) -> str:
    slides = sorted((n for n in z.namelist() if re.match(r"ppt/(slides/slide|notesSlides/notesSlide)\d+\.xml$", n)),
                    key=lambda n: (n.startswith("ppt/notes"), int(re.findall(r"\d+", n)[-1])))
    return "\n".join(_xml_text(_zip_read(z, n), ("a:p",)) for n in slides)


def _odf(z: zipfile.ZipFile) -> str:
    if "content.xml" not in z.namelist():
        return ""
    return _xml_text(_zip_read(z, "content.xml"), ("text:p", "text:h", "table:table-row"))


def _rtf(s: str) -> str:
    s = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1251", "ignore"), s)
    s = re.sub(r"\\u(-?\d+)\??", lambda m: chr(int(m.group(1)) % 65536), s)
    s = re.sub(r"\\par[d]?", "\n", s)
    s = re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", s)
    return s


def _pdf(data: bytes, ocr_ok: bool = True) -> tuple[str, str]:
    text, pages = "", 0
    try:
        from pypdf import PdfReader
        r = PdfReader(io.BytesIO(data))
        pages = len(r.pages)
        text = "\n".join((p.extract_text() or "") for p in r.pages[:300])
    except Exception as e:  # noqa: BLE001
        log.debug("pypdf xato: %s", e)
    # Matn juda kam bo'lsa — skanerlangan hujjat: sahifalarni rasmga aylantirib OCR
    # Har sahifaga o'rtacha kamida 10 ta belgi bo'lsa — matnli PDF; aks holda skan (OCR)
    if len(re.sub(r"\s", "", text)) >= 10 * max(1, min(pages, 5)):
        return text, "pdf"
    if not ocr_ok:                                    # fayl hajmi chegaradan katta — OCR qilinmaydi
        return text, "pdf" if text.strip() else ""
    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(data)
        chunks = []
        for i in range(min(len(doc), MAX_OCR_PAGES)):
            w, h = doc[i].get_size()                       # punktlarda
            # ~160 dpi, lekin juda katta sahifa (MediaBox hujumi) bo'lsa — max 3500 px ga cheklanadi
            scale = max(0.1, min(2.2, 3500 / max(w, h, 1)))
            img = doc[i].render(scale=scale).to_pil()
            chunks.append(ocr_image(img))
        ocr_text = "\n".join(c for c in chunks if c)
        if ocr_text.strip():
            return ocr_text, "ocr-pdf"
    except Exception as e:  # noqa: BLE001
        log.debug("PDF OCR xato: %s", e)
    return text, "pdf" if text.strip() else ""


def _legacy(data: bytes) -> str:
    # Eski binar doc/xls: UTF-16LE va cp1251 bo'laklari (taxminiy)
    u16 = re.findall(rb"(?:[\x20-\x7e\x00-\x04][\x00\x04]){5,}", data)
    parts = [p.decode("utf-16-le", "ignore") for p in u16]
    if not parts:
        parts = [p.decode("cp1251", "ignore") for p in re.findall(rb"[\x20-\x7e\xc0-\xff]{6,}", data)]
    return "\n".join(parts)


def extract_document(data: bytes, filename: str, mime: str | None = None,
                     ocr_max_bytes: int | None = None) -> tuple[str, str]:
    """Fayl baytlaridan matn chiqaradi. (matn, usul).

    ocr_max_bytes — OCR (rasm/skan PDF) uchun fayl hajmi chegarasi (bayt):
      None  -> cheklovsiz (har doim OCR);
      0     -> OCR o'chiq (hech qachon OCR qilinmaydi);
      N > 0 -> faqat hajmi <= N bo'lgan fayllar OCR qilinadi (katta fayllarda sekinlashmaydi).
    """
    if not data:
        return "", ""
    ocr_ok = ocr_max_bytes is None or (ocr_max_bytes > 0 and len(data) <= ocr_max_bytes)
    ext = _ext(filename)
    try:
        if ext == ".rtf":
            return _clean(_rtf(_decode(data))), "text"
        if ext in _TEXT_EXT or (mime or "").startswith("text/"):
            s = _decode(data)
            if ext in (".html", ".htm", ".xml"):
                s = html.unescape(_TAG.sub(" ", s))
            return _clean(s), "text"
        if data[:4] == b"PK\x03\x04":                      # zip asosidagi ofis fayllar
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
                if "word/document.xml" in names:
                    return _clean(_docx(z)), "docx"
                if "xl/workbook.xml" in names:
                    return _clean(_xlsx(z)), "xlsx"
                if "ppt/presentation.xml" in names:
                    return _clean(_pptx(z)), "pptx"
                if "content.xml" in names:
                    return _clean(_odf(z)), "odf"
            return "", ""
        if data[:5] == b"%PDF-" or ext == ".pdf":
            text, method = _pdf(data, ocr_ok)
            return _clean(text), method
        if is_image(mime, filename):
            text = ocr_bytes(data) if ocr_ok else ""
            return (_clean(text), "ocr") if text else ("", "")
        if ext in (".doc", ".xls", ".ppt") or data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            return _clean(_legacy(data)), "legacy"
    except Exception as e:  # noqa: BLE001
        log.warning("Matn chiqarib bo'lmadi (%s): %s", filename, e)
    return "", ""
