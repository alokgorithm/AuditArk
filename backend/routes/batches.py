"""Batch CRUD + multi-format upload + push + delete endpoints."""

import json
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File, Form

from config import DATA_DIR
from database.connection import get_db
from models.schemas import BatchCreate, BatchResponse
from services.upload_service import process_uploaded_files, save_image, safe_filename
from services.receipt_service import insert_receipt, compute_image_hash, check_duplicate

router = APIRouter(prefix="/api/batches", tags=["batches"])

STAGING_DIR = DATA_DIR / "staging"


@router.get("", response_model=list[BatchResponse])
def list_batches():
    with get_db() as conn:
        rows = conn.execute("""
            SELECT b.*,
                   COALESCE((SELECT COUNT(*) FROM staging_receipts s WHERE s.batch_id = b.id), 0) AS staging_count
            FROM batches b
            ORDER BY b.created_at DESC
        """).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            # Ensure staging_count is in the dict
            if "staging_count" not in d:
                d["staging_count"] = 0
            result.append(d)
        return result


@router.post("", response_model=BatchResponse, status_code=201)
def create_batch(batch: BatchCreate):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO batches (name, source_folder) VALUES (?, ?)",
            (batch.name, batch.source_folder),
        )
        row = conn.execute(
            "SELECT * FROM batches WHERE id = last_insert_rowid()"
        ).fetchone()
        return dict(row)


@router.post("/{batch_id}/upload")
async def upload_files(batch_id: int, files: list[UploadFile] = File(...)):
    """Upload receipt files to a batch.

    Accepts any mix of:
    - Images (.jpg, .png, .bmp, .tiff, .webp) — OCR runs automatically, receipt created
    - PDF invoices (.pdf) — text layer read directly (OCR for scanned PDFs); pages stored as PNG
    - ZIP files (.zip) — images extracted, OCR runs on each
    - CSV files (.csv) — OCR output imported directly (no OCR needed)
    """
    with get_db() as conn:
        batch = conn.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone()
        if not batch:
            raise HTTPException(status_code=404, detail="Batch not found")

        file_data = []
        for f in files:
            content = await f.read()
            file_data.append((f.filename or "unknown", content))

        result = process_uploaded_files(conn, batch_id, file_data)

    total = result["images"] + result["csv_receipts"] + result["zip_images"]
    return {
        "batch_id": batch_id,
        "total_imported": total,
        "images": result["images"],
        "csv_receipts": result["csv_receipts"],
        "zip_images": result["zip_images"],
        "duplicates": result.get("duplicates", []),
        "errors": result["errors"],
        "ocr_details": result.get("ocr_details", []),
    }


@router.post("/{batch_id}/push")
async def push_batch(
    batch_id: int,
    files: list[UploadFile] = File(default=[]),
    receipts_json: str = Form(...),
):
    """Push staged receipts into the main receipts table.

    Accepts:
    - receipts_json: JSON array of receipt objects (each with a `filename` key)
    - files: corresponding image files
    """
    receipts = json.loads(receipts_json)

    with get_db() as conn:
        batch = conn.execute(
            "SELECT * FROM batches WHERE id = ?", (batch_id,)
        ).fetchone()
        if not batch:
            raise HTTPException(status_code=404, detail="Batch not found")

        # Map uploaded files by filename for lookup
        file_contents: dict[str, bytes] = {}
        for f in files:
            content = await f.read()
            file_contents[f.filename or "unknown"] = content

        inserted = 0
        duplicates = []

        for r in receipts:
            img_path = None
            img_hash = None
            fname = r.get("filename")

            if fname:
                content = b""
                # Check if it was uploaded with non-empty content
                if fname in file_contents and len(file_contents[fname]) > 0:
                    content = file_contents[fname]
                else:
                    # Try to read the actual image file from the backend staging directory
                    try:
                        staging_file = STAGING_DIR / str(batch_id) / safe_filename(fname)
                    except ValueError:
                        staging_file = None
                    if staging_file is not None and staging_file.exists():
                        try:
                            content = staging_file.read_bytes()
                        except Exception as e:
                            print(f"Error reading staging file {staging_file}: {e}")

                # Fallback to the uploaded file if we still have no content (e.g. really an empty file upload)
                if not content and fname in file_contents:
                    content = file_contents[fname]

                if content:
                    img_hash = compute_image_hash(content)

                    # Skip duplicates
                    existing = check_duplicate(conn, img_hash)
                    if existing:
                        duplicates.append({
                            "file": fname,
                            "existing_receipt_id": existing["id"],
                            "existing_batch_id": existing["batch_id"],
                        })
                        continue

                    abs_path = save_image(batch_id, fname, content)
                    img_path = f"images/{batch_id}/{abs_path.name}"

            hostel_no = None
            if r.get("hostel_no"):
                try:
                    hostel_no = int(r["hostel_no"])
                except (ValueError, TypeError):
                    pass

            receipt_data = {
                "batch_id": batch_id,
                "vendor": r.get("vendor") or None,
                "date": r.get("date") or None,
                "invoice_no": r.get("invoice_no") or None,
                "amount": r.get("amount") or None,
                "tax": r.get("tax") or None,
                "total": r.get("total") or None,
                "hostel_no": hostel_no,
                "account_no": r.get("account_no") or None,
                "ifsc": r.get("ifsc") or None,
                "remarks": r.get("remarks") or None,
                "gstin": r.get("gstin") or None,
                "pan": r.get("pan") or None,
                "currency": r.get("currency") or None,
                "payment_method": r.get("payment_method") or None,
                "due_date": r.get("due_date") or None,
                "discount": r.get("discount") or None,
                "po_number": r.get("po_number") or None,
                "place_of_supply": r.get("place_of_supply") or None,
                "extra_fields": r.get("extra_fields") or None,
                "confidence": r.get("confidence") if r.get("confidence") is not None else None,
                "image_path": img_path,
                "image_hash": img_hash,
                "status": "reviewed",
            }
            # Copy flat extra fields from frontend request so they get persisted into extra_fields JSON blob
            for f in ["amount_paid", "amount_remaining", "shipping_amount", "order_number", "waybill_number", "phone", "email", "customer_name", "billing_address", "shipping_address", "items_count"]:
                if f in r:
                    receipt_data[f] = r[f]
            insert_receipt(conn, receipt_data)
            inserted += 1

        return {
            "batch_id": batch_id,
            "inserted": inserted,
            "duplicates": duplicates,
        }


@router.delete("/{batch_id}")
def delete_batch(batch_id: int):
    with get_db() as conn:
        # Check if the batch exists
        batch = conn.execute("SELECT id FROM batches WHERE id = ?", (batch_id,)).fetchone()
        if not batch:
            raise HTTPException(status_code=404, detail="Batch not found")

        # Update reviewed receipts to set batch_id = NULL
        conn.execute("UPDATE receipts SET batch_id = NULL WHERE batch_id = ?", (batch_id,))

        # Delete staging drafts
        conn.execute("DELETE FROM staging_receipts WHERE batch_id = ?", (batch_id,))

        # Delete the batch record
        conn.execute("DELETE FROM batches WHERE id = ?", (batch_id,))
        conn.commit()

    # Clean up temporary images in data/staging/{batch_id}/
    staging_batch_dir = STAGING_DIR / str(batch_id)
    if staging_batch_dir.exists():
        try:
            shutil.rmtree(staging_batch_dir)
        except Exception as e:
            # Log warning but don't fail the request
            print(f"Warning: failed to delete staging directory {staging_batch_dir}: {e}")

    return {"status": "ok", "message": f"Batch {batch_id} deleted successfully."}

