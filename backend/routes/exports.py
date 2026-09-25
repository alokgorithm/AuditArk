"""Excel and PDF export endpoints."""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from database.connection import get_db
from services.excel_export import generate_excel
from services.pdf_file_export import generate_pdf
from services.pdf_export import generate_vendor_pdf, generate_monthly_pdf, generate_hostel_pdf

router = APIRouter(prefix="/api/export", tags=["exports"])


class Receipt(BaseModel):
    vendor: str
    date: str
    invoice_no: str
    amount: float
    tax: float
    total: float
    hostel_no: str
    remarks: str


class PDFExportRequest(BaseModel):
    path: str
    data: List[Receipt]


@router.get("/excel")
def download_excel(
    vendor: Optional[str] = Query(None),
    month: Optional[int] = Query(None),
    year: Optional[int] = Query(None),
    hostel_no: Optional[int] = Query(None),
    batch_id: Optional[int] = Query(None),
    category: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
):
    filters = {k: v for k, v in dict(
        vendor=vendor, month=month, year=year, hostel_no=hostel_no,
        batch_id=batch_id, category=category, date_from=date_from, date_to=date_to,
    ).items() if v is not None}

    with get_db() as conn:
        buf = generate_excel(conn, **filters)

    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=receipts_export.xlsx"},
    )


@router.get("/pdf")
def download_pdf(
    report_type: str = Query(..., description="vendor, monthly, or hostel"),
    vendor: Optional[str] = Query(None),
    month: Optional[int] = Query(None),
    year: Optional[int] = Query(None),
    hostel_no: Optional[int] = Query(None),
):
    with get_db() as conn:
        if report_type == "vendor":
            if not vendor:
                return {"error": "vendor parameter required for vendor report"}
            buf = generate_vendor_pdf(conn, vendor, month, year)
            filename = f"vendor_report_{vendor}.pdf"
        elif report_type == "monthly":
            if not month or not year:
                return {"error": "month and year required for monthly report"}
            buf = generate_monthly_pdf(conn, month, year)
            filename = f"monthly_report_{year}_{month:02d}.pdf"
        elif report_type == "hostel":
            if not hostel_no or not month or not year:
                return {"error": "hostel_no, month, and year required for hostel report"}
            buf = generate_hostel_pdf(conn, hostel_no, month, year)
            filename = f"hostel_{hostel_no}_report_{year}_{month:02d}.pdf"
        else:
            return {"error": f"Unknown report_type: {report_type}"}

    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.post("/pdf")
def export_pdf(req: PDFExportRequest):
    try:
        if not req.data:
            return {"status": "error", "message": "No data to export"}
        generate_pdf(req.path, req.data)
        return {"status": "success"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@router.get("/excel/v2")
def download_excel_v2(
    template_id: Optional[int] = Query(None),
    columns: Optional[str] = Query(None, description="JSON array of column overrides"),
    vendor: Optional[str] = Query(None),
    month: Optional[int] = Query(None),
    year: Optional[int] = Query(None),
    hostel_no: Optional[int] = Query(None),
    batch_id: Optional[int] = Query(None),
    category: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
):
    from fastapi import HTTPException
    import json
    
    filters = {k: v for k, v in dict(
        vendor=vendor, month=month, year=year, hostel_no=hostel_no,
        batch_id=batch_id, category=category, date_from=date_from, date_to=date_to,
    ).items() if v is not None}
    
    with get_db() as conn:
        from services.query_engine import query_receipts
        count, receipts = query_receipts(conn, **filters)
        
        # Resolve Template
        from services.template_service import get_template, get_default_template
        template = None
        if template_id is not None:
            template = get_template(conn, template_id)
        if not template:
            template = get_default_template(conn)
            
        if not template:
            raise HTTPException(status_code=404, detail="No export templates found.")
            
        # Support export-time dynamic column overrides
        if columns:
            try:
                parsed_cols = json.loads(columns)
                if isinstance(parsed_cols, list) and len(parsed_cols) > 0:
                    template = dict(template)  # convert to editable dict
                    template["table_columns_json"] = columns
            except Exception:
                pass
                
        # Build Context
        from services.template_context import build_export_context
        context = build_export_context(conn, receipts, filters)
        
        # Render dynamic Excel workbook
        from services.template_excel_renderer import TemplateExcelRenderer
        try:
            renderer = TemplateExcelRenderer(template, receipts, context)
            buf = renderer.render()
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Excel generation failed: {str(e)}")
            
        # Write export history log
        try:
            conn.execute(
                """
                INSERT INTO export_history (template_id, export_format, filters_json, receipt_count, file_path)
                VALUES (?, ?, ?, ?, ?)
                """,
                (template["id"], "excel", json.dumps(filters), count, "in-memory")
            )
            conn.commit()
        except Exception:
            pass # resilient history logging
            
    # Format a professional filename
    clean_name = template.get("template_name", "export").replace(" ", "_").lower()
    filename = f"{clean_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    from datetime import datetime  # Ensure datetime is imported for formatting if needed
    
    # Let's import datetime at module level or inside route
    filename = f"{clean_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/pdf/v2")
def download_pdf_v2(
    template_id: Optional[int] = Query(None),
    columns: Optional[str] = Query(None, description="JSON array of column overrides"),
    vendor: Optional[str] = Query(None),
    month: Optional[int] = Query(None),
    year: Optional[int] = Query(None),
    hostel_no: Optional[int] = Query(None),
    batch_id: Optional[int] = Query(None),
    category: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
):
    from fastapi import HTTPException
    import json
    from datetime import datetime
    
    filters = {k: v for k, v in dict(
        vendor=vendor, month=month, year=year, hostel_no=hostel_no,
        batch_id=batch_id, category=category, date_from=date_from, date_to=date_to,
    ).items() if v is not None}
    
    with get_db() as conn:
        from services.query_engine import query_receipts
        count, receipts = query_receipts(conn, **filters)
        
        # Resolve Template
        from services.template_service import get_template, get_default_template
        template = None
        if template_id is not None:
            template = get_template(conn, template_id)
        if not template:
            template = get_default_template(conn)
            
        if not template:
            raise HTTPException(status_code=404, detail="No export templates found.")
            
        # Support export-time dynamic column overrides
        if columns:
            try:
                parsed_cols = json.loads(columns)
                if isinstance(parsed_cols, list) and len(parsed_cols) > 0:
                    template = dict(template)  # convert to editable dict
                    template["table_columns_json"] = columns
            except Exception:
                pass
                
        # Build Context
        from services.template_context import build_export_context
        context = build_export_context(conn, receipts, filters)
        
        # Render dynamic PDF document
        from services.template_pdf_renderer import TemplatePDFRenderer
        try:
            renderer = TemplatePDFRenderer(template, receipts, context)
            buf = renderer.render()
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"PDF generation failed: {str(e)}")
            
        # Write export history log
        try:
            conn.execute(
                """
                INSERT INTO export_history (template_id, export_format, filters_json, receipt_count, file_path)
                VALUES (?, ?, ?, ?, ?)
                """,
                (template["id"], "pdf", json.dumps(filters), count, "in-memory")
            )
            conn.commit()
        except Exception:
            pass # resilient history logging
            
    clean_name = template.get("template_name", "export").replace(" ", "_").lower()
    filename = f"{clean_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )

