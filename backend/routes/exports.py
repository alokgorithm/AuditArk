"""Excel and PDF export endpoints."""

import io
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from database.connection import get_db
from services.excel_export import generate_draft_excel, generate_excel
from services.export_safety import sanitize_spreadsheet_cell
from services.pdf_file_export import generate_pdf
from services import license_service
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
        buf = license_service.watermark_export(conn, generate_excel(conn, **filters), "excel")

    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=receipts_export.xlsx"},
    )


class DraftExportRequest(BaseModel):
    batch_id: int
    rows: list[dict]
    template_id: Optional[int] = None
    group_by: Optional[str] = None


@router.post("/drafts/template/{fmt}")
def export_drafts_template(fmt: str, req: DraftExportRequest):
    """Drafts through one of your templates (PDF, Excel, CSV, voucher), without saving them.

    Voucher numbers are not advanced: these bills aren't in the books yet.
    """
    from services.excel_export import draft_receipts
    if fmt not in _MEDIA:
        raise HTTPException(status_code=400, detail=f"Unknown format: {fmt}")
    if not req.rows:
        raise HTTPException(status_code=400, detail="No receipts to export")
    return _template_export(fmt, req.template_id, None, {"batch_id": req.batch_id}, req.group_by,
                            None, False, receipts_override=draft_receipts(req.rows, req.batch_id))


@router.post("/drafts/excel")
def export_drafts_excel(req: DraftExportRequest):
    """Excel of a batch's drafts as they are on screen, without saving them to the database."""
    if not req.rows:
        raise HTTPException(status_code=400, detail="No receipts to export")
    with get_db() as conn:
        buf = license_service.watermark_export(conn, generate_draft_excel(conn, req.batch_id, req.rows), "excel")
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=batch_{req.batch_id}_drafts.xlsx"},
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
                raise HTTPException(status_code=400, detail="vendor parameter required for vendor report")
            buf = generate_vendor_pdf(conn, vendor, month, year)
            filename = f"vendor_report_{vendor}.pdf"
        elif report_type == "monthly":
            if not month or not year:
                raise HTTPException(status_code=400, detail="month and year required for monthly report")
            buf = generate_monthly_pdf(conn, month, year)
            filename = f"monthly_report_{year}_{month:02d}.pdf"
        elif report_type == "hostel":
            if not hostel_no or not month or not year:
                raise HTTPException(status_code=400, detail="hostel_no, month, and year required for hostel report")
            buf = generate_hostel_pdf(conn, hostel_no, month, year)
            filename = f"hostel_{hostel_no}_report_{year}_{month:02d}.pdf"
        else:
            raise HTTPException(status_code=400, detail=f"Unknown report_type: {report_type}")
        buf = license_service.watermark_export(conn, buf, "pdf")

    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.post("/pdf")
def export_pdf(req: PDFExportRequest):
    if not req.data:
        raise HTTPException(status_code=400, detail="No data to export")
    try:
        out = generate_pdf(req.path, req.data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    with get_db() as conn:
        if license_service.needs_watermark(conn):
            out.write_bytes(license_service.watermark_export(conn, io.BytesIO(out.read_bytes()), "pdf").getvalue())
    return {"status": "success", "path": str(out)}


# ── Template-driven exports (v2) ───────────────────────────────────────────
# One code path for PDF / Excel / CSV. The chosen template's `layout` decides
# the shape: "table" (column report) or "voucher" (purchase voucher form).

_MEDIA = {
    "pdf": ("application/pdf", "pdf"),
    "excel": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "csv": ("text/csv; charset=utf-8", "csv"),
}


def _template_export(
    fmt: str, template_id, columns, filters: dict,
    group_by: Optional[str] = None, start_no: Optional[int] = None, commit_numbers: bool = True,
    receipts_override: Optional[list] = None,
):
    import csv
    import io
    import json
    from fastapi import HTTPException
    from services import voucher_service
    from services.query_engine import query_receipts
    from services.template_context import build_export_context
    from services.template_service import get_template, get_default_template

    filters = {k: v for k, v in filters.items() if v is not None}
    with get_db() as conn:
        if receipts_override is not None:
            count, receipts = len(receipts_override), receipts_override
        else:
            count, receipts = query_receipts(conn, **filters)
        template = get_template(conn, template_id) if template_id is not None else None
        template = template or get_default_template(conn)
        if not template:
            raise HTTPException(status_code=404, detail="No export templates found.")
        template = dict(template)

        try:
            if template.get("layout") == "excel_file":
                from services import excel_template_service
                from services.template_files import _data_file
                if fmt != "excel":
                    raise HTTPException(status_code=400,
                                        detail="This template is your own Excel file — export it as Excel.")
                source = _data_file(template.get("source_file"))
                if not source:
                    raise HTTPException(status_code=400, detail="The Excel file for this template is missing.")
                try:
                    saved = json.loads(template.get("voucher_json") or "{}").get("group_by")
                except (ValueError, AttributeError):
                    saved = None
                context = build_export_context(conn, receipts, filters)
                buf = excel_template_service.fill(source, receipts, context,
                                                  group_by="vendor" if (group_by or saved) == "vendor" else "none")
            elif template.get("layout") == "voucher":
                cfg = voucher_service.load_config(template)
                if group_by in ("vendor", "bill"):
                    cfg["group_by"] = group_by
                vouchers = voucher_service.build_vouchers(receipts, cfg, start_no=start_no)
                template["voucher_json"] = json.dumps(cfg)
                if fmt == "pdf":
                    buf = voucher_service.render_pdf(template, vouchers)
                elif fmt == "excel":
                    buf = voucher_service.render_excel(template, vouchers)
                else:
                    buf = voucher_service.render_csv(vouchers)
                if commit_numbers and vouchers and cfg["numbering"].get("enabled"):
                    _save_next_voucher_number(conn, template["id"],
                                              voucher_service.next_number_after(vouchers, cfg, start_no))
            else:
                if columns:
                    try:
                        parsed = json.loads(columns)
                        if isinstance(parsed, list) and parsed:
                            template["table_columns_json"] = columns
                    except ValueError:
                        pass
                context = build_export_context(conn, receipts, filters)
                if fmt == "pdf":
                    from services.template_pdf_renderer import TemplatePDFRenderer
                    buf = TemplatePDFRenderer(template, receipts, context).render()
                elif fmt == "excel":
                    from services.template_excel_renderer import TemplateExcelRenderer
                    buf = TemplateExcelRenderer(template, receipts, context).render()
                else:
                    cols = json.loads(template.get("table_columns_json") or "[]")
                    text = io.StringIO()
                    writer = csv.writer(text)
                    writer.writerow([sanitize_spreadsheet_cell(c.get("label") or c.get("field")) for c in cols])
                    for i, r in enumerate(receipts, 1):
                        writer.writerow([
                            i if c.get("field") == "row_num" else sanitize_spreadsheet_cell(r.get(c.get("field"), ""))
                            for c in cols
                        ])
                    buf = io.BytesIO(text.getvalue().encode("utf-8-sig"))
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"{fmt.upper()} generation failed: {e}")

        try:
            conn.execute(
                "INSERT INTO export_history (template_id, export_format, filters_json, receipt_count, file_path) "
                "VALUES (?, ?, ?, ?, ?)",
                (template["id"], fmt, json.dumps(filters), count, "in-memory"),
            )
        except Exception:
            pass  # history is best-effort
        buf = license_service.watermark_export(conn, buf, fmt)

    media, ext = _MEDIA[fmt]
    clean_name = (template.get("template_name") or "export").replace(" ", "_").lower()
    filename = f"{clean_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{ext}"
    return StreamingResponse(buf, media_type=media,
                             headers={"Content-Disposition": f"attachment; filename={filename}"})


def _save_next_voucher_number(conn, template_id: int, next_no: int):
    """Persist the voucher counter (state, so allowed even on built-in templates)."""
    import json
    row = conn.execute("SELECT voucher_json FROM export_templates WHERE id = ?", (template_id,)).fetchone()
    try:
        data = json.loads(row["voucher_json"] or "{}") if row else {}
    except ValueError:
        data = {}
    data.setdefault("numbering", {})["next"] = next_no
    conn.execute("UPDATE export_templates SET voucher_json = ? WHERE id = ?", (json.dumps(data), template_id))


def _export_route(fmt: str):
    def route(
        template_id: Optional[int] = Query(None),
        columns: Optional[str] = Query(None, description="JSON array of column overrides (table layout)"),
        vendor: Optional[str] = Query(None),
        month: Optional[int] = Query(None),
        year: Optional[int] = Query(None),
        hostel_no: Optional[int] = Query(None),
        batch_id: Optional[int] = Query(None),
        category: Optional[str] = Query(None),
        date_from: Optional[str] = Query(None),
        date_to: Optional[str] = Query(None),
        group_by: Optional[str] = Query(None, description="voucher layout: 'vendor' or 'bill'"),
        start_no: Optional[int] = Query(None, description="voucher layout: first voucher number"),
        commit_numbers: bool = Query(True, description="voucher layout: save the next number"),
    ):
        filters = dict(vendor=vendor, month=month, year=year, hostel_no=hostel_no, batch_id=batch_id,
                       category=category, date_from=date_from, date_to=date_to)
        return _template_export(fmt, template_id, columns, filters, group_by, start_no, commit_numbers)
    return route


router.add_api_route("/excel/v2", _export_route("excel"), methods=["GET"])
router.add_api_route("/pdf/v2", _export_route("pdf"), methods=["GET"])
router.add_api_route("/csv/v2", _export_route("csv"), methods=["GET"])
