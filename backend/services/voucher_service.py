"""Purchase-voucher exports (institution / hostel payment vouchers).

A voucher is one "Bill for cash/credit purchase" form: a ruled table of bills
paid to one vendor, followed by a certificate page for the purchase committee,
store-keeper, supervisor and warden signatures. Every piece of text, the
grouping, the Particulars wording and the voucher numbering come from the
template's `voucher_json`, so each institution can match its own paper form.

Particulars / Remarks patterns use {placeholders}; wrap optional parts in [ ]
and the whole part is dropped when any placeholder inside it is empty:
    "[Bill No. {invoice_no}][ — {remarks}]"
"""

import copy
import csv
import io
import json
import re
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from services.export_safety import sanitize_spreadsheet_cell
from services.template_context import num_to_words_indian

PLACEHOLDERS = ["invoice_no", "remarks", "category", "vendor", "date", "amount", "hostel_no", "gstin"]

PARTICULARS_SUGGESTIONS = [
    {"label": "Bill No. + remarks", "pattern": "[Bill No. {invoice_no}][ — {remarks}]"},
    {"label": "Remarks only", "pattern": "{remarks}"},
    {"label": "Bill No. only", "pattern": "[Bill No. {invoice_no}]"},
    {"label": "Category + Bill No.", "pattern": "[{category}][ (Bill No. {invoice_no})]"},
    {"label": "Vendor + Bill No.", "pattern": "{vendor}[, Bill No. {invoice_no}]"},
]

DEFAULT_VOUCHER = {
    "subtitle": "Bill for cash/credit purchase made by purchase committee members",
    "group_by": "vendor",                     # "vendor" | "bill"
    "particulars": "[Bill No. {invoice_no}][ — {remarks}]",
    "remarks": "",
    "show_qty_rate": True,
    "date_format": "%d-%m-%Y",
    "dated": "export_date",                   # "export_date" | "last_bill_date" | "blank"
    "numbering": {"enabled": True, "prefix": "", "next": 1, "pad": 3},
    "certificate_title": "Certificate",
    "certificate": [
        {"type": "text", "text": "1. Certified that purchase has been made on the lowest rate keeping in view "
                                 "the quality of the item.\n2. Certified that the item has been Purchase by the "
                                 "Purchase Committee and the purchase has been attached at the lowest rates on "
                                 "the basis of personal enquiry."},
        {"type": "signatures", "labels": ["Purchase Committee\n\n1\n\n2"], "align": "right"},
        {"type": "text", "text": "Received according to the Weight as entered in the bill and entered on page "
                                 "__________ of Stock Register."},
        {"type": "signatures", "labels": ["STORE-KEEPER"], "align": "center"},
        {"type": "text", "text": "Checked and Passed for Payment/Adjustment for ( Rs. {amount}/- ) "
                                 "Rs. {amount_words}."},
        {"type": "signatures", "labels": ["MHMC", "Hostel Supervisor"]},
        {"type": "signatures", "labels": ["PAY/ADJUSTMENT"], "align": "center"},
        {"type": "text", "text": "Paid Vide Cheque No.__________  Dated__________  For Rs. {amount}/-"},
        {"type": "signatures", "labels": ["Warden", "Warden"]},
        {"type": "signatures", "labels": ["Signature Of Supplier"], "align": "center"},
    ],
}

_RE_OPTIONAL = re.compile(r"\[([^\[\]]*)\]")
_RE_PLACEHOLDER = re.compile(r"\{(\w+)\}")


# ── Config ─────────────────────────────────────────────────────────────────

def load_config(template: dict) -> dict:
    """Template's voucher settings merged over the defaults (missing keys filled in)."""
    cfg = copy.deepcopy(DEFAULT_VOUCHER)
    raw = template.get("voucher_json")
    if raw:
        try:
            user = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            user = {}
        for key, val in user.items():
            if key == "numbering" and isinstance(val, dict):
                cfg["numbering"].update(val)
            else:
                cfg[key] = val
    return cfg


# ── Formatting helpers ─────────────────────────────────────────────────────

def format_inr(value: float) -> str:
    """Indian digit grouping: 125430.5 -> '1,25,430.50', 1600 -> '1,600'."""
    value = round(float(value or 0), 2)
    negative = value < 0
    whole, frac = divmod(abs(value), 1)
    digits = str(int(whole))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups + [tail])
    text = digits if round(frac, 2) == 0 else f"{digits}.{round(frac * 100):02d}"
    return f"-{text}" if negative else text


def _fmt_date(value, fmt: str) -> str:
    if not value:
        return ""
    for parse in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(str(value)[:19], parse).strftime(fmt)
        except ValueError:
            continue
    return str(value)


def fill_pattern(pattern: str, values: dict) -> str:
    """Fill {placeholders}; drop [optional parts] whose placeholders are empty."""
    def value_of(name):
        v = values.get(name)
        return "" if v is None else str(v).strip()

    def optional(m):
        part = m.group(1)
        names = _RE_PLACEHOLDER.findall(part)
        if any(not value_of(n) for n in names):
            return ""
        return _RE_PLACEHOLDER.sub(lambda p: value_of(p.group(1)), part)

    text = _RE_OPTIONAL.sub(optional, pattern or "")
    text = _RE_PLACEHOLDER.sub(lambda p: value_of(p.group(1)), text)
    text = re.sub(r"\s{2,}", " ", text)
    # Tidy separators left dangling by dropped optional parts (but keep "/-" endings).
    return re.sub(r"^[\s—,;|]+|[\s—,;|]+$", "", text)


# ── Building vouchers ──────────────────────────────────────────────────────

def _row_values(r: dict, cfg: dict) -> dict:
    amount = float(r.get("total") or 0)
    return {
        "invoice_no": r.get("invoice_no"),
        "remarks": r.get("remarks"),
        "category": r.get("category"),
        "vendor": r.get("normalized_vendor") or r.get("vendor"),
        "date": _fmt_date(r.get("date"), cfg["date_format"]),
        "amount": format_inr(amount),
        "hostel_no": r.get("hostel_no"),
        "gstin": r.get("gstin"),
    }


def build_vouchers(receipts: list[dict], cfg: dict, start_no: int | None = None,
                   today: date | None = None) -> list[dict]:
    """Group receipts into vouchers (per vendor or per bill), in date order."""
    today = today or date.today()
    ordered = sorted(receipts, key=lambda r: (str(r.get("date") or ""), r.get("id") or 0))

    groups: dict[str, list[dict]] = {}
    if cfg.get("group_by") == "bill":
        for r in ordered:
            groups[f"{r.get('id')}"] = [r]
    else:
        for r in ordered:
            key = (r.get("normalized_vendor") or r.get("vendor") or "Unknown vendor").strip()
            groups.setdefault(key.upper(), []).append(r)

    numbering = cfg["numbering"]
    number = int(start_no if start_no is not None else numbering.get("next", 1))
    vouchers = []
    for bills in sorted(groups.values(), key=lambda b: (str(b[0].get("date") or ""), b[0].get("id") or 0)):
        rows = []
        for sr, r in enumerate(bills, 1):
            values = _row_values(r, cfg)
            rows.append({
                "sr": sr,
                "date": values["date"],
                "particulars": fill_pattern(cfg["particulars"], values),
                "remarks": fill_pattern(cfg.get("remarks", ""), values),
                "amount": float(r.get("total") or 0),
            })
        total = round(sum(row["amount"] for row in rows), 2)
        if cfg.get("dated") == "blank":
            dated = ""
        elif cfg.get("dated") == "last_bill_date":
            dated = rows[-1]["date"]
        else:
            dated = today.strftime(cfg["date_format"])
        voucher_no = ""
        if numbering.get("enabled"):
            voucher_no = f"{numbering.get('prefix', '')}{number:0{int(numbering.get('pad', 3))}d}"
            number += 1
        vouchers.append({
            "vendor": bills[0].get("normalized_vendor") or bills[0].get("vendor") or "Unknown vendor",
            "rows": rows,
            "total": total,
            "voucher_no": voucher_no,
            "dated": dated,
        })
    return vouchers


def next_number_after(vouchers: list[dict], cfg: dict, start_no: int | None = None) -> int:
    start = int(start_no if start_no is not None else cfg["numbering"].get("next", 1))
    return start + (len(vouchers) if cfg["numbering"].get("enabled") else 0)


def _text_values(v: dict) -> dict:
    return {
        "amount": format_inr(v["total"]),
        "amount_words": num_to_words_indian(v["total"]),
        "vendor": v["vendor"],
        "voucher_no": v["voucher_no"],
        "dated": v["dated"],
        "bill_count": str(len(v["rows"])),
    }


# ── PDF ────────────────────────────────────────────────────────────────────

PAGE_W, PAGE_H = A4
MARGIN = 36
ROW_H = 15.5
BOLD, REGULAR = "Times-Bold", "Times-Roman"


def _wrap(text: str, font: str, size: float, width: float) -> list[str]:
    lines = []
    for para in (text or "").split("\n"):
        words, line = para.split(" "), ""
        for word in words:
            trial = f"{line} {word}".strip()
            if stringWidth(trial, font, size) <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def _resolve_image(path: str | None) -> str | None:
    """Template image path (/data/... upload or /brand/... built-in) -> file on disk, if it exists."""
    if not path:
        return None
    from pathlib import Path
    from config import BRAND_DIR, DATA_DIR
    if path.startswith("/data/"):
        full = Path(DATA_DIR) / path[len("/data/"):]
    elif path.startswith("/brand/"):
        full = BRAND_DIR / Path(path).name
    else:
        full = Path(path)
    return str(full) if full.is_file() else None


class _VoucherPDF:
    def _watermark(self):
        """Faint text or image behind the page content (template watermark settings)."""
        kind = self.tpl.get("watermark_type") or "none"
        if kind == "none":
            return
        c = self.c
        c.saveState()
        opacity = float(self.tpl.get("watermark_opacity") or 0.1)
        c.setFillAlpha(opacity)
        c.setStrokeAlpha(opacity)
        c.translate(PAGE_W / 2, PAGE_H / 2)
        c.rotate(int(self.tpl.get("watermark_rotation") or 0))
        if kind == "text" and self.tpl.get("watermark_text"):
            text = self.tpl["watermark_text"]
            size = max(24, min(72, int(420 / max(len(text), 1) * 1.6)))
            c.setFont(BOLD, size)
            c.setFillColorRGB(0.12, 0.31, 0.47)
            c.drawCentredString(0, -size / 3, text)
        elif kind == "image":
            img = _resolve_image(self.tpl.get("watermark_image_path") or self.tpl.get("logo_path"))
            if img:
                w = PAGE_W * 0.55
                c.drawImage(img, -w / 2, -w / 2, width=w, height=w, mask="auto", preserveAspectRatio=True)
        c.restoreState()

    def _logo(self, top: float) -> float:
        """Header logo; returns how far the header text must move down (top-center only)."""
        img = _resolve_image(self.tpl.get("logo_path"))
        if not img:
            return 0.0
        from reportlab.lib.utils import ImageReader
        iw, ih = ImageReader(img).getSize()
        h = 42.0
        w = h * iw / ih
        pos = self.tpl.get("logo_position") or "top-left"
        x = {"top-left": MARGIN, "top-right": PAGE_W - MARGIN - w}.get(pos, (PAGE_W - w) / 2)
        self.c.drawImage(img, x, top - h, width=w, height=h, mask="auto")
        return h + 6 if pos == "top-center" else 0.0

    def __init__(self, template: dict, cfg: dict):
        self.tpl, self.cfg = template, cfg
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=A4)
        self.c.setTitle(template.get("template_name") or "Purchase Voucher")
        widths = [0.06, 0.13, 0.37, 0.08, 0.09, 0.12, 0.15] if cfg.get("show_qty_rate", True) \
            else [0.07, 0.15, 0.51, 0.0, 0.0, 0.13, 0.14]
        inner = PAGE_W - 2 * MARGIN
        self.cols, x = [], MARGIN
        for w in widths:
            self.cols.append((x, x + w * inner))
            x += w * inner

    # page 1: ruled bill table
    def _header(self, v: dict, continued: bool) -> float:
        self._watermark()
        c, y = self.c, PAGE_H - MARGIN
        y -= self._logo(y)
        for i, line in enumerate((self.tpl.get("header_text") or "").split("\n")):
            if line.strip():
                c.setFont(BOLD, 13 if i == 0 else 14)
                c.drawCentredString(PAGE_W / 2, y - 12, line.strip())
                y -= 17
        for line in [s for s in (self.tpl.get("sub_header") or "").split("\n") if s.strip()] + \
                [self.cfg.get("subtitle") or ""]:
            if line.strip() and "{{" not in line:
                c.setFont(REGULAR, 11)
                c.drawCentredString(PAGE_W / 2, y - 11, line.strip())
                y -= 15
        right = PAGE_W - MARGIN
        for label, value in (("Vr. No.", v["voucher_no"]), ("Dated", v["dated"])):
            y -= 16
            c.setFont(BOLD, 11)
            c.drawRightString(right - 135, y, label)
            c.setFont(REGULAR, 11)
            c.drawString(right - 125, y, value)
            c.line(right - 128, y - 3, right, y - 3)
        y -= 22
        c.setFont(BOLD, 12)
        c.drawString(MARGIN, y, f"Paid To :- {v['vendor']}" + ("  (continued)" if continued else ""))
        return y - 8

    def _table_head(self, y: float) -> float:
        c = self.c
        labels = ["Sr.", "Date", "Particulars", "Qty.", "Rate", "Rs.", "Remarks"]
        c.setFont(BOLD, 10.5)
        c.line(MARGIN, y, PAGE_W - MARGIN, y)
        for (x0, x1), label in zip(self.cols, labels):
            if x1 - x0 < 1:
                continue
            if label == "Rs.":
                c.drawRightString(x1 - 3, y - 11, label)
            elif label in ("Sr.", "Remarks"):
                c.drawString(x0 + 3, y - 11, label)
            else:
                c.drawCentredString((x0 + x1) / 2, y - 11, label)
        y -= ROW_H
        c.line(MARGIN, y, PAGE_W - MARGIN, y)
        return y

    def _rules(self, top: float, bottom: float):
        c = self.c
        c.setLineWidth(0.4)
        y = top - ROW_H
        while y > bottom + 0.5:
            c.line(MARGIN, y, PAGE_W - MARGIN, y)
            y -= ROW_H
        c.setLineWidth(1)
        c.rect(MARGIN, bottom, PAGE_W - 2 * MARGIN, top - bottom + ROW_H)
        for x0, x1 in self.cols[1:]:
            if x1 - x0 >= 1:
                c.line(x0, top + ROW_H, x0, bottom)

    def _bill_pages(self, v: dict):
        c, bottom = self.c, MARGIN + 10
        rows, idx, continued = v["rows"], 0, False
        part_x0, part_x1 = self.cols[2]
        rem_x0, rem_x1 = self.cols[6]
        while True:
            top = self._table_head(self._header(v, continued))
            y = top
            c.setFont(REGULAR, 10.5)
            while idx < len(rows):
                row = rows[idx]
                part = _wrap(row["particulars"], REGULAR, 10.5, part_x1 - part_x0 - 6)
                rem = _wrap(row["remarks"], REGULAR, 9.5, rem_x1 - rem_x0 - 6) if row["remarks"] else []
                needed = max(len(part), len(rem), 1) * ROW_H
                if y - needed < bottom + 2 * ROW_H:
                    break
                base = y - 11
                c.drawCentredString(sum(self.cols[0]) / 2, base, str(row["sr"]))
                c.drawCentredString(sum(self.cols[1]) / 2, base, row["date"])
                for i, line in enumerate(part):
                    c.drawCentredString((part_x0 + part_x1) / 2, base - i * ROW_H, line)
                c.drawRightString(self.cols[5][1] - 3, base, format_inr(row["amount"]))
                c.setFont(REGULAR, 9.5)
                for i, line in enumerate(rem):
                    c.drawString(rem_x0 + 3, base - i * ROW_H, line)
                c.setFont(REGULAR, 10.5)
                y -= needed
                idx += 1
            last_page = idx >= len(rows)
            if last_page:
                y -= ROW_H
                x0, x1 = self.cols[5]
                c.setFont(BOLD, 11)
                c.drawRightString(part_x1 - 3, y - 11, "Total")
                c.drawRightString(x1 - 3, y - 11, format_inr(v["total"]))
                c.setLineWidth(1.2)
                c.rect(x0, y - ROW_H, x1 - x0, ROW_H)
            self._rules(top, bottom)
            c.showPage()
            if last_page:
                return
            continued = True

    # page 2: certificate
    def _certificate(self, v: dict):
        # Lay out once without drawing to measure, then spread the spare height
        # across the signature gaps so the page fills like the printed form.
        blocks = self.cfg.get("certificate", [])
        n_sig = sum(1 for b in blocks if b.get("type") == "signatures") or 1
        used = (PAGE_H - MARGIN - 48) - self._certificate_body(v, extra_gap=0, draw=False)
        spare = (PAGE_H - 2 * MARGIN - 60) - used
        extra = max(0.0, min(60.0, spare / n_sig))
        self._watermark()
        c = self.c
        top = PAGE_H - MARGIN
        y = top - 22
        c.setFont(BOLD, 13)
        title = self.cfg.get("certificate_title") or "Certificate"
        c.drawCentredString(PAGE_W / 2, y, title)
        tw = stringWidth(title, BOLD, 13)
        c.line(PAGE_W / 2 - tw / 2, y - 2, PAGE_W / 2 + tw / 2, y - 2)
        self._certificate_body(v, extra_gap=extra, draw=True)
        c.setLineWidth(1)
        c.rect(MARGIN, MARGIN, PAGE_W - 2 * MARGIN, top - MARGIN)
        c.showPage()

    def _certificate_body(self, v: dict, extra_gap: float, draw: bool) -> float:
        """Draw (or just measure) the certificate blocks; returns the final y."""
        c = self.c
        values = _text_values(v)
        width = PAGE_W - 2 * MARGIN - 20
        y = PAGE_H - MARGIN - 48
        for block in self.cfg.get("certificate", []):
            if block.get("type") == "signatures":
                labels = [fill_pattern(l, values) if "{" in l else l for l in block.get("labels", [])]
                y -= float(block.get("space_before", 42)) + extra_gap
                lowest = y
                for label, (x, anchor) in zip(labels, self._positions(len(labels), block.get("align"))):
                    ly = y
                    for line in label.split("\n"):
                        if draw:
                            c.setFont(BOLD if not line.strip().isdigit() else REGULAR, 11)
                            {"left": c.drawString, "center": c.drawCentredString,
                             "right": c.drawRightString}[anchor](x, ly, line)
                        ly -= 13
                    lowest = min(lowest, ly)
                y = lowest - 8
            else:
                y -= float(block.get("space_before", 10))
                for line in _wrap(fill_pattern(block.get("text", ""), values), REGULAR, 11, width):
                    if draw:
                        c.setFont(REGULAR, 11)
                        c.drawString(MARGIN + 10, y, line)
                    y -= 14
        return y

    @staticmethod
    def _positions(n: int, align: str | None):
        left, right, mid = MARGIN + 10, PAGE_W - MARGIN - 10, PAGE_W / 2
        if n == 1:
            return [{"left": (left, "left"), "right": (right - 60, "center")}.get(align, (mid, "center"))]
        if n == 2:
            return [(left, "left"), (right, "right")]
        step = (right - left) / (n - 1)
        return [(left, "left")] + [(left + step * i, "center") for i in range(1, n - 1)] + [(right, "right")]

    def render(self, vouchers: list[dict]) -> io.BytesIO:
        if not vouchers:
            self.c.setFont(REGULAR, 12)
            self.c.drawCentredString(PAGE_W / 2, PAGE_H / 2, "No bills match the selected filters.")
            self.c.showPage()
        for v in vouchers:
            self._bill_pages(v)
            self._certificate(v)
        self.c.save()
        self.buf.seek(0)
        return self.buf


def render_pdf(template: dict, vouchers: list[dict]) -> io.BytesIO:
    return _VoucherPDF(template, load_config(template)).render(vouchers)


# ── Excel ──────────────────────────────────────────────────────────────────

def render_excel(template: dict, vouchers: list[dict]) -> io.BytesIO:
    cfg = load_config(template)
    wb = Workbook()
    wb.remove(wb.active)
    thin = Side(style="thin")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    used = set()
    for v in vouchers or [{"vendor": "No bills", "rows": [], "total": 0, "voucher_no": "", "dated": ""}]:
        name = re.sub(r"[\[\]:*?/\\]", "-", (v["voucher_no"] or v["vendor"]))[:28] or "Voucher"
        base, n = name, 2
        while name in used:
            name, n = f"{base[:25]}-{n}", n + 1
        used.add(name)
        ws = wb.create_sheet(name)
        for col, width in zip("ABCDEFG", (6, 12, 44, 8, 10, 14, 20)):
            ws.column_dimensions[col].width = width
        r = 1
        header_lines = [l for l in (template.get("header_text") or "").split("\n") if l.strip()]
        sub_lines = [l for l in (template.get("sub_header") or "").split("\n") if l.strip() and "{{" not in l]
        for line, bold in [(l, True) for l in header_lines] + [(l, False) for l in sub_lines + [cfg.get("subtitle") or ""] if l]:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=7)
            ws.cell(r, 1, sanitize_spreadsheet_cell(line.strip())).font = Font(bold=bold, size=13 if bold else 11)
            ws.cell(r, 1).alignment = Alignment(horizontal="center")
            r += 1
        ws.cell(r, 5, "Vr. No.").font = Font(bold=True)
        ws.cell(r, 6, sanitize_spreadsheet_cell(v["voucher_no"]))
        ws.cell(r + 1, 5, "Dated").font = Font(bold=True)
        ws.cell(r + 1, 6, sanitize_spreadsheet_cell(v["dated"]))
        r += 3
        ws.cell(r, 1, sanitize_spreadsheet_cell(f"Paid To :- {v['vendor']}")).font = Font(bold=True, size=12)
        r += 1
        for i, label in enumerate(["Sr.", "Date", "Particulars", "Qty.", "Rate", "Rs.", "Remarks"], 1):
            cell = ws.cell(r, i, label)
            cell.font, cell.border = Font(bold=True), box
            cell.alignment = Alignment(horizontal="center")
        for row in v["rows"]:
            r += 1
            vals = [row["sr"], row["date"], row["particulars"], None, None, row["amount"], row["remarks"]]
            for i, val in enumerate(vals, 1):
                cell = ws.cell(r, i, sanitize_spreadsheet_cell(val))
                cell.border = box
                cell.alignment = Alignment(wrap_text=True, vertical="top",
                                           horizontal="center" if i in (1, 2) else None)
            ws.cell(r, 6).number_format = "#,##,##0.00"
        r += 1
        ws.cell(r, 5, "Total").font = Font(bold=True)
        total = ws.cell(r, 6, v["total"])
        total.font, total.border, total.number_format = Font(bold=True), box, "#,##,##0.00"
        r += 2
        values = _text_values(v)
        ws.cell(r, 1, sanitize_spreadsheet_cell(cfg.get("certificate_title") or "Certificate")).font = Font(bold=True, size=12, underline="single")
        for block in cfg.get("certificate", []):
            r += 1 if block.get("type") != "signatures" else 3
            text = fill_pattern(block.get("text", ""), values) if block.get("type") != "signatures" \
                else "        ".join(l.replace("\n", " ").strip() for l in block.get("labels", []))
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=7)
            cell = ws.cell(r, 1, sanitize_spreadsheet_cell(text))
            cell.alignment = Alignment(wrap_text=True, vertical="top",
                                       horizontal="right" if block.get("type") == "signatures" else None)
            if block.get("type") == "signatures":
                cell.font = Font(bold=True)
            else:
                ws.row_dimensions[r].height = 15 * max(1, len(text) // 90 + text.count("\n") + 1)
        ws.print_options.horizontalCentered = True
        ws.page_setup.fitToWidth = 1
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


# ── CSV ────────────────────────────────────────────────────────────────────

def render_csv(vouchers: list[dict]) -> io.BytesIO:
    text = io.StringIO()
    w = csv.writer(text)
    w.writerow(["Vr. No.", "Dated", "Paid To", "Sr.", "Date", "Particulars", "Rs.", "Remarks"])
    for v in vouchers:
        for row in v["rows"]:
            w.writerow([
                sanitize_spreadsheet_cell(v["voucher_no"]),
                sanitize_spreadsheet_cell(v["dated"]),
                sanitize_spreadsheet_cell(v["vendor"]),
                row["sr"],
                sanitize_spreadsheet_cell(row["date"]),
                sanitize_spreadsheet_cell(row["particulars"]),
                f"{row['amount']:.2f}",
                sanitize_spreadsheet_cell(row["remarks"]),
            ])
    return io.BytesIO(text.getvalue().encode("utf-8-sig"))  # BOM so Excel opens it as UTF-8
