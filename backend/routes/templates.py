"""API endpoints for export templates management."""

import os
import shutil
from pathlib import Path
from typing import List
from fastapi import APIRouter, HTTPException, File, UploadFile, Depends

from config import DATA_DIR
from database.connection import get_db
from models.schemas import TemplateCreate, TemplateUpdate, TemplateResponse
import services.template_service as service

router = APIRouter(prefix="/api/templates", tags=["templates"])

# Ensure logos directory exists inside DATA_DIR
LOGOS_DIR = Path(DATA_DIR) / "logos"
LOGOS_DIR.mkdir(parents=True, exist_ok=True)

@router.get("", response_model=List[TemplateResponse])
def get_templates():
    """List all available templates."""
    with get_db() as conn:
        return service.list_templates(conn)

@router.post("", response_model=TemplateResponse)
def create_template(tpl: TemplateCreate):
    """Create a new template."""
    with get_db() as conn:
        try:
            return service.create_template(conn, tpl.model_dump())
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

@router.get("/meta/voucher")
def voucher_options():
    """Defaults, Particulars suggestions and placeholders for the voucher format editor."""
    from services import voucher_service
    return {
        "defaults": voucher_service.DEFAULT_VOUCHER,
        "particulars_suggestions": voucher_service.PARTICULARS_SUGGESTIONS,
        "placeholders": voucher_service.PLACEHOLDERS,
        "text_placeholders": ["amount", "amount_words", "vendor", "voucher_no", "dated", "bill_count"],
    }


@router.post("/excel-file")
async def upload_excel_template(file: UploadFile = File(...)):
    """Upload the user's own Excel form; returns where it is stored and which markers it uses."""
    import uuid
    from services import excel_template_service as xl
    from services.template_files import MAX_FILE_BYTES
    from services.upload_service import read_upload_limited
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Please upload an Excel .xlsx file")
    data = await read_upload_limited(file, MAX_FILE_BYTES, "Excel template")
    try:
        report = xl.inspect(data)
    except xl.ExcelTemplateError as e:
        raise HTTPException(status_code=400, detail=str(e))
    folder = Path(DATA_DIR) / "excel_templates"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.xlsx"
    (folder / name).write_bytes(data)
    return {"path": f"/data/excel_templates/{name}", "file_name": file.filename, **report}


@router.get("/excel-starter")
def excel_starter_file():
    """An example Excel form showing how {{markers}} work."""
    from fastapi.responses import Response
    from services.excel_template_service import starter_workbook
    return Response(starter_workbook(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="AuditArk_Excel_Template_Starter.xlsx"'})


@router.get("/meta/excel")
def excel_template_options():
    from services.excel_template_service import GLOBAL_FIELDS, ROW_FIELDS
    return {"row_fields": ROW_FIELDS, "global_fields": GLOBAL_FIELDS}


@router.post("/preview-image")
def preview_image(tpl: TemplateCreate, width: int = 520):
    """Preview picture of an unsaved template (any layout) filled with sample bills."""
    from fastapi.responses import Response
    from services.template_files import TemplateFileError, render_png
    try:
        return Response(render_png(tpl.model_dump(), max(200, min(width, 900))), media_type="image/png")
    except TemplateFileError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/import", response_model=TemplateResponse)
async def import_template_file(file: UploadFile = File(...)):
    """Add a template from an .auditark-template file (exported from this or another PC)."""
    from services.template_files import MAX_FILE_BYTES, TemplateFileError, import_template
    from services.upload_service import read_upload_limited
    raw = await read_upload_limited(file, MAX_FILE_BYTES, "Template file")
    try:
        with get_db() as conn:
            return import_template(conn, raw)
    except TemplateFileError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{template_id}/export")
def export_template_file(template_id: int):
    """Download a template as an .auditark-template file (backup or sharing)."""
    import json
    import re
    from fastapi.responses import Response
    from services.template_files import export_template
    with get_db() as conn:
        tpl = service.get_template(conn, template_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    safe = re.sub(r"[^\w\- ]+", "", tpl["template_name"]).strip().replace(" ", "_") or "template"
    return Response(
        json.dumps(export_template(tpl), indent=1),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{safe}.auditark-template"'},
    )


@router.get("/{template_id}/thumbnail")
def template_thumbnail(template_id: int, width: int = 360):
    """First page of the template rendered with sample bills (for the gallery)."""
    from fastapi.responses import Response
    from services.template_files import thumbnail_png
    with get_db() as conn:
        tpl = service.get_template(conn, template_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    try:
        png = thumbnail_png(tpl, max(120, min(width, 800)))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Thumbnail failed: {e}")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-cache"})


@router.get("/default", response_model=TemplateResponse)
def get_default_template():
    """Get the current default export template."""
    with get_db() as conn:
        default_tpl = service.get_default_template(conn)
        if not default_tpl:
            raise HTTPException(status_code=404, detail="No templates found.")
        return default_tpl

@router.get("/{template_id}", response_model=TemplateResponse)
def get_template(template_id: int):
    """Get a single template by ID."""
    with get_db() as conn:
        tpl = service.get_template(conn, template_id)
        if not tpl:
            raise HTTPException(status_code=404, detail=f"Template with ID {template_id} not found.")
        return tpl

@router.put("/{template_id}", response_model=TemplateResponse)
def update_template(template_id: int, tpl: TemplateUpdate):
    """Update an existing template."""
    with get_db() as conn:
        try:
            updated = service.update_template(conn, template_id, tpl.model_dump(exclude_unset=True))
            if not updated:
                raise HTTPException(status_code=404, detail=f"Template with ID {template_id} not found.")
            return updated
        except ValueError as ve:
            raise HTTPException(status_code=403, detail=str(ve))
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

@router.delete("/{template_id}")
def delete_template(template_id: int):
    """Delete a template by ID."""
    with get_db() as conn:
        try:
            success = service.delete_template(conn, template_id)
            if not success:
                raise HTTPException(status_code=404, detail=f"Template with ID {template_id} not found.")
            return {"status": "ok", "message": "Template deleted successfully."}
        except ValueError as ve:
            raise HTTPException(status_code=403, detail=str(ve))
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

@router.post("/{template_id}/duplicate", response_model=TemplateResponse)
def duplicate_template(template_id: int):
    """Clone an existing template."""
    with get_db() as conn:
        tpl = service.duplicate_template(conn, template_id)
        if not tpl:
            raise HTTPException(status_code=404, detail=f"Template with ID {template_id} not found.")
        return tpl

@router.post("/{template_id}/set-default", response_model=TemplateResponse)
def set_default_template(template_id: int):
    """Set template as system-wide default."""
    with get_db() as conn:
        tpl = service.set_default_template(conn, template_id)
        if not tpl:
            raise HTTPException(status_code=404, detail=f"Template with ID {template_id} not found.")
        return tpl

@router.post("/upload-logo")
async def upload_logo(file: UploadFile = File(...)):
    """Upload a logo image to be used in export templates."""
    import io
    import uuid
    from PIL import Image
    from services.template_files import ALLOWED_IMAGE_EXTS, MAX_IMAGE_BYTES
    from services.upload_service import read_upload_limited

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail="Only PNG, JPG, JPEG, or WebP logo files are allowed.")

    data = await read_upload_limited(file, MAX_IMAGE_BYTES, "Logo image")
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
    except Exception:
        raise HTTPException(status_code=400, detail="Uploaded logo is not a valid image file.")

    # Safe filename generation to prevent directory traversal
    safe_filename = f"{uuid.uuid4().hex}{ext}"
    dest_path = LOGOS_DIR / safe_filename

    try:
        dest_path.write_bytes(data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save logo: {str(e)}")

    # Relative URL that Taf/React frontend can resolve and backend can locate
    logo_url = f"/data/logos/{safe_filename}"
    return {"status": "ok", "logo_url": logo_url}

@router.post("/preview")
def preview_template(tpl: TemplateCreate):
    """Generate a dynamic PDF preview of a template layout with sample data."""
    from datetime import datetime
    from fastapi.responses import StreamingResponse
    from services.template_pdf_renderer import TemplatePDFRenderer
    from services.query_engine import query_receipts

    # Try to fetch up to 3 real receipts from the DB to make preview authentic
    receipts = []
    try:
        with get_db() as conn:
            _, db_receipts = query_receipts(conn)
            receipts = db_receipts[:3]
    except Exception:
        pass

    # Standard realistic mock receipts to guarantee render if DB is empty
    if not receipts:
        receipts = [
            {
                "id": 1,
                "vendor": "Ramesh Provision Store",
                "invoice_no": "INV-2026-089",
                "date": "2026-05-02",
                "amount": 45200.00,
                "tax": 2260.00,
                "total": 47460.00,
                "grand_total": 47460.00,
                "total_tax": 2260.00,
                "sub_total": 45200.00,
                "category": "Provision",
                "hostel_no": 7,
                "gstin": "06AAAAA1111A1Z1",
                "pan": "ABCDE1234F",
                "place_of_supply": "Haryana"
            },
            {
                "id": 2,
                "vendor": "Sharma Milk Agency",
                "invoice_no": "INV-2026-092",
                "date": "2026-05-05",
                "amount": 82500.00,
                "tax": 0.00,
                "total": 82500.00,
                "grand_total": 82500.00,
                "total_tax": 0.00,
                "sub_total": 82500.00,
                "category": "Dairy",
                "hostel_no": 7,
                "gstin": "06BBBBB2222B2Z2",
                "pan": "FGHIJ5678K",
                "place_of_supply": "Punjab"
            },
            {
                "id": 3,
                "vendor": "Aggarwal & Sons",
                "invoice_no": "INV-10492",
                "date": "2026-05-12",
                "amount": 27120.00,
                "tax": 1356.00,
                "total": 28476.00,
                "grand_total": 28476.00,
                "total_tax": 1356.00,
                "sub_total": 27120.00,
                "category": "Groceries",
                "hostel_no": 7,
                "gstin": "06CCCCC3333C3Z3",
                "pan": "LMNOP9012Q",
                "place_of_supply": "Delhi"
            }
        ]

    # Build standard mock context values
    mock_context = {
        "batch_name": "May 2026 Vendor Ledger",
        "total_receipts": str(len(receipts)),
        "total_amount": sum(float(r.get("total") or r.get("grand_total") or 0.0) for r in receipts),
        "total_tax": sum(float(r.get("tax") or r.get("total_tax") or 0.0) for r in receipts),
        "current_date": datetime.now().strftime("%d-%b-%Y"),
        "institution_name": "NIT Kurukshetra Mess Committee",
        "hostel_number": "Hostel No. 7",
        "batch_date_range": "02-May-2026 to 12-May-2026"
    }

    try:
        if tpl.layout == "voucher":
            from services import voucher_service
            data = tpl.model_dump()
            cfg = voucher_service.load_config(data)
            vouchers = voucher_service.build_vouchers(receipts, cfg)[:2]  # preview only; numbers not saved
            pdf_buf = voucher_service.render_pdf(data, vouchers)
        else:
            renderer = TemplatePDFRenderer(tpl.model_dump(), receipts, mock_context)
            pdf_buf = renderer.render()
        return StreamingResponse(
            pdf_buf,
            media_type="application/pdf",
            headers={"Content-Disposition": "inline; filename=preview.pdf"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF rendering failed: {str(e)}")

