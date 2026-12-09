"""Template-Driven Excel Workbook Generation using openpyxl."""

import io
import json
from datetime import datetime
from typing import List, Dict, Any, Optional

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

import services.template_service as service
from services.export_safety import sanitize_spreadsheet_cell

class TemplateExcelRenderer:
    def __init__(self, template: Dict[str, Any], receipts: List[Dict[str, Any]], context: Dict[str, Any]):
        """
        Initialize the Excel renderer.
        
        template: Parsed template record from DB
        receipts: List of receipt dictionaries to export
        context: Context variables dict for double-bracket interpolation
        """
        self.template = template
        self.receipts = receipts
        self.context = context
        
        # Theme styling
        self.primary_color = template.get("primary_color", "#1F4E79")
        self.font_family = template.get("font_family", "Helvetica")
        
    def interpolate(self, text: Optional[str]) -> str:
        """Run service variable interpolation engine."""
        return service.interpolate_variables(text, self.context)
        
    def _get_excel_font_name(self) -> str:
        """Translates ReportLab font family names to standard Excel fonts."""
        family = self.font_family.lower()
        if "courier" in family:
            return "Courier New"
        elif "times" in family or "roman" in family:
            return "Times New Roman"
        else:
            return "Arial"

    def render(self) -> io.BytesIO:
        """Generates a print-ready highly styled openpyxl Excel workbook."""
        wb = Workbook()
        ws = wb.active
        ws.title = "Report"
        
        # Ensure gridlines are visible
        ws.views.sheetView[0].showGridLines = True
        
        # 1. Parse columns list
        cols_json = self.template.get("table_columns_json")
        try:
            cols: List[Dict[str, Any]] = json.loads(cols_json) if cols_json else []
        except Exception:
            cols = []
            
        if not cols:
            # Safe default fallback
            cols = [
                {"field": "date", "label": "Date", "width_pct": 15, "align": "center", "format": "date"},
                {"field": "vendor", "label": "Supplier / Particulars", "width_pct": 25, "align": "left", "format": "text"},
                {"field": "invoice_no", "label": "Invoice No", "width_pct": 18, "align": "left", "format": "text"},
                {"field": "tax", "label": "Tax", "width_pct": 18, "align": "right", "format": "currency"},
                {"field": "total", "label": "Total Amount", "width_pct": 24, "align": "right", "format": "currency"}
            ]
            
        show_row_nums = int(self.template.get("show_row_numbers", 1))
        
        # Compute number of columns in the spreadsheet
        last_col_idx = len(cols) + (1 if show_row_nums == 1 else 0)
        last_col_letter = get_column_letter(last_col_idx)
        
        # Styling parameters
        excel_font = self._get_excel_font_name()
        primary_hex = self.primary_color.replace("#", "")
        
        # 2. Header text rendering
        current_row = 2
        header_text = self.interpolate(self.template.get("header_text"))
        header_align = self.template.get("header_alignment", "center")
        
        if header_text:
            for line in header_text.split("\n"):
                if line.strip():
                    ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row, end_column=last_col_idx)
                    cell = ws.cell(row=current_row, column=1, value=sanitize_spreadsheet_cell(line.strip()))
                    cell.font = Font(name=excel_font, size=13, bold=True, color=primary_hex)
                    cell.alignment = Alignment(horizontal=header_align, vertical="center")
                    ws.row_dimensions[current_row].height = 20
                    current_row += 1
                    
        # Sub Header
        sub_header = self.interpolate(self.template.get("sub_header"))
        if sub_header:
            for line in sub_header.split("\n"):
                if line.strip():
                    ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row, end_column=last_col_idx)
                    cell = ws.cell(row=current_row, column=1, value=sanitize_spreadsheet_cell(line.strip()))
                    cell.font = Font(name=excel_font, size=9.5, italic=True, color="555555")
                    cell.alignment = Alignment(horizontal=header_align, vertical="center")
                    ws.row_dimensions[current_row].height = 16
                    current_row += 1
                    
        # Header Accent Line
        if self.template.get("header_show_line", 1) == 1:
            border_side = Side(border_style="medium", color=primary_hex)
            for c_idx in range(1, last_col_idx + 1):
                ws.cell(row=current_row - 1, column=c_idx).border = Border(bottom=border_side)
                
        # 3. Certification block rendering (Before Table)
        cert_text = self.interpolate(self.template.get("certification_text"))
        cert_pos = self.template.get("certification_position", "before_table")
        
        box_border = Border(
            left=Side(style='thin', color='D8E5F0'),
            right=Side(style='thin', color='D8E5F0'),
            top=Side(style='thin', color='D8E5F0'),
            bottom=Side(style='thin', color='D8E5F0')
        )
        box_fill = PatternFill(start_color="F9FBFD", end_color="F9FBFD", fill_type="solid")
        
        if cert_text and cert_pos == "before_table":
            current_row += 1
            ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row + 1, end_column=last_col_idx)
            for r in range(current_row, current_row + 2):
                for c in range(1, last_col_idx + 1):
                    cell = ws.cell(row=r, column=c)
                    cell.fill = box_fill
                    cell.border = box_border
            
            top_left_cell = ws.cell(row=current_row, column=1, value=sanitize_spreadsheet_cell(cert_text))
            top_left_cell.font = Font(name=excel_font, size=9, italic=True, color="555555")
            top_left_cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            ws.row_dimensions[current_row].height = 20
            ws.row_dimensions[current_row + 1].height = 20
            current_row += 2
            
        # 4. Main Ledger Table headers
        current_row += 1
        table_start_row = current_row
        
        headers = []
        if show_row_nums == 1:
            headers.append("#")
        for col in cols:
            headers.append(col["label"])
            
        header_fill = PatternFill(start_color=primary_hex, end_color=primary_hex, fill_type="solid")
        header_font = Font(name=excel_font, size=10, bold=True, color="FFFFFF")
        
        for c_idx, h_text in enumerate(headers, 1):
            cell = ws.cell(row=current_row, column=c_idx, value=sanitize_spreadsheet_cell(h_text))
            cell.fill = header_fill
            cell.font = header_font
            
            col_align = "left"
            if show_row_nums == 1:
                if c_idx == 1:
                    col_align = "center"
                else:
                    col_align = cols[c_idx - 2].get("align", "left")
            else:
                col_align = cols[c_idx - 1].get("align", "left")
                
            cell.alignment = Alignment(horizontal=col_align, vertical="center")
            
        ws.row_dimensions[current_row].height = 24
        current_row += 1
        
        # 5. Table Data Rows
        zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
        thin_border = Border(
            left=Side(style='thin', color='E2E8F0'),
            right=Side(style='thin', color='E2E8F0'),
            top=Side(style='thin', color='E2E8F0'),
            bottom=Side(style='thin', color='E2E8F0')
        )
        
        def _get_field_val(rec: dict, field: str) -> Any:
            val = rec.get(field)
            if val is None:
                # Compatibility fallbacks
                if field == "grand_total":
                    val = rec.get("total")
                elif field == "total_tax":
                    val = rec.get("tax")
                elif field == "sub_total":
                    val = rec.get("amount")
                elif field == "vendor_name":
                    val = rec.get("vendor")
            return val
            
        data_start_row = current_row
        for idx, rec in enumerate(self.receipts):
            row_vals = []
            if show_row_nums == 1:
                row_vals.append(idx + 1)
            for col in cols:
                field = col["field"]
                row_vals.append(_get_field_val(rec, field))
                
            for c_idx, val in enumerate(row_vals, 1):
                cell = ws.cell(row=current_row, column=c_idx)
                cell.border = thin_border
                
                # Zebra striping on alternate rows
                if idx % 2 == 1:
                    cell.fill = zebra_fill
                    
                # Configure format alignment & types
                if show_row_nums == 1:
                    if c_idx == 1:
                        col_fmt = "number"
                        col_align = "center"
                    else:
                        col_fmt = cols[c_idx - 2].get("format", "text")
                        col_align = cols[c_idx - 2].get("align", "left")
                else:
                    col_fmt = cols[c_idx - 1].get("format", "text")
                    col_align = cols[c_idx - 1].get("align", "left")
                    
                # Format cell representation
                if col_fmt == "currency":
                    try:
                        cell.value = float(val) if val is not None else 0.0
                        cell.number_format = '₹#,##0.00'
                    except (ValueError, TypeError):
                        cell.value = sanitize_spreadsheet_cell(val)
                elif col_fmt == "number":
                    try:
                        num = float(val) if val is not None else 0.0
                        if num.is_integer():
                            cell.value = int(num)
                            cell.number_format = '#,##0'
                        else:
                            cell.value = num
                            cell.number_format = '#,##0.00'
                    except (ValueError, TypeError):
                        cell.value = sanitize_spreadsheet_cell(val)
                elif col_fmt == "date":
                    if val:
                        try:
                            dt = datetime.strptime(str(val), "%Y-%m-%d")
                            cell.value = dt.strftime("%d-%b-%Y")
                        except ValueError:
                            cell.value = sanitize_spreadsheet_cell(str(val))
                    else:
                        cell.value = ""
                else:
                    cell.value = sanitize_spreadsheet_cell(str(val)) if val is not None else ""
                    
                cell.alignment = Alignment(horizontal=col_align, vertical="center")
                cell.font = Font(name=excel_font, size=9.5)
                
            ws.row_dimensions[current_row].height = 20
            current_row += 1
            
        data_end_row = current_row - 1
        
        # 6. Totals summation formulas
        total_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        total_font = Font(name=excel_font, size=10, bold=True)
        double_bottom_border = Border(
            top=Side(style='thin', color=primary_hex),
            bottom=Side(style='double', color=primary_hex)
        )
        
        # Label the totals row
        cell = ws.cell(row=current_row, column=1, value="TOTAL")
        cell.font = total_font
        cell.fill = total_fill
        cell.alignment = Alignment(horizontal="left", vertical="center")
        cell.border = double_bottom_border
        
        for c_idx in range(2, last_col_idx + 1):
            cell = ws.cell(row=current_row, column=c_idx)
            cell.fill = total_fill
            cell.font = total_font
            cell.border = double_bottom_border
            
            if show_row_nums == 1:
                col_field = cols[c_idx - 2].get("field")
                col_align = cols[c_idx - 2].get("align", "left")
            else:
                col_field = cols[c_idx - 1].get("field")
                col_align = cols[c_idx - 1].get("align", "left")
                
            # If financial fields, sum it up via Excel SUM formula
            if col_field in ["grand_total", "total_tax", "amount", "tax", "sub_total", "total", "discount"]:
                col_letter = get_column_letter(c_idx)
                if data_end_row >= data_start_row:
                    cell.value = f"=SUM({col_letter}{data_start_row}:{col_letter}{data_end_row})"
                else:
                    cell.value = 0.0
                cell.number_format = '₹#,##0.00'
                
            cell.alignment = Alignment(horizontal=col_align, vertical="center")
            
        ws.row_dimensions[current_row].height = 22
        current_row += 1
        
        # 7. Certification block rendering (After Table)
        if cert_text and cert_pos == "after_table":
            current_row += 1
            ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row + 1, end_column=last_col_idx)
            for r in range(current_row, current_row + 2):
                for c in range(1, last_col_idx + 1):
                    cell = ws.cell(row=r, column=c)
                    cell.fill = box_fill
                    cell.border = box_border
            
            top_left_cell = ws.cell(row=current_row, column=1, value=sanitize_spreadsheet_cell(cert_text))
            top_left_cell.font = Font(name=excel_font, size=9, italic=True, color="555555")
            top_left_cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            ws.row_dimensions[current_row].height = 20
            ws.row_dimensions[current_row + 1].height = 20
            current_row += 2
            
        # 8. Signatures Block Layout
        signatures_json = self.template.get("signatures_json")
        try:
            signatures = json.loads(signatures_json) if signatures_json else []
        except Exception:
            signatures = []
            
        if signatures:
            current_row += 2
            col_slot_w = max(1, last_col_idx // 3)
            
            left_cols = (1, col_slot_w)
            center_cols = (col_slot_w + 1, 2 * col_slot_w)
            right_cols = (2 * col_slot_w + 1, last_col_idx)
            
            left_sigs = [s for s in signatures if s.get("position") == "left"]
            center_sigs = [s for s in signatures if s.get("position") == "center"]
            right_sigs = [s for s in signatures if s.get("position") == "right"]
            
            # Underline row
            sig_line_row = current_row
            if left_sigs:
                ws.merge_cells(start_row=sig_line_row, start_column=left_cols[0], end_row=sig_line_row, end_column=left_cols[1])
                cell = ws.cell(row=sig_line_row, column=left_cols[0], value="________________________")
                cell.font = Font(name=excel_font, size=9, color="A0AEC0")
                cell.alignment = Alignment(horizontal="left", vertical="center")
            if center_sigs:
                ws.merge_cells(start_row=sig_line_row, start_column=center_cols[0], end_row=sig_line_row, end_column=center_cols[1])
                cell = ws.cell(row=sig_line_row, column=center_cols[0], value="________________________")
                cell.font = Font(name=excel_font, size=9, color="A0AEC0")
                cell.alignment = Alignment(horizontal="center", vertical="center")
            if right_sigs:
                ws.merge_cells(start_row=sig_line_row, start_column=right_cols[0], end_row=sig_line_row, end_column=right_cols[1])
                cell = ws.cell(row=sig_line_row, column=right_cols[0], value="________________________")
                cell.font = Font(name=excel_font, size=9, color="A0AEC0")
                cell.alignment = Alignment(horizontal="right", vertical="center")
                
            ws.row_dimensions[sig_line_row].height = 18
            current_row += 1
            
            # Labels / Roles row
            max_sigs_len = max(len(left_sigs), len(center_sigs), len(right_sigs))
            for s_idx in range(max_sigs_len):
                if s_idx < len(left_sigs):
                    sig = left_sigs[s_idx]
                    ws.merge_cells(start_row=current_row, start_column=left_cols[0], end_row=current_row, end_column=left_cols[1])
                    cell = ws.cell(row=current_row, column=left_cols[0], value=sanitize_spreadsheet_cell(f"{sig.get('role')} ({sig.get('label')})"))
                    cell.font = Font(name=excel_font, size=9, bold=True, color="4A5568")
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                    
                if s_idx < len(center_sigs):
                    sig = center_sigs[s_idx]
                    ws.merge_cells(start_row=current_row, start_column=center_cols[0], end_row=current_row, end_column=center_cols[1])
                    cell = ws.cell(row=current_row, column=center_cols[0], value=sanitize_spreadsheet_cell(f"{sig.get('role')} ({sig.get('label')})"))
                    cell.font = Font(name=excel_font, size=9, bold=True, color="4A5568")
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                    
                if s_idx < len(right_sigs):
                    sig = right_sigs[s_idx]
                    ws.merge_cells(start_row=current_row, start_column=right_cols[0], end_row=current_row, end_column=right_cols[1])
                    cell = ws.cell(row=current_row, column=right_cols[0], value=sanitize_spreadsheet_cell(f"{sig.get('role')} ({sig.get('label')})"))
                    cell.font = Font(name=excel_font, size=9, bold=True, color="4A5568")
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                    
                ws.row_dimensions[current_row].height = 18
                current_row += 1
                
        # 9. Certification block rendering (Bottom)
        if cert_text and cert_pos == "bottom":
            current_row += 1
            ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row + 1, end_column=last_col_idx)
            for r in range(current_row, current_row + 2):
                for c in range(1, last_col_idx + 1):
                    cell = ws.cell(row=r, column=c)
                    cell.fill = box_fill
                    cell.border = box_border
            
            top_left_cell = ws.cell(row=current_row, column=1, value=sanitize_spreadsheet_cell(cert_text))
            top_left_cell.font = Font(name=excel_font, size=9, italic=True, color="555555")
            top_left_cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            ws.row_dimensions[current_row].height = 20
            ws.row_dimensions[current_row + 1].height = 20
            current_row += 2
            
        # 10. Footer text rendering
        footer_text = self.interpolate(self.template.get("footer_text"))
        if footer_text:
            current_row += 1
            ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row, end_column=last_col_idx)
            cell = ws.cell(row=current_row, column=1, value=sanitize_spreadsheet_cell(footer_text))
            cell.font = Font(name=excel_font, size=8.5, italic=True, color="777777")
            
            footer_align = self.template.get("footer_alignment", "center")
            cell.alignment = Alignment(horizontal=footer_align, vertical="center")
            ws.row_dimensions[current_row].height = 16
            
        # 11. Columns width autofitting (smart calculation)
        for col in ws.columns:
            max_len = 0
            col_letter = get_column_letter(col[0].column)
            for cell in col:
                # Skip merged sections that span all columns for column width measurements
                if cell.row < table_start_row or cell.row > data_end_row + 1:
                    continue
                val = str(cell.value) if cell.value is not None else ""
                max_len = max(max_len, len(val))
            ws.column_dimensions[col_letter].width = max(max_len + 4, 12)
            
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf
