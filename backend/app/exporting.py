"""Hisobot/ro'yxatlarni fayl qilib eksport qilish: CSV, Excel (xlsx), PDF.

Barcha generatorlar bitta yagona struktura bilan ishlaydi ("report"):
    {
      "title": str,
      "subtitle": str | None,
      "period": {"from": str, "to": str} | None,
      "kpis": [{"label": str, "value": str|int}],
      "tables": [{"title": str, "columns": [str], "rows": [[cell, ...]]}],
    }

PDF uchun Unicode shrift (DejaVuSans) ro'yxatdan o'tkaziladi — kirill/lotin to'g'ri
chiqadi. Shrift topilmasa Helvetica'ga tushadi (faqat lotin).
"""
from __future__ import annotations

import csv
import io
import os
import re
from datetime import datetime

from fastapi import Response

# ---------- Fayl nomi + javob ----------

_MEDIA = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


def filename(base: str, ext: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", base).strip("-") or "hisobot"
    return f"{safe}-{datetime.now().strftime('%Y%m%d-%H%M')}.{ext}"


def as_response(data: bytes, base: str, fmt: str) -> Response:
    name = filename(base, fmt)
    return Response(
        content=data,
        media_type=_MEDIA.get(fmt, "application/octet-stream"),
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M")
    return str(v)


# ---------- CSV ----------

def csv_bytes(report: dict) -> bytes:
    """Barcha jadvallarni bitta CSV'ga ketma-ket yozadi (Excel uchun BOM bilan)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    if report.get("title"):
        w.writerow([report["title"]])
    per = report.get("period") or {}
    if per.get("from") or per.get("to"):
        w.writerow([f"Davr: {per.get('from', '')} — {per.get('to', '')}"])
    for k in report.get("kpis", []):
        w.writerow([k["label"], _cell(k["value"])])
    for tb in report.get("tables", []):
        w.writerow([])
        if tb.get("title"):
            w.writerow([tb["title"]])
        w.writerow(tb.get("columns", []))
        for row in tb.get("rows", []):
            w.writerow([_cell(c) for c in row])
    return buf.getvalue().encode("utf-8-sig")


# ---------- Excel (xlsx) ----------

def _safe_sheet(name: str, used: set) -> str:
    s = re.sub(r"[:\\/?*\[\]]", " ", name or "Jadval")[:31].strip() or "Jadval"
    base, i = s, 2
    while s.lower() in used:
        s = f"{base[:28]}~{i}"
        i += 1
    used.add(s.lower())
    return s


def xlsx_bytes(report: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    head_fill = PatternFill("solid", fgColor="1F3A5F")
    head_font = Font(bold=True, color="FFFFFF")
    title_font = Font(bold=True, size=14)

    wb = Workbook()
    used: set = set()
    ws0 = wb.active
    ws0.title = _safe_sheet("Xulosa", used)
    ws0["A1"] = report.get("title", "Hisobot")
    ws0["A1"].font = title_font
    r = 2
    per = report.get("period") or {}
    if per.get("from") or per.get("to"):
        ws0.cell(row=r, column=1, value="Davr")
        ws0.cell(row=r, column=2, value=f"{per.get('from', '')} — {per.get('to', '')}")
        r += 1
    if report.get("subtitle"):
        ws0.cell(row=r, column=1, value=report["subtitle"]); r += 1
    r += 1
    for k in report.get("kpis", []):
        ws0.cell(row=r, column=1, value=k["label"]).font = Font(bold=True)
        ws0.cell(row=r, column=2, value=k["value"])
        r += 1
    ws0.column_dimensions["A"].width = 32
    ws0.column_dimensions["B"].width = 20

    for tb in report.get("tables", []):
        ws = wb.create_sheet(title=_safe_sheet(tb.get("title", "Jadval"), used))
        cols = tb.get("columns", [])
        for ci, name in enumerate(cols, start=1):
            c = ws.cell(row=1, column=ci, value=name)
            c.fill = head_fill
            c.font = head_font
            c.alignment = Alignment(vertical="center")
        for ri, row in enumerate(tb.get("rows", []), start=2):
            for ci, val in enumerate(row, start=1):
                v = val if isinstance(val, (int, float)) and not isinstance(val, bool) else _cell(val)
                ws.cell(row=ri, column=ci, value=v)
        # ustun kengligi — mazmunga qarab (cheklangan)
        for ci, name in enumerate(cols, start=1):
            width = len(str(name)) + 2
            for row in tb.get("rows", [])[:200]:
                if ci - 1 < len(row):
                    width = max(width, len(_cell(row[ci - 1])) + 2)
            ws.column_dimensions[ws.cell(row=1, column=ci).column_letter].width = min(60, max(10, width))
        ws.freeze_panes = "A2"

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


# ---------- PDF ----------

_pdf_font_cache: tuple | None = None


def _pdf_font() -> tuple:
    """(oddiy, qalin) shrift nomlari. Unicode shrift (DejaVu) topilsa — kirill ham to'g'ri
    chiqadi; topilmasa Helvetica (faqat lotin). Oila har doim ro'yxatdan o'tadi (qalin xatosiz)."""
    global _pdf_font_cache
    if _pdf_font_cache is not None:
        return _pdf_font_cache
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.pdfmetrics import registerFontFamily
    from reportlab.pdfbase.ttfonts import TTFont

    _here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        # Ilovaga joylangan shrift (bo'lsa — eng ishonchlisi, internet/apt shart emas)
        (os.path.join(_here, "fonts", "DejaVuSans.ttf"), os.path.join(_here, "fonts", "DejaVuSans-Bold.ttf")),
        # Tizimda o'rnatilgan (apt install fonts-dejavu-core)
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/Library/Fonts/Arial Unicode.ttf", None),
        ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", None),
    ]
    for regular, bold in candidates:
        if os.path.exists(regular):
            try:
                pdfmetrics.registerFont(TTFont("HPUni", regular))
                bold_name = "HPUni"
                if bold and os.path.exists(bold):
                    pdfmetrics.registerFont(TTFont("HPUni-Bold", bold))
                    bold_name = "HPUni-Bold"
                registerFontFamily("HPUni", normal="HPUni", bold=bold_name, italic="HPUni", boldItalic=bold_name)
                _pdf_font_cache = ("HPUni", bold_name)
                return _pdf_font_cache
            except Exception:  # noqa: BLE001
                continue
    _pdf_font_cache = ("Helvetica", "Helvetica-Bold")
    return _pdf_font_cache


def pdf_bytes(report: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

    font, bold = _pdf_font()
    title_st = ParagraphStyle("t", fontName=bold, fontSize=15, spaceAfter=2, textColor=colors.HexColor("#1F3A5F"))
    sub_st = ParagraphStyle("s", fontName=font, fontSize=9, textColor=colors.grey, spaceAfter=8)
    h_st = ParagraphStyle("h", fontName=bold, fontSize=11, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#1F3A5F"))
    cell_st = ParagraphStyle("c", fontName=font, fontSize=7.5, leading=9)
    head_cell = ParagraphStyle("hc", fontName=bold, fontSize=7.5, leading=9, textColor=colors.white)
    kpi_st = ParagraphStyle("k", fontName=font, fontSize=9, leading=13)

    bio = io.BytesIO()
    page = landscape(A4)
    doc = SimpleDocTemplate(bio, pagesize=page, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title=report.get("title", "Hisobot"))
    avail = page[0] - 24 * mm
    story = [Paragraph(_esc(report.get("title", "Hisobot")), title_st)]
    per = report.get("period") or {}
    bits = []
    if per.get("from") or per.get("to"):
        bits.append(f"Davr: {per.get('from', '')} — {per.get('to', '')}")
    if report.get("subtitle"):
        bits.append(report["subtitle"])
    bits.append("Yaratildi: " + datetime.now().strftime("%Y-%m-%d %H:%M"))
    story.append(Paragraph(_esc(" · ".join(bits)), sub_st))

    if report.get("kpis"):
        story.append(Paragraph("  ".join(f"<b>{_esc(str(k['value']))}</b> — {_esc(k['label'])}"
                                          for k in report["kpis"]), kpi_st))
        story.append(Spacer(1, 6))

    for tb in report.get("tables", []):
        if tb.get("title"):
            story.append(Paragraph(_esc(tb["title"]), h_st))
        cols = tb.get("columns", [])
        rows = tb.get("rows", [])
        if not cols:
            continue
        head = [Paragraph(_esc(str(c)), head_cell) for c in cols]
        body = [[Paragraph(_esc(_cell(c)), cell_st) for c in row] for row in rows]
        n = len(cols)
        cw = [avail / n] * n
        table = Table([head] + body, colWidths=cw, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(table)
        if not rows:
            story.append(Paragraph("—", cell_st))

    doc.build(story)
    return bio.getvalue()


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------- Umumiy ----------

def render(report: dict, fmt: str, base: str) -> Response:
    """report + format -> yuklab olinadigan fayl javobi."""
    fmt = (fmt or "csv").lower()
    if fmt == "xlsx":
        data = xlsx_bytes(report)
    elif fmt == "pdf":
        data = pdf_bytes(report)
    else:
        fmt = "csv"
        data = csv_bytes(report)
    return as_response(data, base, fmt)
