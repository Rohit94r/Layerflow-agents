"""Shared row -> file exporters (CSV, Excel, PDF) used by dataset and room downloads. One place for the cell
formatting rules so every export reads the same way."""

from __future__ import annotations

import csv
import io
import json
from typing import Any


def cell_text(v: Any) -> str:
    """Render any stored value (list, dict, bool, None, ...) as plain, readable text."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, list):
        return ", ".join(cell_text(x) for x in v)
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def rows_to_csv(headers: list[str], rows: list[list[Any]]) -> bytes:
    """RFC 4180 CSV, UTF-8 with a BOM so Excel opens accented text correctly."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([cell_text(v) for v in row])
    return buf.getvalue().encode("utf-8-sig")


def rows_to_xlsx(title: str, headers: list[str], rows: list[list[Any]], widths: list[int] | None = None) -> bytes:
    """One-sheet workbook: bold header row, frozen header, auto filter, wrapped cells."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = (title or "Sheet1")[:31] or "Sheet1"
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0F766E")
    for row in rows:
        ws.append([v if isinstance(v, int | float | bool) or v is None else cell_text(v)[:32000] for v in row])
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    for i, h in enumerate(headers, 1):
        w = widths[i - 1] if widths and i <= len(widths) else min(max(len(str(h)) + 4, 14), 48)
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _fit(text: str, width_mm: float) -> str:
    """Plain text for the PDF's built-in Latin font: one line, a safe length, no character the font can't
    draw (it is replaced with '?'; CSV and Excel keep the exact original value)."""
    text = cell_text(text).replace("\n", " ").replace("\r", " ")
    text = text.encode("latin-1", "replace").decode("latin-1")
    max_chars = max(3, int(width_mm / 1.7))
    return text if len(text) <= max_chars else text[: max_chars - 3] + "..."


def rows_to_pdf(title: str, subtitle: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    """A landscape A4 table report. Cells are truncated to fit (CSV/Excel carry the full values)."""
    from fpdf import FPDF

    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, _fit(title, 900), new_x="LMARGIN", new_y="NEXT")
    if subtitle:
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(100, 100, 100)
        pdf.cell(0, 6, _fit(subtitle, 1100), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
    pdf.ln(2)

    usable_w = pdf.w - pdf.l_margin - pdf.r_margin
    n_cols = max(1, len(headers))
    col_w = usable_w / n_cols
    row_h = 6.2

    def header_row() -> None:
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_fill_color(15, 118, 110)
        pdf.set_text_color(255, 255, 255)
        for h in headers:
            pdf.cell(col_w, row_h, _fit(h, col_w), border=1, fill=True)
        pdf.ln(row_h)
        pdf.set_text_color(0, 0, 0)
        pdf.set_font("Helvetica", "", 7.5)

    header_row()
    for i, row in enumerate(rows):
        if pdf.get_y() + row_h > pdf.h - pdf.b_margin:
            pdf.add_page()
            header_row()
        fill = i % 2 == 1
        if fill:
            pdf.set_fill_color(245, 247, 246)
        for v in row:
            pdf.cell(col_w, row_h, _fit(v, col_w), border=1, fill=fill)
        pdf.ln(row_h)
    out = pdf.output()
    return bytes(out)


EXPORT_MEDIA_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


def export_headers(filename: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{filename}"'}
