"""Template-Driven PDF Generation Engine using ReportLab."""

import os
import io
import re
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

from config import BRAND_DIR, DATA_DIR
import services.template_service as service

def _inr(num: float) -> str:
    """Indian digit grouping with 2 decimals: 125430.5 -> '1,25,430.50'."""
    sign = "-" if num < 0 else ""
    whole, frac = f"{abs(num):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        whole = f"{head},{tail}"
    return f"{sign}{whole}.{frac}"


class TemplatePDFRenderer:
    def __init__(self, template: Dict[str, Any], receipts: List[Dict[str, Any]], context: Dict[str, Any]):
        """
        Initialize the PDF renderer.
        
        template: Parsed template record from DB
        receipts: List of receipt dictionaries to export
        context: Context variables dict for double-bracket interpolation
        """
        self.template = template
        self.receipts = receipts
        self.context = context
        
        # Resolve fonts and styles
        self.font_family = template.get("font_family", "Helvetica")
        if self.font_family not in ["Helvetica", "Times-Roman", "Courier"]:
            self.font_family = "Helvetica"
            
        self.font_size = int(template.get("font_size", 11))
        self.primary_color = colors.HexColor(template.get("primary_color", "#1F4E79"))
        
    def interpolate(self, text: Optional[str]) -> str:
        """Run service variable interpolation engine."""
        return service.interpolate_variables(text, self.context)
        
    def _resolve_static_path(self, path_str: Optional[str]) -> Optional[str]:
        """Resolves a static URL (e.g. /data/logos/abc.png) to a filesystem path."""
        if not path_str:
            return None
        if path_str.startswith("/data/"):
            rel_parts = path_str.replace("/data/", "", 1)
            abs_path = Path(DATA_DIR) / rel_parts
            return str(abs_path)
        if path_str.startswith("/brand/"):
            return str(BRAND_DIR / Path(path_str).name)
        return path_str

    def draw_background_watermark(self, canvas, doc):
        """Draw background watermarks (low opacity diagonal text or image) behind content."""
        watermark_type = self.template.get("watermark_type", "none")
        if watermark_type == "none":
            return
            
        canvas.saveState()
        
        opacity = float(self.template.get("watermark_opacity", 0.15))
        canvas.setFillAlpha(opacity)
        canvas.setStrokeAlpha(opacity)
        
        if watermark_type == "text":
            text = self.template.get("watermark_text", "CONFIDENTIAL")
            rotation = int(self.template.get("watermark_rotation", 45))
            
            # Use appropriate bold font family variant
            font_name = f"{self.font_family}-Bold"
            
            width, height = doc.pagesize
            canvas.translate(width / 2.0, height / 2.0)
            canvas.rotate(rotation)
            
            # Dynamic size reduction for long watermark texts
            font_size = int(60 * (10.0 / max(len(text), 1)))
            font_size = max(min(font_size, 60), 24)
            
            canvas.setFont(font_name, font_size)
            canvas.drawCentredString(0, 0, text)
            
        elif watermark_type == "image":
            image_path = self.template.get("watermark_image_path")
            if not image_path:
                # Fallback to header logo
                image_path = self.template.get("logo_path")
                
            if image_path:
                abs_path = self._resolve_static_path(image_path)
                if abs_path and os.path.exists(abs_path):
                    width, height = doc.pagesize
                    wm_width = width * 0.55
                    wm_height = wm_width
                    
                    canvas.drawImage(
                        abs_path,
                        (width - wm_width) / 2.0,
                        (height - wm_height) / 2.0,
                        width=wm_width,
                        height=wm_height,
                        mask='auto'
                    )
                    
        canvas.restoreState()

    def draw_header(self, canvas, doc):
        """Draw custom headers (logo, alignment, height padding, divider lines) inside top margin."""
        canvas.saveState()
        
        header_height = int(self.template.get("header_height", 60))
        header_align = self.template.get("header_alignment", "center")
        
        width, height = doc.pagesize
        top_y = height - 15 * mm
        
        # 1. Logo Drawing
        logo_path = self.template.get("logo_path")
        logo_pos = self.template.get("logo_position", "top-left")
        logo_layout = self.template.get("logo_layout", "stacked")
        logo_width = float(self.template.get("logo_width", 80))
        logo_drawn_y = top_y - 12
        
        is_parallel = False
        logo_w = 32 * mm
        
        if logo_path:
            abs_path = self._resolve_static_path(logo_path)
            if abs_path and os.path.exists(abs_path):
                if logo_layout == "parallel":
                    is_parallel = True
                    from reportlab.lib.utils import ImageReader
                    try:
                        img_reader = ImageReader(abs_path)
                        orig_w, orig_h = img_reader.getSize()
                        logo_w = logo_width
                        logo_h = logo_w * (orig_h / orig_w)
                    except Exception:
                        logo_w = logo_width
                        logo_h = logo_w * 0.28
                    
                    logo_x = 15 * mm
                    logo_y = top_y - logo_h - 2
                    canvas.drawImage(
                        abs_path,
                        logo_x,
                        logo_y,
                        width=logo_w,
                        height=logo_h,
                        mask='auto'
                    )
                else:
                    logo_h = 9 * mm
                    if logo_pos == "top-center":
                        logo_x = (width - logo_w) / 2.0
                    elif logo_pos == "top-right":
                        logo_x = width - 15 * mm - logo_w
                    else:
                        logo_x = 15 * mm
                        
                    canvas.drawImage(
                        abs_path,
                        logo_x,
                        logo_drawn_y - logo_h,
                        width=logo_w,
                        height=logo_h,
                        mask='auto'
                    )
                    
                    if logo_pos == "top-center":
                        top_y -= (logo_h + 4) # Shift text cursor down past logo
                        
        # 2. Text Content drawing
        header_text = self.interpolate(self.template.get("header_text"))
        sub_header = self.interpolate(self.template.get("sub_header"))
        
        title_font = f"{self.font_family}-Bold"
        sub_font = f"{self.font_family}"
        
        canvas.setFont(title_font, 12)
        canvas.setFillColor(colors.HexColor("#1A1A1A"))
        
        lines = header_text.split("\n")
        y_cursor = top_y - 12
        
        for line in lines:
            if not line.strip():
                continue
            if is_parallel:
                text_x = 15 * mm + logo_w + 5 * mm
                canvas.drawString(text_x, y_cursor, line)
            elif header_align == "left":
                text_x = 15 * mm
                if logo_path and logo_pos == "top-left":
                    text_x += 35 * mm
                canvas.drawString(text_x, y_cursor, line)
            elif header_align == "right":
                text_x = width - 15 * mm
                if logo_path and logo_pos == "top-right":
                    text_x -= 35 * mm
                canvas.drawRightString(text_x, y_cursor, line)
            else:
                canvas.drawCentredString(width / 2.0, y_cursor, line)
            y_cursor -= 14
            
        if sub_header:
            canvas.setFont(sub_font, 8.5)
            canvas.setFillColor(colors.HexColor("#555555"))
            if is_parallel:
                text_x = 15 * mm + logo_w + 5 * mm
                canvas.drawString(text_x, y_cursor, sub_header)
            elif header_align == "left":
                text_x = 15 * mm
                if logo_path and logo_pos == "top-left":
                    text_x += 35 * mm
                canvas.drawString(text_x, y_cursor, sub_header)
            elif header_align == "right":
                text_x = width - 15 * mm
                if logo_path and logo_pos == "top-right":
                    text_x -= 35 * mm
                canvas.drawRightString(text_x, y_cursor, sub_header)
            else:
                canvas.drawCentredString(width / 2.0, y_cursor, sub_header)
                
        # 3. Divider Accent Line
        if self.template.get("header_show_line", 1) == 1:
            line_y = height - header_height - 5
            canvas.setStrokeColor(self.primary_color)
            canvas.setLineWidth(1.5)
            canvas.line(15 * mm, line_y, width - 15 * mm, line_y)
            
        canvas.restoreState()

    def draw_footer(self, canvas, doc):
        """Draw custom footer text and page numbers inside bottom margin."""
        canvas.saveState()
        
        footer_align = self.template.get("footer_alignment", "center")
        footer_text = self.interpolate(self.template.get("footer_text"))
        show_page_nums = self.template.get("footer_page_numbers", 1)
        
        width, height = doc.pagesize
        footer_y = 10 * mm
        
        # 1. Page Number in Helvetica-Bold or regular font
        if show_page_nums == 1:
            canvas.setFont(f"{self.font_family}-Bold", 7.5)
            canvas.setFillColor(colors.HexColor("#777777"))
            canvas.drawRightString(width - 15 * mm, footer_y, f"Page {doc.page}")
            
        # 2. Custom text
        canvas.setFont(self.font_family, 7.5)
        canvas.setFillColor(colors.HexColor("#777777"))
        
        if footer_align == "left":
            canvas.drawString(15 * mm, footer_y, footer_text)
        elif footer_align == "right":
            target_x = width - 15 * mm - (20 * mm if show_page_nums == 1 else 0)
            canvas.drawRightString(target_x, footer_y, footer_text)
        else:
            canvas.drawCentredString(width / 2.0, footer_y, footer_text)
            
        canvas.restoreState()

    def make_page_callback(self):
        """Returns the page callback wrapper for ReportLab build runner."""
        def callback(canvas, doc):
            self.draw_background_watermark(canvas, doc)
            self.draw_header(canvas, doc)
            self.draw_footer(canvas, doc)
        return callback

    def _make_cell(self, text: Any, align: str, is_header: bool = False, is_total: bool = False) -> Paragraph:
        """Helper to construct cell paragraphs with correct alignment and font sizing.

        Header cells are white on the theme colour; total cells are bold dark text
        on the light totals row.
        """
        alignment_map = {"left": 0, "center": 1, "right": 2}
        cell_align = alignment_map.get(align, 0)
        bold = is_header or is_total
        
        p_style = ParagraphStyle(
            name=f"Cell_{align}_{is_header}_{is_total}",
            fontName=f"{self.font_family}-Bold" if bold else self.font_family,
            fontSize=self.font_size - (1 if bold else 2),
            textColor=colors.white if is_header else colors.HexColor("#1A1A1A" if is_total else "#333333"),
            alignment=cell_align,
            leading=self.font_size + (1 if bold else -1)
        )
        return Paragraph(str(text), p_style)

    def _format_cell_value(self, val: Any, format_mask: str) -> str:
        """Formats raw database cell values based on format configuration."""
        if val is None or val == "":
            return ""
            
        if format_mask == "currency":
            try:
                num = float(val)
                return _inr(num)  # currency goes in the column label, e.g. "Amount (Rs.)"
            except ValueError:
                return str(val)
                
        if format_mask == "date":
            # standard ISO conversion if possible
            try:
                dt = datetime.strptime(str(val), "%Y-%m-%d")
                return dt.strftime("%d-%b-%Y")
            except ValueError:
                return str(val)
                
        if format_mask == "number":
            try:
                num = float(val)
                if num.is_integer():
                    return str(int(num))
                return f"{num:,.2f}"
            except ValueError:
                return str(val)
                
        return str(val)

    def render(self) -> io.BytesIO:
        """Generates the print-ready customizable ReportLab PDF document."""
        # Detect if this is the dual-page institutional ledger/voucher format
        tpl_name = self.template.get("template_name", "")
        is_double_page_ledger = (
            self.template.get("is_double_page", 0) == 1 or
            "ledger" in tpl_name.lower() or
            "double-page" in tpl_name.lower() or
            "voucher" in tpl_name.lower()
        )
        
        if is_double_page_ledger:
            return self._render_double_page_ledger()
            
        buf = io.BytesIO()
        
        # Compute dynamic margins based on template configuration
        header_height = int(self.template.get("header_height", 60))
        footer_height = int(self.template.get("footer_height", 40))
        
        top_margin = max(header_height + 10, 20)
        bottom_margin = max(footer_height + 10, 20)
        
        doc = SimpleDocTemplate(
            buf, 
            pagesize=A4, 
            leftMargin=15 * mm, 
            rightMargin=15 * mm,
            topMargin=top_margin, 
            bottomMargin=bottom_margin
        )
        
        styles = getSampleStyleSheet()
        elements = []
        
        # 1. Certification Placement (Before Table)
        cert_text = self.interpolate(self.template.get("certification_text"))
        cert_pos = self.template.get("certification_position", "before_table")
        
        if cert_pos == "before_table" and cert_text:
            cert_style = ParagraphStyle(
                name="CertBefore",
                fontName=self.font_family,
                fontSize=self.font_size - 2,
                textColor=colors.HexColor("#555555"),
                leading=self.font_size,
                backColor=colors.HexColor("#F9FBFD"),
                borderColor=colors.HexColor("#D8E5F0"),
                borderWidth=0.5,
                borderPadding=8,
                spaceAfter=15
            )
            elements.append(Paragraph(cert_text, cert_style))
            
        # 2. Main Ledger Table construction
        # Columns definition
        cols_json = self.template.get("table_columns_json")
        try:
            cols: List[Dict[str, Any]] = json.parse(cols_json) if cols_json else []
        except Exception:
            cols = []
            
        if not cols:
            # Standard safe fallback columns
            cols = [
                {"field": "date", "label": "Date", "width_pct": 15, "align": "center", "format": "date"},
                {"field": "vendor_name", "label": "Vendor", "width_pct": 25, "align": "left", "format": "text"},
                {"field": "invoice_number", "label": "Invoice No", "width_pct": 18, "align": "left", "format": "text"},
                {"field": "total_tax", "label": "Tax", "width_pct": 18, "align": "right", "format": "currency"},
                {"field": "grand_total", "label": "Total Amount", "width_pct": 24, "align": "right", "format": "currency"}
            ]
            
        show_row_nums = int(self.template.get("show_row_numbers", 1))
        
        # Table Headers row
        headers_row = []
        if show_row_nums == 1:
            headers_row.append(self._make_cell("#", "left", is_header=True))
        for col in cols:
            headers_row.append(self._make_cell(col["label"], col["align"], is_header=True))
            
        # Data rows
        table_rows = []
        for idx, rec in enumerate(self.receipts):
            row_cells = []
            if show_row_nums == 1:
                row_cells.append(self._make_cell(str(idx + 1), "left"))
                
            for col in cols:
                field = col["field"]
                fmt = col["format"]
                align = col["align"]
                
                # Fetch raw database key value
                raw_val = rec.get(field)
                formatted_val = self._format_cell_value(raw_val, fmt)
                row_cells.append(self._make_cell(formatted_val, align))
                
            table_rows.append(row_cells)
            
        # Total Sum Row
        total_row_cells = []
        if show_row_nums == 1:
            total_row_cells.append(self._make_cell("TOTAL", "left", is_total=True))
        else:
            total_row_cells.append(self._make_cell("TOTAL", "left", is_total=True))
            
        start_cell_idx = 1 if show_row_nums == 1 else 1
        
        for c_idx, col in enumerate(cols):
            # If the first column (without row nums), we already wrote 'TOTAL' at index 0, so skip
            if c_idx == 0 and show_row_nums == 0:
                continue
                
            field = col["field"]
            align = col["align"]
            
            total_val = ""
            # If financial fields, sum it up
            if field in ["grand_total", "total", "total_tax", "amount", "tax", "sub_total"]:
                sum_val = sum(float(r.get(field) or 0.0) for r in self.receipts)
                total_val = self._format_cell_value(sum_val, "currency")
                
            total_row_cells.append(self._make_cell(total_val, align, is_total=True))
            
        table_rows.append(total_row_cells)
        
        # Complete table dataset
        full_table_data = [headers_row] + table_rows
        
        # Column absolute widths calculation
        printable_width = doc.width
        col_widths = []
        
        if show_row_nums == 1:
            # Reserve 6% for S.No and distribute remaining proportionally
            col_widths.append(printable_width * 0.06)
            rem_pct = 94.0
            total_cols_pct = sum(float(c.get("width_pct", 15)) for c in cols)
            for col in cols:
                w_pct = float(col.get("width_pct", 15))
                # Normalize pct
                norm_w = (w_pct / total_cols_pct) * rem_pct if total_cols_pct > 0 else 15
                col_widths.append(printable_width * (norm_w / 100.0))
        else:
            total_cols_pct = sum(float(c.get("width_pct", 15)) for c in cols)
            for col in cols:
                w_pct = float(col.get("width_pct", 15))
                norm_w = (w_pct / total_cols_pct) * 100.0 if total_cols_pct > 0 else 15
                col_widths.append(printable_width * (norm_w / 100.0))
                
        # Define Table styles
        table_style_cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), self.primary_color),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            
            # Format total row
            ("LINEABOVE", (0, -1), (-1, -1), 1.5, self.primary_color),
            # "Total" label spans the first two cells (the Sr. column alone is too narrow)
            ("SPAN", (0, -1), (1, -1)),
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F8FAFC")),
        ]
        
        # Alternating row colors
        for r_idx in range(1, len(table_rows)): # skip header and total row
            if r_idx % 2 == 0:
                table_style_cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), colors.HexColor("#F8FAFC")))
                
        pdf_table = Table(full_table_data, colWidths=col_widths, repeatRows=1)
        pdf_table.setStyle(TableStyle(table_style_cmds))
        elements.append(pdf_table)
        
        # 3. Certification Placement (After Table)
        if cert_pos == "after_table" and cert_text:
            elements.append(Spacer(1, 6 * mm))
            cert_style = ParagraphStyle(
                name="CertAfter",
                fontName=self.font_family,
                fontSize=self.font_size - 2,
                textColor=colors.HexColor("#555555"),
                leading=self.font_size,
                backColor=colors.HexColor("#F9FBFD"),
                borderColor=colors.HexColor("#D8E5F0"),
                borderWidth=0.5,
                borderPadding=8
            )
            elements.append(Paragraph(cert_text, cert_style))
            
        # 4. Signatures Section rendering
        sigs_json = self.template.get("signatures_json")
        try:
            signatures: List[Dict[str, Any]] = json.loads(sigs_json) if sigs_json else []
        except Exception:
            signatures = []
            
        if signatures:
            # Group by alignment slots
            left_sigs = [s for s in signatures if s.get("position") == "left"]
            center_sigs = [s for s in signatures if s.get("position") == "center"]
            right_sigs = [s for s in signatures if s.get("position") == "right"]
            
            col_w = doc.width / 3.0
            
            # Prepare paragraph content for cells
            def make_sig_flowables(sigs_list):
                flowables = []
                for s in sigs_list:
                    role = s.get("role", "Officer")
                    label = s.get("label", "Signature")
                    align_str = s.get("position", "left")
                    
                    sig_text = f"<b>{role}</b><br/><font color='#777777' size='7.5'>{label}</font>"
                    p_align = 0 if align_str == "left" else 2 if align_str == "right" else 1
                    
                    sig_style = ParagraphStyle(
                        name=f"SigFlow_{role}_{align_str}",
                        fontName=self.font_family,
                        fontSize=self.font_size - 2,
                        alignment=p_align,
                        leading=self.font_size
                    )
                    flowables.append(Paragraph(sig_text, sig_style))
                return flowables
                
            left_cell = make_sig_flowables(left_sigs)
            center_cell = make_sig_flowables(center_sigs)
            right_cell = make_sig_flowables(right_sigs)
            
            sig_table_data = [
                [
                    "_________________________" if left_sigs else "",
                    "_________________________" if center_sigs else "",
                    "_________________________" if right_sigs else ""
                ],
                [
                    left_cell if left_cell else "",
                    center_cell if center_cell else "",
                    right_cell if right_cell else ""
                ]
            ]
            
            sig_table = Table(sig_table_data, colWidths=[col_w, col_w, col_w])
            sig_table.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("ALIGN", (1, 0), (1, -1), "CENTER"),
                ("ALIGN", (2, 0), (2, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                # Ensure no overlapping
                ("FONTNAME", (0, 0), (-1, 0), f"{self.font_family}-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#A0AEC0")),
            ]))
            
            elements.append(Spacer(1, 12 * mm))
            elements.append(sig_table)
            
        # 5. Certification Placement (Bottom Placement)
        if cert_pos == "bottom" and cert_text:
            elements.append(Spacer(1, 6 * mm))
            cert_style = ParagraphStyle(
                name="CertBottom",
                fontName=self.font_family,
                fontSize=self.font_size - 2,
                textColor=colors.HexColor("#555555"),
                leading=self.font_size,
                backColor=colors.HexColor("#F9FBFD"),
                borderColor=colors.HexColor("#D8E5F0"),
                borderWidth=0.5,
                borderPadding=8
            )
            elements.append(Paragraph(cert_text, cert_style))
            
        # Build PDF and mount page callbacks
        doc.build(
            elements, 
            onFirstPage=self.make_page_callback(), 
            onLaterPages=self.make_page_callback()
        )
        
        buf.seek(0)
        return buf

    def _render_double_page_ledger(self) -> io.BytesIO:
        """Generates a perfect dual-page institutional ledger + certificate voucher."""
        import json
        from reportlab.platypus import PageBreak
        buf = io.BytesIO()
        
        header_height = int(self.template.get("header_height", 65))
        footer_height = int(self.template.get("footer_height", 40))
        
        top_margin = max(header_height + 10, 20)
        bottom_margin = max(footer_height + 10, 20)
        
        # Standard A4 doc template
        doc = SimpleDocTemplate(
            buf, 
            pagesize=A4, 
            leftMargin=15 * mm, 
            rightMargin=15 * mm,
            topMargin=top_margin, 
            bottomMargin=bottom_margin
        )
        
        elements = []
        
        # ─────────────────────────────────────────────────────────
        # PAGE 1: LEDGER TABLE
        # ─────────────────────────────────────────────────────────
        
        # Columns definition
        cols_json = self.template.get("table_columns_json")
        try:
            cols = json.loads(cols_json) if cols_json else []
        except Exception:
            cols = []
            
        if not cols:
            cols = [
                {"field": "date", "label": "Date", "width_pct": 14, "align": "center", "format": "date"},
                {"field": "vendor", "label": "Particulars / Supplier", "width_pct": 32, "align": "left", "format": "text"},
                {"field": "invoice_no", "label": "Vr. No.", "width_pct": 12, "align": "center", "format": "text"},
                {"field": "amount", "label": "Rate", "width_pct": 11, "align": "right", "format": "currency"},
                {"field": "tax", "label": "Tax", "width_pct": 11, "align": "right", "format": "currency"},
                {"field": "total", "label": "Rs. (Total)", "width_pct": 14, "align": "right", "format": "currency"}
            ]
            
        show_row_nums = int(self.template.get("show_row_numbers", 1))
        
        # Headers row
        headers_row = []
        if show_row_nums == 1:
            headers_row.append(self._make_cell("Sr.", "center", is_header=True))
        for col in cols:
            if col["field"] == "row_num":
                continue
            headers_row.append(self._make_cell(col["label"], col["align"], is_header=True))
            
        # Data rows
        table_rows = []
        for idx, rec in enumerate(self.receipts):
            row_cells = []
            if show_row_nums == 1:
                row_cells.append(self._make_cell(str(idx + 1), "center"))
                
            for col in cols:
                if col["field"] == "row_num":
                    continue
                field = col["field"]
                fmt = col["format"]
                align = col["align"]
                
                # Try multiple naming variations for robust database key mapping
                raw_val = rec.get(field)
                if raw_val is None:
                    alt_field = field.replace("vendor", "vendor_name").replace("invoice_no", "invoice_number").replace("total", "grand_total").replace("amount", "sub_total").replace("tax", "total_tax")
                    raw_val = rec.get(alt_field)
                
                formatted_val = self._format_cell_value(raw_val, fmt)
                row_cells.append(self._make_cell(formatted_val, align))
                
            table_rows.append(row_cells)
            
        # PADDING EMPTY ROWS (just like Kurukshetra grid)
        # Pad up to 10 rows minimum to fill the page beautifully
        min_rows = 10
        current_rows_count = len(table_rows)
        if current_rows_count < min_rows:
            for pad_idx in range(current_rows_count + 1, min_rows + 1):
                pad_cells = []
                if show_row_nums == 1:
                    pad_cells.append(self._make_cell(str(pad_idx), "center"))
                for col in cols:
                    if col["field"] == "row_num":
                        continue
                    pad_cells.append(self._make_cell("", "left"))
                table_rows.append(pad_cells)
                
        # Total Sum Row
        total_row_cells = []
        if show_row_nums == 1:
            total_row_cells.append(self._make_cell("Total", "center", is_total=True))
        else:
            total_row_cells.append(self._make_cell("Total Sum", "left", is_total=True))
            
        for c_idx, col in enumerate(cols):
            if col["field"] == "row_num":
                continue
            if c_idx == 0 and show_row_nums == 0:
                continue
                
            field = col["field"]
            align = col["align"]
            
            total_val = ""
            mapped_field = field.replace("total", "grand_total").replace("amount", "sub_total").replace("tax", "total_tax")
            if mapped_field in ["grand_total", "total_tax", "sub_total"] or field in ["grand_total", "total_tax", "sub_total"]:
                sum_val = sum(float(r.get(mapped_field) or r.get(field) or 0.0) for r in self.receipts)
                total_val = self._format_cell_value(sum_val, "currency")
                
            total_row_cells.append(self._make_cell(total_val, align, is_total=True))
            
        table_rows.append(total_row_cells)
        
        # Complete table dataset
        full_table_data = [headers_row] + table_rows
        
        # Column absolute widths calculation
        printable_width = doc.width
        col_widths = []
        active_cols = [c for c in cols if c["field"] != "row_num"]
        
        if show_row_nums == 1:
            col_widths.append(printable_width * 0.06)  # 6% for Sr.
            rem_pct = 94.0
            total_cols_pct = sum(float(c.get("width_pct", 15)) for c in active_cols)
            for col in active_cols:
                w_pct = float(col.get("width_pct", 15))
                norm_w = (w_pct / total_cols_pct) * rem_pct if total_cols_pct > 0 else 15
                col_widths.append(printable_width * (norm_w / 100.0))
        else:
            total_cols_pct = sum(float(c.get("width_pct", 15)) for c in active_cols)
            for col in active_cols:
                w_pct = float(col.get("width_pct", 15))
                norm_w = (w_pct / total_cols_pct) * 100.0 if total_cols_pct > 0 else 15
                col_widths.append(printable_width * (norm_w / 100.0))
                
        table_style_cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), self.primary_color),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#A0AEC0")),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("LINEABOVE", (0, -1), (-1, -1), 1.5, self.primary_color),
            # "Total" label spans the first two cells (the Sr. column alone is too narrow)
            ("SPAN", (0, -1), (1, -1)),
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F8FAFC")),
        ]
        
        # Alternating row colors
        for r_idx in range(1, len(table_rows)):
            if r_idx % 2 == 0:
                table_style_cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), colors.HexColor("#F8FAFC")))
                
        pdf_table = Table(full_table_data, colWidths=col_widths)
        pdf_table.setStyle(TableStyle(table_style_cmds))
        elements.append(pdf_table)
        
        # Page break to start Certificate on Page 2
        elements.append(PageBreak())
        
        # ─────────────────────────────────────────────────────────
        # PAGE 2: CERTIFICATE VOUCHER
        # ─────────────────────────────────────────────────────────
        title_style = ParagraphStyle(
            name="CertTitle",
            fontName=f"{self.font_family}-Bold",
            fontSize=14,
            alignment=1, # Center
            spaceAfter=12,
            underline=True
        )
        
        cert_body_style = ParagraphStyle(
            name="CertBody",
            fontName=self.font_family,
            fontSize=9.5,
            leading=13.5,
            textColor=colors.HexColor("#2D3748"),
            spaceAfter=10
        )
        
        bold_text_style = ParagraphStyle(
            name="CertBold",
            fontName=f"{self.font_family}-Bold",
            fontSize=10,
            leading=14,
            textColor=colors.HexColor("#1A202C")
        )
        
        center_bold_style = ParagraphStyle(
            name="CertCenterBold",
            fontName=f"{self.font_family}-Bold",
            fontSize=10.5,
            alignment=1,
            spaceBefore=8,
            spaceAfter=6
        )
        
        # 1. Certificate Title
        elements.append(Spacer(1, 6 * mm))
        elements.append(Paragraph("Certificate", title_style))
        
        # 2. Certification Clauses
        cert_text = self.interpolate(self.template.get("certification_text"))
        if not cert_text:
            cert_text = ("1. Certified that purchase has been made on the lowest rate keeping in view the quality of the item.\n"
                         "2. Certified that the item has been Purchased by the Purchase Committee and the purchase has been attached at the lowest rates on the basis of personal enquiry.")
                         
        for clause in cert_text.split("\n"):
            if clause.strip():
                elements.append(Paragraph(clause.strip(), cert_body_style))
                
        # 3. Purchase Committee Signatures slot
        sig_box_style = ParagraphStyle(
            name="SigBox",
            fontName=self.font_family,
            fontSize=9,
            leading=14,
            alignment=2 # Right
        )
        
        sig_box_content = Paragraph("<b>Purchase Committee</b><br/>1. ________________________<br/>2. ________________________", sig_box_style)
        sig_box_table = Table([[ "", sig_box_content ]], colWidths=[doc.width - 65 * mm, 65 * mm])
        sig_box_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ALIGN", (1, 0), (1, -1), "RIGHT")
        ]))
        elements.append(sig_box_table)
        elements.append(Spacer(1, 3 * mm))
        
        # 4. Store-Keeper Statement Block
        sk_text = "Received according to the Weight as entered in the bill and entered on page __________ of Stock Register."
        sk_para = Paragraph(sk_text, cert_body_style)
        sk_sig_para = Paragraph("<b>STORE-KEEPER</b>", ParagraphStyle(name="sk_sig", fontName=f"{self.font_family}-Bold", fontSize=9.5, alignment=1, spaceBefore=6))
        
        sk_table_data = [[sk_para], [sk_sig_para]]
        sk_table = Table(sk_table_data, colWidths=[doc.width])
        sk_table.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F7FAFC")),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ]))
        elements.append(sk_table)
        elements.append(Spacer(1, 3 * mm))
        
        # 5. Pay/Adjustment passed section
        elements.append(Paragraph("PAY / ADJUSTMENT", center_bold_style))
        
        total_amt = sum(float(r.get("grand_total") or r.get("total") or 0.0) for r in self.receipts)
        total_amt_words = self.context.get("total_amount_words") or num_to_words_indian(total_amt)
        
        passed_text = f"Checked and Passed for Payment/Adjustment for ( Rs. {total_amt:,.2f}/- ..............................................................<br/>Rs. {total_amt_words} )."
        elements.append(Paragraph(passed_text, cert_body_style))
        elements.append(Spacer(1, 3 * mm))
        
        # 6. MHMC & Hostel Supervisor Signatures Row
        mhmc_para = Paragraph("<b>MHMC</b>", ParagraphStyle(name="mhmc", fontName=self.font_family, fontSize=9, alignment=0))
        supervisor_para = Paragraph("<b>Hostel Supervisor</b>", ParagraphStyle(name="supervisor", fontName=self.font_family, fontSize=9, alignment=2))
        
        roles_table = Table([[mhmc_para, supervisor_para]], colWidths=[doc.width/2.0, doc.width/2.0])
        roles_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        elements.append(roles_table)
        elements.append(Spacer(1, 6 * mm))
        
        # 7. Cheque Paid Vide details
        cheque_text = f"Paid Vide Cheque No. ____________________ Dated ____________________ For Rs. {total_amt:,.2f}/-"
        elements.append(Paragraph(cheque_text, bold_text_style))
        elements.append(Spacer(1, 3 * mm))
        
        # 8. Warden Warden Signatures Row
        warden_l = Paragraph("<b>Warden</b>", ParagraphStyle(name="warden_l", fontName=self.font_family, fontSize=9, alignment=0))
        warden_r = Paragraph("<b>Warden</b>", ParagraphStyle(name="warden_r", fontName=self.font_family, fontSize=9, alignment=2))
        wardens_table = Table([[warden_l, warden_r]], colWidths=[doc.width/2.0, doc.width/2.0])
        wardens_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        elements.append(wardens_table)
        elements.append(Spacer(1, 4 * mm))
        
        # 9. Signature of Supplier
        elements.append(Paragraph("<b>Signature Of Supplier</b>", ParagraphStyle(name="supplier", fontName=self.font_family, fontSize=9, alignment=1, spaceBefore=4)))
        
        # Build doc with modified page callback that suppresses headers on page 2
        def custom_page_callback(canvas, doc):
            self.draw_background_watermark(canvas, doc)
            if doc.page == 1:
                self.draw_header(canvas, doc)
            self.draw_footer(canvas, doc)
            
        doc.build(elements, onFirstPage=custom_page_callback, onLaterPages=custom_page_callback)
        
        buf.seek(0)
        return buf

