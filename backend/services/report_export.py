"""Save the on-screen reports (vendor, monthly, hostel, yearly) as PDF or Excel.

Each report is first turned into a small document model — a title plus
sections of tables — so the PDF and the Excel file always show the same
figures as the Reports page.
"""

import io
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

from config import BRAND_DIR
from services import report_engine
from services.export_safety import sanitize_spreadsheet_cell, xml_escape
from services.voucher_service import format_inr

MONTHS = ["", "January", "February", "March", "April", "May", "June",
          "July", "August", "September", "October", "November", "December"]
REPORT_TYPES = ("vendor", "monthly", "hostel", "yearly")


class ReportParamsError(ValueError):
    """A required filter for the chosen report is missing."""


@dataclass
class Section:
    heading: str
    headers: list[str]
    rows: list[list]
    money_cols: set[int] = field(default_factory=set)   # right-aligned, Indian grouping
    total_label_col: int = 0
    total_cols: set[int] = field(default_factory=set)   # summed in the TOTAL row
    widths: list[float] | None = None                    # relative column widths


@dataclass
class ReportDoc:
    title: str
    subtitle: str
    sections: list[Section]
    summary: list[tuple[str, str]] = field(default_factory=list)
    signature: bool = False
    file_stem: str = "report"


def _month_label(ym: str) -> str:
    try:
        return f"{MONTHS[int(ym[5:7])][:3]} {ym[:4]}"
    except (ValueError, IndexError):
        return ym


def _date(d) -> str:
    try:
        return datetime.strptime(str(d)[:10], "%Y-%m-%d").strftime("%d-%m-%Y")
    except ValueError:
        return str(d or "")


def _institution(conn) -> str:
    for key in ("institution_name", "institution"):
        try:
            row = conn.execute("SELECT value FROM user_settings WHERE key = ?", (key,)).fetchone()
        except sqlite3.Error:
            return ""
        if row and row[0]:
            return str(row[0])
    return ""


def build(conn: sqlite3.Connection, report_type: str, vendor: str | None = None, month: int | None = None,
          year: int | None = None, hostel_no: int | None = None) -> ReportDoc:
    if report_type not in REPORT_TYPES:
        raise ReportParamsError(f"Unknown report type: {report_type}")
    need = {"vendor": ["vendor"], "monthly": ["month", "year"], "hostel": ["hostel_no", "month", "year"],
            "yearly": ["year"]}[report_type]
    given = {"vendor": vendor, "month": month, "year": year, "hostel_no": hostel_no}
    missing = [n.replace("_no", " no.").capitalize() for n in need if not given[n]]
    if missing:
        raise ReportParamsError("Please choose: " + ", ".join(missing))

    inst = _institution(conn)
    made = f"Generated {datetime.now().strftime('%d-%m-%Y %H:%M')}"

    def sub(period: str) -> str:
        return "  ·  ".join(p for p in (inst, period, made) if p)

    if report_type == "vendor":
        r = report_engine.vendor_report(conn, vendor, month, year)
        period = f"{MONTHS[month]} {year}" if month and year else (str(year) if year else "All dates")
        fs = r["final_summary"]
        return ReportDoc(
            title=f"Vendor Report — {vendor}", subtitle=sub(period), file_stem=f"Vendor_Report_{vendor}_{period}",
            sections=[
                Section("All bills", ["Date", "Invoice No.", "Hostel", "Amount (Rs.)", "Tax (Rs.)", "Total (Rs.)"],
                        [[_date(e["date"]), e["invoice_no"] or "", e["hostel_no"] or "", e["amount"], e["tax"],
                          e["total"]] for e in r["all_entries"]],
                        money_cols={3, 4, 5}, total_label_col=0, total_cols={3, 4, 5},
                        widths=[1.2, 1.6, 0.8, 1.2, 1.1, 1.2]),
                Section("Month-wise summary", ["Month", "Amount (Rs.)", "Tax (Rs.)", "Total (Rs.)", "Bills"],
                        [[_month_label(m["month"]), m["total_amount"], m["total_tax"], m["grand_total"],
                          m["entries"]] for m in r["monthly_summary"]],
                        money_cols={1, 2, 3}, total_cols={1, 2, 3, 4}),
            ],
            summary=[("Bills", str(fs["total_entries"])), ("Amount", format_inr(fs["total_amount"])),
                     ("Tax", format_inr(fs["total_tax"])), ("Grand total (Rs.)", format_inr(fs["grand_total"]))],
        )

    if report_type == "monthly":
        r = report_engine.monthly_report(conn, month, year)
        period = f"{MONTHS[month]} {year}"
        return ReportDoc(
            title=f"Monthly Report — {period}", subtitle=sub(""), file_stem=f"Monthly_Report_{period}",
            sections=[Section("Vendor-wise totals", ["Vendor", "Amount (Rs.)", "Tax (Rs.)", "Total (Rs.)", "Bills"],
                              [[v["vendor"], v["total_amount"], v["total_tax"], v["grand_total"], v["count"]]
                               for v in r["vendors"]],
                              money_cols={1, 2, 3}, total_cols={1, 2, 3, 4}, widths=[2.6, 1.2, 1.1, 1.2, 0.7])],
            summary=[("Bills", str(r["total_entries"])), ("Grand total (Rs.)", format_inr(r["grand_total"]))],
        )

    if report_type == "hostel":
        r = report_engine.hostel_report(conn, hostel_no, month, year)
        period = f"{MONTHS[month]} {year}"
        return ReportDoc(
            title=f"Hostel {hostel_no} — {period}", subtitle=sub("Vendor payment statement"),
            file_stem=f"Hostel_{hostel_no}_Report_{period}", signature=True,
            sections=[Section("Payments by vendor", ["Sr.", "Vendor", "Account No.", "IFSC", "Amount (Rs.)", "Remarks"],
                              [[x["sr"], x["vendor_name"], x["account_no"] or "", x["ifsc"] or "", x["amount"],
                                x["remarks"] or ""] for x in r["rows"]],
                              money_cols={4}, total_label_col=1, total_cols={4},
                              widths=[0.5, 2.2, 1.5, 1.2, 1.2, 1.8])],
            summary=[("Grand total (Rs.)", format_inr(r["grand_total"]))],
        )

    r = report_engine.yearly_report(conn, year)
    return ReportDoc(
        title=f"Yearly Summary — {year}", subtitle=sub(""), file_stem=f"Yearly_Report_{year}",
        sections=[
            Section("Month-wise trend", ["Month", "Amount (Rs.)", "Tax (Rs.)", "Total (Rs.)", "Bills"],
                    [[MONTHS[m["month"]], m["total_amount"], m["total_tax"], m["grand_total"], m["entries"]]
                     for m in r["monthly_trend"]],
                    money_cols={1, 2, 3}, total_cols={1, 2, 3, 4}),
            Section("Vendor-wise totals", ["Vendor", "Amount (Rs.)", "Tax (Rs.)", "Total (Rs.)", "Bills"],
                    [[v["vendor"], v["total_amount"], v["total_tax"], v["grand_total"], v["count"]]
                     for v in r["vendor_summary"]],
                    money_cols={1, 2, 3}, total_cols={1, 2, 3, 4}, widths=[2.6, 1.2, 1.1, 1.2, 0.7]),
            Section("Category-wise totals", ["Category", "Total (Rs.)", "Bills"],
                    [[c["category"], c["total"], c["count"]] for c in r["category_summary"]],
                    money_cols={1}, total_cols={1, 2}, widths=[3, 1.5, 1]),
        ],
        summary=[("Bills", str(r["total_entries"])), ("Grand total (Rs.)", format_inr(r["grand_total"]))],
    )


def _totals(sec: Section) -> list:
    row = [""] * len(sec.headers)
    row[sec.total_label_col] = "TOTAL"
    for c in sec.total_cols:
        total = round(sum(float(r[c] or 0) for r in sec.rows), 2)
        row[c] = int(total) if all(isinstance(r[c], int) for r in sec.rows) else total
    return row


# ── PDF ─────────────────────────────────────────────────────────────────────

def render_pdf(doc: ReportDoc) -> io.BytesIO:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    navy, zebra, line = colors.HexColor("#1F4E79"), colors.HexColor("#F2F7FB"), colors.HexColor("#B8C7D9")
    cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=8.5, leading=10.5)
    head = ParagraphStyle("head", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11, textColor=navy, spaceBefore=4, spaceAfter=4)
    title = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=15, textColor=navy, leading=18)
    subtitle = ParagraphStyle("sub", fontName="Helvetica", fontSize=8.5, textColor=colors.HexColor("#64748B"))
    width = A4[0] - 30 * mm
    mark, watermark = BRAND_DIR / "auditark_mark.png", BRAND_DIR / "auditark_watermark.png"

    def decorate(canvas, _doc):
        canvas.saveState()
        if watermark.is_file():
            canvas.setFillAlpha(0.06)
            size = 120 * mm
            canvas.drawImage(str(watermark), (A4[0] - size) / 2, (A4[1] - size) / 2, size, size,
                             mask="auto", preserveAspectRatio=True)
            canvas.setFillAlpha(1)
        canvas.setStrokeColor(line)
        canvas.line(15 * mm, 12 * mm, A4[0] - 15 * mm, 12 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(15 * mm, 8 * mm, "Prepared with AuditArk")
        canvas.drawRightString(A4[0] - 15 * mm, 8 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    def table(sec: Section) -> Table:
        def fmt(v, c):
            if c in sec.money_cols and isinstance(v, (int, float)):
                return format_inr(v)
            return "" if v is None else str(v)
        body = [[Paragraph(xml_escape(h), head) for h in sec.headers]]
        rows = sec.rows or [["No bills for this selection"] + [""] * (len(sec.headers) - 1)]
        body += [[Paragraph(xml_escape(fmt(v, c)), cell) for c, v in enumerate(r)] for r in rows]
        has_total = bool(sec.rows and sec.total_cols)
        if has_total:
            bold = ParagraphStyle("b", parent=cell, fontName="Helvetica-Bold")
            body.append([Paragraph(xml_escape(fmt(v, c)), bold) for c, v in enumerate(_totals(sec))])
        rel = sec.widths or [2.2] + [1] * (len(sec.headers) - 1)
        t = Table(body, colWidths=[width * w / sum(rel) for w in rel], repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), navy), ("GRID", (0, 0), (-1, -1), 0.4, line),
                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        for i in range(2, len(body), 2):
            style.append(("BACKGROUND", (0, i), (-1, i), zebra))
        if has_total:
            style += [("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#DCE6F1")),
                      ("LINEABOVE", (0, -1), (-1, -1), 1, navy)]
        t.setStyle(TableStyle(style))
        for c in sec.money_cols | (sec.total_cols - sec.money_cols):
            for row in body[1:]:
                row[c].style = ParagraphStyle("r", parent=row[c].style, alignment=2)
        if not sec.rows:
            t.setStyle(TableStyle([("SPAN", (0, 1), (-1, 1))]))
        return t

    buf = io.BytesIO()
    pdf = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm,
                            bottomMargin=18 * mm, title=doc.title, author="AuditArk")
    story = []
    heading = [Paragraph(xml_escape(doc.title), title), Spacer(1, 2), Paragraph(xml_escape(doc.subtitle), subtitle)]
    if mark.is_file():
        from reportlab.platypus import Image
        logo = Image(str(mark), width=13 * mm, height=13 * mm)
        top = Table([[logo, heading]], colWidths=[16 * mm, width - 16 * mm])
        top.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(top)
    else:
        story += heading
    story.append(Spacer(1, 4 * mm))

    if doc.summary:
        chip = ParagraphStyle("chip", parent=cell, fontSize=8, textColor=colors.HexColor("#475569"))
        val = ParagraphStyle("val", parent=cell, fontName="Helvetica-Bold", fontSize=12, textColor=navy, leading=15)
        cells = [[Paragraph(xml_escape(k), chip), Paragraph(xml_escape(v), val)] for k, v in doc.summary]
        s = Table([cells], colWidths=[width / len(cells)] * len(cells))
        s.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.4, line), ("INNERGRID", (0, 0), (-1, -1), 0.4, line),
                               ("BACKGROUND", (0, 0), (-1, -1), zebra), ("TOPPADDING", (0, 0), (-1, -1), 5),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        story += [s, Spacer(1, 5 * mm)]

    for sec in doc.sections:
        story += [KeepTogether([Paragraph(xml_escape(sec.heading), h2), table(sec)]), Spacer(1, 5 * mm)]

    if doc.signature:
        col = width * 0.36
        sig = Table([["", "", ""], ["Prepared by", "", "Approved by"]], colWidths=[col, width - 2 * col, col],
                    rowHeights=[16 * mm, None])
        sig.setStyle(TableStyle([("LINEABOVE", (0, 1), (0, 1), 0.6, colors.black),
                                 ("LINEABOVE", (2, 1), (2, 1), 0.6, colors.black),
                                 ("FONTSIZE", (0, 0), (-1, -1), 9), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(KeepTogether([Spacer(1, 6 * mm), sig]))

    pdf.build(story, onFirstPage=decorate, onLaterPages=decorate)
    buf.seek(0)
    return buf


# ── Excel ───────────────────────────────────────────────────────────────────

def render_excel(doc: ReportDoc) -> io.BytesIO:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    navy = "1F4E79"
    thin = Side(style="thin", color="B8C7D9")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    money = '[>=10000000]##\\,##\\,##\\,##0.00;[>=100000]##\\,##\\,##0.00;##,##0.00'
    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    ncols = max(len(s.headers) for s in doc.sections)

    ws.append([sanitize_spreadsheet_cell(doc.title)])
    ws["A1"].font = Font(bold=True, size=14, color=navy)
    ws.append([sanitize_spreadsheet_cell(doc.subtitle)])
    ws["A2"].font = Font(size=9, color="64748B")
    for r in (1, 2):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=ncols)
    ws.append([])
    if doc.summary:
        for k, v in doc.summary:
            ws.append([sanitize_spreadsheet_cell(k), sanitize_spreadsheet_cell(v)])
            ws.cell(ws.max_row, 1).font = Font(color="475569")
            ws.cell(ws.max_row, 2).font = Font(bold=True, color=navy)
        ws.append([])

    for sec in doc.sections:
        ws.append([sanitize_spreadsheet_cell(sec.heading)])
        ws.cell(ws.max_row, 1).font = Font(bold=True, size=11, color=navy)
        ws.append([sanitize_spreadsheet_cell(h) for h in sec.headers])
        head_row = ws.max_row
        for c in range(1, len(sec.headers) + 1):
            h = ws.cell(head_row, c)
            h.font, h.fill, h.border = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=navy), box
            h.alignment = Alignment(vertical="center", wrap_text=True)
        for i, row in enumerate(sec.rows):
            ws.append([sanitize_spreadsheet_cell(val) for val in row])
            for c in range(1, len(sec.headers) + 1):
                x = ws.cell(ws.max_row, c)
                x.border = box
                if c - 1 in sec.money_cols:
                    x.number_format = money
                if i % 2:
                    x.fill = PatternFill("solid", fgColor="F2F7FB")
        if sec.rows and sec.total_cols:
            first, last = head_row + 1, ws.max_row
            ws.append([])
            tr = ws.max_row
            ws.cell(tr, sec.total_label_col + 1, "TOTAL")
            for c in sec.total_cols:
                col = get_column_letter(c + 1)
                ws.cell(tr, c + 1, f"=SUM({col}{first}:{col}{last})")
            for c in range(1, len(sec.headers) + 1):
                x = ws.cell(tr, c)
                x.font, x.border = Font(bold=True), box
                x.fill = PatternFill("solid", fgColor="DCE6F1")
                if c - 1 in sec.money_cols:
                    x.number_format = money
        elif not sec.rows:
            ws.append(["No bills for this selection"])
        ws.append([])

    for c in range(1, ncols + 1):
        longest = max((len(str(ws.cell(r, c).value or "")) for r in range(3, ws.max_row + 1)), default=8)
        ws.column_dimensions[get_column_letter(c)].width = min(max(10, longest + 2), 45)
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
