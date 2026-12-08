"""Fill a user's own Excel form (.xlsx) with bill data.

Markers the user types into their workbook:
  {{institution_name}}, {{batch_name}}, {{batch_date_range}}, {{current_date}},
  {{total_amount}}, {{total_tax}}, {{total_amount_words}}, {{total_receipts}},
  {{vendor}} (per-vendor sheets), {{sum.amount}}, {{sum.tax}}, {{sum.total}}
      anywhere — replaced once.
  {{row.sr}}, {{row.date}}, {{row.vendor}}, {{row.invoice_no}}, {{row.amount}},
  {{row.tax}}, {{row.total}}, {{row.category}}, {{row.remarks}}, {{row.gstin}}, ...
      in ONE row — that row is repeated for every bill, keeping its formatting.

Rows are inserted below the marker row; merged cells and formula references
below it move down with them, and SUM ranges that ended on the marker row are
extended over the new rows.
"""

import copy
import io
import re
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from services.export_safety import sanitize_spreadsheet_cell

MAX_FILE_BYTES = 10 * 1024 * 1024
_RE_MARKER = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")
_RE_REF = re.compile(r"(?<![A-Za-z_!'])(\$?)([A-Z]{1,3})(\$?)(\d+)(?![\d(A-Za-z_])")
_RE_RANGE = re.compile(r"(\$?[A-Z]{1,3}\$?)(\d+):(\$?[A-Z]{1,3}\$?)(\d+)")

ROW_FIELDS = {
    "sr": "Serial number", "date": "Bill date", "vendor": "Vendor", "invoice_no": "Bill / invoice no.",
    "amount": "Amount before tax", "tax": "Tax", "total": "Bill total", "category": "Category",
    "remarks": "Remarks / description", "gstin": "Vendor GSTIN", "pan": "Vendor PAN",
    "place_of_supply": "Place of supply", "hostel_no": "Hostel no.", "payment_method": "Payment method",
    "status": "Review status",
}
GLOBAL_FIELDS = {
    "institution_name": "Institution name", "batch_name": "Batch name", "batch_date_range": "Date range",
    "current_date": "Today's date", "total_amount": "Grand total", "total_tax": "Total tax",
    "total_amount_words": "Grand total in words", "total_receipts": "Number of bills",
    "vendor": "Vendor (one sheet per vendor)", "sum.amount": "Sum of amounts", "sum.tax": "Sum of tax",
    "sum.total": "Sum of totals",
}
_NUMERIC = {"amount", "tax", "total"}


class ExcelTemplateError(ValueError):
    """The uploaded workbook can't be used as a template."""


# ── Inspecting an uploaded workbook ─────────────────────────────────────────

def inspect(data: bytes) -> dict:
    """Validate an uploaded .xlsx and report which markers it uses."""
    if len(data) > MAX_FILE_BYTES:
        raise ExcelTemplateError("Excel file is larger than 10 MB")
    try:
        wb = load_workbook(io.BytesIO(data))
    except Exception as e:
        raise ExcelTemplateError("Not a readable .xlsx file (save it as Excel Workbook .xlsx)") from e
    found, row_fields, warnings = set(), set(), []
    for ws in wb.worksheets:
        marker_rows = set()
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    for name in _RE_MARKER.findall(cell.value):
                        found.add(name)
                        if name.startswith("row."):
                            marker_rows.add(cell.row)
                            row_fields.add(name[4:])
        if len(marker_rows) > 1:
            warnings.append(f"Sheet '{ws.title}': {{{{row.…}}}} markers are on several rows "
                            f"({', '.join(map(str, sorted(marker_rows)))}); only the first is repeated.")
    unknown = sorted(n for n in found if (n.startswith("row.") and n[4:] not in ROW_FIELDS)
                     or (not n.startswith("row.") and n not in GLOBAL_FIELDS))
    if unknown:
        warnings.append("Unknown markers (left blank): " + ", ".join("{{" + u + "}}" for u in unknown))
    if not row_fields:
        warnings.append("No {{row.…}} markers found — bills won't be listed. Put markers like "
                        "{{row.date}} and {{row.total}} in one table row.")
    return {"placeholders": sorted(found), "row_fields": sorted(row_fields),
            "sheets": [ws.title for ws in wb.worksheets], "warnings": warnings}


# ── Filling ─────────────────────────────────────────────────────────────────

def _as_date(value):
    if isinstance(value, (date, datetime)):
        return value
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return value


def _row_value(field: str, rec: dict, sr: int):
    if field == "sr":
        return sr
    if field == "vendor":
        return rec.get("normalized_vendor") or rec.get("vendor")
    value = rec.get(field)
    if field in _NUMERIC:
        try:
            return round(float(value), 2) if value not in (None, "") else None
        except (TypeError, ValueError):
            return value
    if field == "date":
        return _as_date(value)
    return value


def _substitute(text: str, lookup) -> object:
    """Replace markers in a cell. A cell that is exactly one marker gets the raw
    (typed) value, so numbers and dates stay numbers and dates in Excel."""
    whole = _RE_MARKER.fullmatch(text.strip())
    if whole:
        return sanitize_spreadsheet_cell(lookup(whole.group(1)))
    result = _RE_MARKER.sub(lambda m: "" if (v := lookup(m.group(1))) is None else str(v), text)
    if text.lstrip().startswith("="):
        return result
    return sanitize_spreadsheet_cell(result)


def _shift_formula(formula: str, marker_row: int, extra: int) -> str:
    """After inserting `extra` rows below marker_row: extend ranges ending on it, move refs below it."""
    def fix_range(m):
        c1, r1, c2, r2 = m.group(1), int(m.group(2)), m.group(3), int(m.group(4))
        if r2 == marker_row and r1 <= marker_row:
            r2 += extra
        elif r1 > marker_row:
            r1, r2 = r1 + extra, r2 + extra
        return f"{c1}{r1}:{c2}{r2}"

    def fix_ref(m):
        row = int(m.group(4))
        return f"{m.group(1)}{m.group(2)}{m.group(3)}{row + extra if row > marker_row else row}"

    # Ranges first; then single refs outside ranges (placeholders protect ranges from double shifting)
    ranges = []
    def stash(m):
        ranges.append(fix_range(m))
        return f"\x00{len(ranges) - 1}\x00"
    out = _RE_RANGE.sub(stash, formula)
    out = _RE_REF.sub(fix_ref, out)
    return re.sub(r"\x00(\d+)\x00", lambda m: ranges[int(m.group(1))], out)


def _fill_sheet(ws, rows: list[dict], values: dict):
    marker_row = next((c.row for r in ws.iter_rows() for c in r
                       if isinstance(c.value, str) and "{{row." in c.value), None)

    if marker_row is not None:
        extra = max(len(rows) - 1, 0)
        template = [(c.column, c.value, copy.copy(c._style)) for c in ws[marker_row]]
        height = ws.row_dimensions[marker_row].height
        if extra:
            below = [m for m in ws.merged_cells.ranges if m.min_row > marker_row]
            for m in below:
                ws.unmerge_cells(str(m))
            for row in ws.iter_rows(min_row=1):
                for c in row:
                    if isinstance(c.value, str) and c.value.startswith("="):
                        c.value = _shift_formula(c.value, marker_row, extra)
            ws.insert_rows(marker_row + 1, extra)
            for m in below:
                ws.merge_cells(start_row=m.min_row + extra, start_column=m.min_col,
                               end_row=m.max_row + extra, end_column=m.max_col)
        for i, rec in enumerate(rows or [{}]):
            r = marker_row + i
            if height:
                ws.row_dimensions[r].height = height
            for col, value, style in template:
                cell = ws.cell(row=r, column=col)
                cell._style = copy.copy(style)
                if isinstance(value, str) and "{{" in value:
                    lookup = (lambda name, rec=rec, sr=i + 1:
                              _row_value(name[4:], rec, sr) if name.startswith("row.") and rows
                              else values.get(name))
                    new = _substitute(value, lookup)
                    if isinstance(new, (date, datetime)) and cell.number_format == "General":
                        cell.number_format = "DD-MM-YYYY"
                    cell.value = new
                elif i > 0:
                    cell.value = value

    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and "{{" in cell.value:
                cell.value = _substitute(cell.value, lambda name: values.get(name))


def fill(template_file: Path, receipts: list[dict], context: dict, group_by: str = "none") -> io.BytesIO:
    """Return the user's workbook filled with the bills (optionally one sheet per vendor)."""
    wb = load_workbook(template_file)
    receipts = sorted(receipts, key=lambda r: (str(r.get("date") or ""), r.get("id") or 0))

    def values_for(rows, vendor=None):
        v = {k: context.get(k) for k in GLOBAL_FIELDS if k in context}
        v["vendor"] = vendor or ""
        for f in ("amount", "tax", "total"):
            v[f"sum.{f}"] = round(sum(float(r.get(f) or 0) for r in rows), 2)
        if vendor is not None:
            from services.template_context import num_to_words_indian
            v["total_amount"] = v["sum.total"]
            v["total_amount_words"] = num_to_words_indian(v["sum.total"])
            v["total_receipts"] = str(len(rows))
        return v

    originals = list(wb.worksheets)
    if group_by == "vendor":
        groups: dict[str, list[dict]] = {}
        for r in receipts:
            groups.setdefault((r.get("normalized_vendor") or r.get("vendor") or "Unknown vendor").strip(), []).append(r)
        for src in originals:
            for vendor, rows in groups.items():
                ws = wb.copy_worksheet(src)
                base = re.sub(r"[\[\]:*?/\\]", "-", vendor)[:28] or "Vendor"
                name, n = base, 2
                while name in wb.sheetnames:
                    name, n = f"{base[:25]}-{n}", n + 1
                ws.title = name
                _fill_sheet(ws, rows, values_for(rows, vendor))
            wb.remove(src)
    else:
        for ws in originals:
            _fill_sheet(ws, receipts, values_for(receipts))

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


# ── Starter file and previews ───────────────────────────────────────────────

def starter_workbook() -> bytes:
    """A small example form showing how the markers work."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    wb = Workbook()
    ws = wb.active
    ws.title = "Bill Register"
    thin = Side(style="thin", color="94A3B8")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    ws.merge_cells("A1:F1")
    ws["A1"] = "{{institution_name}} — Bill Register"
    ws["A1"].font = Font(bold=True, size=14)
    ws.merge_cells("A2:F2")
    ws["A2"] = "Period: {{batch_date_range}}"
    headers = ["Sr.", "Date", "Vendor", "Bill No.", "Remarks", "Amount (Rs.)"]
    markers = ["{{row.sr}}", "{{row.date}}", "{{row.vendor}}", "{{row.invoice_no}}", "{{row.remarks}}", "{{row.total}}"]
    for i, (h, m) in enumerate(zip(headers, markers), 1):
        head = ws.cell(row=4, column=i, value=h)
        head.font, head.fill, head.border = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E79"), box
        cell = ws.cell(row=5, column=i, value=m)
        cell.border = box
    ws["F5"].number_format = "#,##,##0.00"
    ws["B5"].number_format = "DD-MM-YYYY"
    ws["E6"] = "Total"
    ws["E6"].font = Font(bold=True)
    ws["F6"] = "=SUM(F5:F5)"
    ws["F6"].font, ws["F6"].number_format = Font(bold=True), "#,##,##0.00"
    ws.merge_cells("A8:F8")
    ws["A8"] = "Amount in words: {{total_amount_words}}"
    ws["A11"], ws["E11"] = "Prepared by", "Approved by"
    for col, width in zip("ABCDEF", (6, 12, 28, 14, 30, 14)):
        ws.column_dimensions[col].width = width
    ws["A13"] = ("How it works: the row with {{row.…}} markers is repeated for every bill. "
                 "Other {{…}} markers are filled once. Keep your own fonts, borders and logo.")
    ws["A13"].alignment = Alignment(wrap_text=True)
    ws.merge_cells("A13:F14")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _display_value(ws, cell, depth: int = 0):
    """What Excel would show in a cell. Only SUM formulas are evaluated (enough for totals rows)."""
    value = cell.value
    if isinstance(value, str) and value.startswith("="):
        m = re.fullmatch(r"=\s*SUM\(([^)]*)\)\s*", value, re.IGNORECASE)
        if not m or depth > 3:
            return ""
        total = 0.0
        for part in m.group(1).split(","):
            try:
                cells = ws[part.strip().replace("$", "")]
            except (ValueError, KeyError):
                return ""
            if not isinstance(cells, tuple):
                cells = ((cells,),)
            elif cells and not isinstance(cells[0], tuple):
                cells = (cells,)
            for row in cells:
                for c in row:
                    v = _display_value(ws, c, depth + 1)
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        total += v
        return round(total, 2)
    return value


def preview_png(workbook: io.BytesIO, width: int = 360, max_rows: int = 28, max_cols: int = 8) -> bytes:
    """Rough picture of the first sheet (for gallery cards and the builder preview)."""
    from PIL import Image, ImageDraw, ImageFont
    from services.voucher_service import format_inr
    ws = load_workbook(workbook, data_only=False).worksheets[0]
    rows = min(ws.max_row, max_rows)
    cols = min(ws.max_column, max_cols)
    widths = [max(6.0, (ws.column_dimensions[get_column_letter(c)].width or 9)) for c in range(1, cols + 1)]
    scale = (width - 20) / sum(widths)
    xs = [10.0]
    for w in widths:
        xs.append(xs[-1] + w * scale)
    fs = max(8, round(width / 60))
    row_h = fs + 8
    img = Image.new("RGB", (width, int(width * 1.414)), "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", fs)
        bold = ImageFont.truetype("arialbd.ttf", fs)
    except OSError:
        font = bold = ImageFont.load_default()

    # Merged ranges: the top-left cell spans the whole range; the rest are hidden.
    span, hidden = {}, set()
    for rng in ws.merged_cells.ranges:
        span[(rng.min_row, rng.min_col)] = (rng.max_row, min(rng.max_col, cols))
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                if (r, c) != (rng.min_row, rng.min_col):
                    hidden.add((r, c))

    def text_of(value):
        if value is None or value == "":
            return ""
        if isinstance(value, (date, datetime)):
            return value.strftime("%d-%m-%Y")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return format_inr(value)
        return str(value)

    def fit(text, f, room):
        if d.textlength(text, font=f) <= room:
            return text
        while text and d.textlength(text + "…", font=f) > room:
            text = text[:-1]
        return text + "…" if text else ""

    y0 = 16
    for r in range(1, rows + 1):
        y = y0 + (r - 1) * row_h
        for c in range(1, cols + 1):
            if (r, c) in hidden:
                continue
            cell = ws.cell(row=r, column=c)
            end_r, end_c = span.get((r, c), (r, c))
            x1, x2 = xs[c - 1], xs[min(end_c, cols)]
            y2 = y0 + min(end_r, rows) * row_h
            fill = cell.fill.fgColor.rgb if cell.fill and cell.fill.fill_type == "solid" else None
            dark = isinstance(fill, str) and len(fill) >= 6 and fill[-6:].upper() not in ("FFFFFF", "000000")
            if isinstance(fill, str) and len(fill) >= 6 and fill != "00000000":
                d.rectangle([x1, y, x2, y2], fill="#" + fill[-6:])
            b = cell.border
            if b and any(side is not None and side.style for side in (b.left, b.right, b.top, b.bottom)):
                d.rectangle([x1, y, x2, y2], outline="#94A3B8")
            value = _display_value(ws, cell)
            text = text_of(value)
            if not text:
                continue
            f = bold if cell.font and cell.font.b else font
            numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
            room = x2 - x1 - 6
            # Like Excel, left-aligned text runs on into empty cells to its right.
            if not numeric and (r, c) not in span:
                k = c + 1
                while (k <= cols and (r, k) not in hidden and ws.cell(row=r, column=k).value in (None, "")
                       and d.textlength(text, font=f) > room):
                    room = xs[k] - x1 - 6
                    k += 1
            text = fit(text, f, room)
            align = cell.alignment.horizontal if cell.alignment else None
            tw = d.textlength(text, font=f)
            if align == "center" or (align == "centerContinuous"):
                tx = x1 + (x2 - x1 - tw) / 2
            elif align == "right" or (numeric and align is None):
                tx = x2 - 3 - tw
            else:
                tx = x1 + 3
            d.text((tx, y + (y2 - y - fs) / 2 - 1), text, fill="white" if dark else "#1E293B", font=f)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
