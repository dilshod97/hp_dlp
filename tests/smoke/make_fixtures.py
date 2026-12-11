"""Smoke-test uchun test hujjatlar yaratadi (qo'shimcha kutubxonasiz OOXML + PDF; skan PDF uchun Pillow).

Foydalanish: python make_fixtures.py <papka> <MARKER>
Har hujjat ichida noyob MARKER bor — Global qidiruv hujjat ichidan topishini tekshirish uchun.
Barcha hujjatlarda "maxfiy" kalit so'zi va pasport raqami bor — DLP aniqlashini tekshirish uchun.
"""
import io
import os
import sys
import zipfile


def _zip(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return b.getvalue()


def docx(paras):
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras)
    return _zip({"[Content_Types].xml": "<Types/>", "word/document.xml": f"<w:document {w}><w:body>{body}</w:body></w:document>"})


def xlsx(cells):
    sst = "".join(f"<si><t>{c}</t></si>" for c in cells)
    return _zip({"[Content_Types].xml": "<Types/>", "xl/workbook.xml": "<workbook/>",
                 "xl/sharedStrings.xml": f"<sst>{sst}</sst>", "xl/worksheets/sheet1.xml": "<worksheet><sheetData/></worksheet>"})


def text_pdf(line: str) -> bytes:
    content = f"BT /F1 16 Tf 40 750 Td ({line}) Tj ET".encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    pdf = b"%PDF-1.4\n"
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(pdf))
        pdf += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return pdf


def scanned_pdf(lines) -> bytes:
    """Faqat rasmdan iborat PDF (matn qatlami yo'q) — OCR talab qiladi."""
    from PIL import Image, ImageDraw, ImageFont
    font = None
    for f in (r"C:\Windows\Fonts\arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(f):
            font = ImageFont.truetype(f, 44)
            break
    font = font or ImageFont.load_default()
    img = Image.new("RGB", (1240, 900), "white")
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((70, 80 + i * 110), line, fill="black", font=font)
    b = io.BytesIO()
    img.save(b, "PDF", resolution=150)
    return b.getvalue()


def make(folder: str, marker: str) -> dict:
    os.makedirs(folder, exist_ok=True)
    files = {
        f"smoke_{marker}_ariza.docx": docx([f"ARIZA {marker}", "Maxfiy hujjat", "Pasport AA1234567"]),
        f"smoke_{marker}_xarita.xlsx": xlsx([f"Xavf xaritasi {marker}", "maxfiy", "karta 8600 1234 5678 9012"]),
        f"smoke_{marker}_matnli.pdf": text_pdf(f"Buyruq {marker} maxfiy Pasport AB7654321"),
    }
    try:
        files[f"smoke_{marker}_skan.pdf"] = scanned_pdf([f"BUYRUQ {marker}", "Maxfiy hujjat", "Pasport AA1122334"])
    except Exception as e:  # noqa: BLE001
        print("skan PDF yaratilmadi:", e)
    for name, data in files.items():
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)
    return {n: len(d) for n, d in files.items()}


if __name__ == "__main__":
    out = make(sys.argv[1], sys.argv[2])
    for n, size in out.items():
        print(f"  {n}  ({size} bayt)")
