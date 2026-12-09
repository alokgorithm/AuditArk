"""Multi-sheet Excel workbook generation using openpyxl."""

import io
import sqlite3

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, numbers
from openpyxl.utils import get_column_letter

from services.export_safety import sanitize_spreadsheet_cell
from services.query_engine import query_receipts
from database.connection import get_db
from services.settings_service import get_field_config

HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
HEADER_FILL = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
ALT_ROW_FILL = PatternFill(start_color="F2F7FB", end_color="F2F7FB", fill_type="solid")
CURRENCY_FMT = '#,##0.00'

# Maps db column names to display labels
COLUMN_LABELS = {
    "id": "ID",
    "batch_id": "Batch",
    "vendor": "Vendor",
    "normalized_vendor": "Normalized Vendor",
    "date": "Date",
    "invoice_no": "Invoice No",
    "amount": "Amount",
    "tax": "Tax",
    "total": "Total",
    "category": "Category",
    "hostel_no": "Hostel",
    "account_no": "Account No",
    "ifsc": "IFSC",
    "remarks": "Remarks",
    "gstin": "GSTIN",
    "pan": "PAN",
    "currency": "Currency",
    "payment_method": "Payment Method",
    "due_date": "Due Date",
    "discount": "Discount",
    "po_number": "PO Number",
    "place_of_supply": "Place of Supply",
    "status": "Status",
}

CURRENCY_COLUMNS = {"amount", "tax", "total", "discount"}


def _style_header(ws, col_count: int):
    for col in range(1, col_count + 1):
        cell = ws.cell(row=1, column=col)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center")
    ws.freeze_panes = "A2"


def _auto_width(ws):
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val = str(cell.value) if cell.value is not None else ""
            max_len = max(max_len, len(val))
        ws.column_dimensions[col_letter].width = min(max_len + 3, 40)


def _apply_alt_rows(ws, start_row: int, end_row: int, col_count: int):
    for row in range(start_row, end_row + 1):
        if row % 2 == 0:
            for col in range(1, col_count + 1):
                ws.cell(row=row, column=col).fill = ALT_ROW_FILL


def _format_currency_cols(ws, cols: list[int], start_row: int, end_row: int):
    for row in range(start_row, end_row + 1):
        for col in cols:
            cell = ws.cell(row=row, column=col)
            cell.number_format = CURRENCY_FMT
            cell.alignment = Alignment(horizontal="right")


def generate_excel(conn: sqlite3.Connection, **filters) -> io.BytesIO:
    """Generate a multi-sheet Excel workbook. Returns bytes buffer."""
    _, receipts = query_receipts(conn, **filters)
    return build_workbook(conn, receipts)


def _float(v):
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def generate_draft_excel(conn: sqlite3.Connection, batch_id: int, rows: list[dict]) -> io.BytesIO:
    """Same workbook as a normal export, for drafts that are not in the database yet."""
    return build_workbook(conn, draft_receipts(rows, batch_id))


def draft_receipts(rows: list[dict], batch_id: int) -> list[dict]:
    """Drafts from the staging screen shaped like receipt rows, for any exporter."""
    receipts = []
    for i, r in enumerate(rows, 1):
        d = {k: (v if v != "" else None) for k, v in r.items() if not isinstance(v, (dict, list))}
        for k in ("amount", "tax", "total", "discount", "shipping_amount", "amount_paid", "amount_remaining"):
            if k in d:
                d[k] = _float(d[k])
        try:
            d["hostel_no"] = int(d["hostel_no"]) if d.get("hostel_no") is not None else None
        except (TypeError, ValueError):
            d["hostel_no"] = None
        d["id"] = i
        d["batch_id"] = batch_id
        d["status"] = d.get("status") or "draft"
        d.setdefault("category", None)
        # Not normalize_vendor(): it adds new vendors, and a draft export writes nothing.
        d["normalized_vendor"] = " ".join(str(d.get("vendor") or "").upper().split()) or None
        for k in ("account_no", "ifsc", "remarks", "amount", "tax", "total"):
            d.setdefault(k, None)
        receipts.append(d)
    return receipts


def build_workbook(conn: sqlite3.Connection, receipts: list[dict]) -> io.BytesIO:
    """The export workbook (raw data, vendor, category and hostel sheets) for these receipts."""
    # Read field config for dynamic export columns
    field_config = get_field_config(conn)
    export_columns = field_config.get("export_columns", [])
    if not export_columns:
        export_columns = field_config.get("table_columns", [])

    wb = Workbook()

    # --- Sheet 1: Raw_Data (dynamic columns from settings) ---
    ws = wb.active
    ws.title = "Raw_Data"

    # Build dynamic columns: always include ID + Batch, then user's selected export columns
    raw_columns = ["id", "batch_id"] + [c for c in export_columns if c not in ("id", "batch_id", "status")]
    # Always include status at the end
    if "status" not in raw_columns:
        raw_columns.append("status")

    headers = [COLUMN_LABELS.get(c, c.replace("_", " ").title()) for c in raw_columns]
    ws.append(headers)
    _style_header(ws, len(headers))

    # Track which columns are currency for formatting
    currency_col_indices = []
    for i, col in enumerate(raw_columns, 1):
        if col in CURRENCY_COLUMNS:
            currency_col_indices.append(i)

    for r in receipts:
        row_data = []
        for col in raw_columns:
            row_data.append(sanitize_spreadsheet_cell(r.get(col)))
        ws.append(row_data)

    _apply_alt_rows(ws, 2, len(receipts) + 1, len(headers))
    if currency_col_indices:
        _format_currency_cols(ws, currency_col_indices, 2, len(receipts) + 1)
    _auto_width(ws)

    # --- Sheet 2: Vendor_Summary ---
    ws2 = wb.create_sheet("Vendor_Summary")
    vendor_agg = {}
    for r in receipts:
        v = r["normalized_vendor"] or "UNKNOWN"
        if v not in vendor_agg:
            vendor_agg[v] = {"amount": 0, "tax": 0, "total": 0, "count": 0}
        vendor_agg[v]["amount"] += r["amount"] or 0
        vendor_agg[v]["tax"] += r["tax"] or 0
        vendor_agg[v]["total"] += r["total"] or 0
        vendor_agg[v]["count"] += 1

    ws2.append(["Vendor", "Total Amount", "Total Tax", "Grand Total", "Count"])
    _style_header(ws2, 5)
    row_num = 2
    for v in sorted(vendor_agg.keys()):
        d = vendor_agg[v]
        ws2.append([sanitize_spreadsheet_cell(v), round(d["amount"], 2), round(d["tax"], 2), round(d["total"], 2), d["count"]])
        row_num += 1
    _apply_alt_rows(ws2, 2, row_num - 1, 5)
    _format_currency_cols(ws2, [2, 3, 4], 2, row_num - 1)
    _auto_width(ws2)

    # --- Sheet 3: Category_Summary ---
    ws3 = wb.create_sheet("Category_Summary")
    cat_agg = {}
    for r in receipts:
        c = r["category"] or "Uncategorized"
        if c not in cat_agg:
            cat_agg[c] = {"total": 0, "count": 0}
        cat_agg[c]["total"] += r["total"] or 0
        cat_agg[c]["count"] += 1

    ws3.append(["Category", "Total Amount", "Count"])
    _style_header(ws3, 3)
    row_num = 2
    for c in sorted(cat_agg.keys()):
        ws3.append([sanitize_spreadsheet_cell(c), round(cat_agg[c]["total"], 2), cat_agg[c]["count"]])
        row_num += 1
    _apply_alt_rows(ws3, 2, row_num - 1, 3)
    _format_currency_cols(ws3, [2], 2, row_num - 1)
    _auto_width(ws3)

    # --- Hostel sheets ---
    hostel_data = {}
    for r in receipts:
        h = r["hostel_no"]
        if h is None:
            continue
        if h not in hostel_data:
            hostel_data[h] = {}
        v = r["normalized_vendor"] or "UNKNOWN"
        if v not in hostel_data[h]:
            hostel_data[h][v] = {"account_no": r["account_no"], "ifsc": r["ifsc"], "total": 0, "remarks": r["remarks"] or ""}
        hostel_data[h][v]["total"] += r["total"] or 0
        if r["account_no"]:
            hostel_data[h][v]["account_no"] = r["account_no"]
        if r["ifsc"]:
            hostel_data[h][v]["ifsc"] = r["ifsc"]

    for h in sorted(hostel_data.keys()):
        ws_h = wb.create_sheet(f"Hostel_{h}")
        ws_h.append(["Sr", "Vendor Name", "Account No", "IFSC", "Amount", "Remarks"])
        _style_header(ws_h, 6)
        row_num = 2
        grand = 0
        for i, v in enumerate(sorted(hostel_data[h].keys()), 1):
            d = hostel_data[h][v]
            ws_h.append([
                i,
                sanitize_spreadsheet_cell(v),
                sanitize_spreadsheet_cell(d["account_no"]),
                sanitize_spreadsheet_cell(d["ifsc"]),
                round(d["total"], 2),
                sanitize_spreadsheet_cell(d["remarks"]),
            ])
            grand += d["total"]
            row_num += 1
        # Total row
        ws_h.append(["", "", "", "TOTAL", round(grand, 2), ""])
        ws_h.cell(row=row_num, column=4).font = Font(bold=True)
        ws_h.cell(row=row_num, column=5).font = Font(bold=True)
        _apply_alt_rows(ws_h, 2, row_num - 1, 6)
        _format_currency_cols(ws_h, [5], 2, row_num, )
        _auto_width(ws_h)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
