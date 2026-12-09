"""OCR scanning endpoint — accepts a single image or PDF, returns extracted fields."""

import base64
import io
import re
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, UploadFile, HTTPException
from fastapi.concurrency import run_in_threadpool

from config import IMAGE_EXTENSIONS
from services.dates import month_first_for, normalize_date
from services.ocr_service import process_receipt_image, process_receipt_pdf
from services.pdf_service import PdfError
from services.upload_service import MAX_UPLOAD_IMAGE_BYTES, read_upload_limited

router = APIRouter(prefix="/api/ocr", tags=["ocr"])


def _normalize_date_for_input(raw_date: str, currency: str | None = None) -> str:
    """YYYY-MM-DD for the date input, or "" if OCR's text isn't a clear date."""
    return normalize_date(raw_date, month_first_for(currency))


MAX_PDF_BYTES = 25 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/bmp", "image/tiff"}


def _is_pdf(file: UploadFile) -> bool:
    return file.content_type == "application/pdf" or (file.filename or "").lower().endswith(".pdf")


@router.post("/scan")
async def scan_receipt(file: UploadFile = File(...)):
    """Run OCR on a single uploaded image or PDF and return extracted fields.

    This is used by the staging preview UI to auto-fill receipt data
    without persisting the image to the database. For a PDF the response
    also carries `preview_png` (base64): the rendered pages, which the UI
    stores in place of the PDF so the rest of the pipeline stays image-based.
    """
    is_pdf = _is_pdf(file)
    if not is_pdf and file.content_type not in IMAGE_TYPES:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {file.content_type}")

    extra = {}
    if is_pdf:
        data = await read_upload_limited(file, MAX_PDF_BYTES, "PDF")
        try:
            # OCR is blocking: run it off the event loop so other requests keep working.
            fields, preview_png, source = await run_in_threadpool(process_receipt_pdf, data)
        except PdfError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"PDF processing failed: {str(e)}")
        extra = {"source": source, "preview_png": base64.b64encode(preview_png).decode("ascii")}
    else:
        img_data = await read_upload_limited(file, MAX_UPLOAD_IMAGE_BYTES, "Image")
        try:
            from PIL import Image
            with Image.open(io.BytesIO(img_data)) as img:
                img.verify()
        except Exception:
            raise HTTPException(status_code=400, detail="Uploaded file is not a valid image")

        raw_suffix = Path(file.filename or "img.jpg").suffix.lower()
        suffix = raw_suffix if raw_suffix in IMAGE_EXTENSIONS else ".jpg"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(img_data)
            tmp_path = tmp.name

        try:
            fields = await run_in_threadpool(process_receipt_image, tmp_path)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"OCR failed: {str(e)}")
        finally:
            Path(tmp_path).unlink(missing_ok=True)
        extra = {"source": "image"}

    # Build category remark
    category = fields.get("category")
    remarks = f"[Auto] {category}" if category else ""
    normalized_date = _normalize_date_for_input(fields.get("date") or "", fields.get("currency"))
    normalized_due_date = _normalize_date_for_input(fields.get("due_date") or "", fields.get("currency"))

    result = {
        "vendor": fields.get("vendor_name") or "",
        "invoice_no": fields.get("invoice_number") or "",
        "date": normalized_date,
        "hostel_no": fields.get("hostel_number") or "",
        "amount": fields.get("sub_total") or fields.get("grand_total") or "0.00",
        "tax": fields.get("total_tax") or "0.00",
        "total": fields.get("grand_total") or "0.00",
        "account_no": fields.get("account_number") or "",
        "ifsc": fields.get("ifsc_code") or "",
        "remarks": remarks,
        "ocr_line_count": fields.get("ocr_line_count", 0),
        "confidence": fields.get("confidence") or 0.0,
        # New fields
        "gstin": fields.get("gstin") or "",
        "pan": fields.get("pan") or "",
        "currency": fields.get("currency") or "",
        "payment_method": fields.get("payment_method") or "",
        "due_date": normalized_due_date,
        "discount": fields.get("discount") or "0.00",
        "po_number": fields.get("po_number") or "",
        "place_of_supply": fields.get("place_of_supply") or "",
        # Extra fields
        "amount_paid": fields.get("amount_paid") or "0.00",
        "amount_remaining": fields.get("amount_remaining") or "0.00",
        "shipping_amount": fields.get("shipping_amount") or "0.00",
        "order_number": fields.get("order_number") or "",
        "waybill_number": fields.get("waybill_number") or "",
        "phone": fields.get("phone") or "",
        "email": fields.get("email") or "",
        "customer_name": fields.get("customer_name") or "",
        "billing_address": fields.get("billing_address") or "",
        "shipping_address": fields.get("shipping_address") or "",
        "items_count": str(fields.get("items_count")) if fields.get("items_count") is not None else "",
        # How sure OCR was per field (0..1), and the raw text for search.
        "field_confidence": fields.get("field_confidence") or {},
        "ocr_text": fields.get("ocr_text") or "",
        **extra,
    }

    return result
