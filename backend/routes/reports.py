"""Report generation endpoints."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from database.connection import get_db
from services.report_engine import vendor_report, monthly_report, hostel_report, yearly_report

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/vendor")
def get_vendor_report(
    vendor: str = Query(...),
    month: Optional[int] = Query(None),
    year: Optional[int] = Query(None),
):
    with get_db() as conn:
        return vendor_report(conn, vendor, month, year)


@router.get("/monthly")
def get_monthly_report(
    month: int = Query(...),
    year: int = Query(...),
):
    with get_db() as conn:
        return monthly_report(conn, month, year)


@router.get("/hostel")
def get_hostel_report(
    hostel_no: int = Query(...),
    month: int = Query(...),
    year: int = Query(...),
):
    with get_db() as conn:
        return hostel_report(conn, hostel_no, month, year)


@router.get("/yearly")
def get_yearly_report(year: int = Query(...)):
    with get_db() as conn:
        return yearly_report(conn, year)


@router.get("/{report_type}/export")
def export_report(
    report_type: str,
    format: str = Query("pdf", pattern="^(pdf|excel)$"),
    vendor: Optional[str] = Query(None),
    month: Optional[int] = Query(None, ge=1, le=12),
    year: Optional[int] = Query(None),
    hostel_no: Optional[int] = Query(None),
):
    """The report shown on the Reports page, as a PDF or Excel file."""
    import re
    from fastapi.responses import StreamingResponse
    from services import report_export

    from services import license_service

    with get_db() as conn:
        try:
            doc = report_export.build(conn, report_type, vendor, month, year, hostel_no)
        except report_export.ReportParamsError as e:
            raise HTTPException(status_code=400, detail=str(e))
        if format == "pdf":
            buf, media, ext = report_export.render_pdf(doc), "application/pdf", "pdf"
        else:
            buf = report_export.render_excel(doc)
            media, ext = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
        buf = license_service.watermark_export(conn, buf, format)
    name = re.sub(r"[^\w-]+", "_", doc.file_stem).strip("_") + f".{ext}"
    return StreamingResponse(buf, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})
