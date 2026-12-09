"""Staging receipt endpoints — save/load/delete draft receipts."""

import json
import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, UploadFile, Form, HTTPException
from pydantic import BaseModel

from config import DATA_DIR
from database.connection import get_db
from services.upload_service import MAX_UPLOAD_IMAGE_BYTES, read_upload_limited, safe_filename

router = APIRouter(prefix="/api/staging", tags=["staging"])

STAGING_DIR = DATA_DIR / "staging"
STAGING_DIR.mkdir(parents=True, exist_ok=True)


def _ensure_columns():
    """Ensure account_no and ifsc columns exist (migration safety)."""
    with get_db() as conn:
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(staging_receipts)").fetchall()}
        if "account_no" not in cols:
            conn.execute("ALTER TABLE staging_receipts ADD COLUMN account_no TEXT")
        if "ifsc" not in cols:
            conn.execute("ALTER TABLE staging_receipts ADD COLUMN ifsc TEXT")


_columns_checked = False


def _check_columns_once():
    global _columns_checked
    if not _columns_checked:
        _ensure_columns()
        _columns_checked = True


# =====================================================
# SAVE DRAFTS — multipart: images + metadata JSON
# =====================================================

def _json_dict_or_none(value) -> str | None:
    if isinstance(value, dict) and value:
        return json.dumps(value, sort_keys=True)
    if isinstance(value, str) and value.strip().startswith("{"):
        return value
    return None


def _parse_dict(value) -> dict:
    try:
        parsed = json.loads(value) if value else {}
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


@router.post("/{batch_id}/save")
async def save_drafts(
    batch_id: int,
    metadata: str = Form(...),
    files: list[UploadFile] = File(default=[]),
    adopted_ids: str = Form("[]"),
):
    """Save/upsert draft receipts for a batch.

    `metadata` is a JSON string: array of objects with keys:
      { client_id, vendor, date, invoice_no, amount, tax, total,
        hostel_no, account_no, ifsc, remarks, filename }

    `files` are the images, matched by filename to the metadata entries.
    Images are saved to DATA_DIR/staging/{batch_id}/.

    Drafts the background queue added (status 'new') survive a save unless the
    screen already holds them, listed in `adopted_ids`; otherwise a save made
    while the queue is still reading would drop its newest results.
    """
    _check_columns_once()

    try:
        entries = json.loads(metadata)
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail=f"Invalid metadata JSON: {e}")

    if not isinstance(entries, list):
        raise HTTPException(status_code=400, detail="metadata must be a JSON array")

    # Build filename → upload file mapping
    file_map = {}
    for f in files:
        file_map[f.filename] = f

    batch_dir = STAGING_DIR / str(batch_id)
    batch_dir.mkdir(parents=True, exist_ok=True)

    try:
        adopted = [int(i) for i in json.loads(adopted_ids or "[]")]
    except (ValueError, TypeError):
        adopted = []

    saved = 0
    with get_db() as conn:
        hashes = {r["image_path"]: r["image_hash"] for r in conn.execute(
            "SELECT image_path, image_hash FROM staging_receipts WHERE batch_id = ? AND image_hash IS NOT NULL",
            (batch_id,))}
        # Replace this screen's drafts; keep queue results it hasn't loaded yet.
        marks = ",".join("?" * len(adopted)) or "NULL"
        conn.execute(
            f"DELETE FROM staging_receipts WHERE batch_id = ? AND (status != 'new' OR id IN ({marks}))",
            [batch_id, *adopted])

        for entry in entries:
            filename = entry.get("filename", "")
            try:
                disk_name = safe_filename(filename) if filename else ""
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Invalid filename: {filename!r}")

            # Save image if provided
            image_path = ""
            if filename and filename in file_map:
                upload = file_map[filename]
                dest = batch_dir / disk_name
                data = await read_upload_limited(upload, MAX_UPLOAD_IMAGE_BYTES, filename)
                if len(data) > 0:
                    dest.write_bytes(data)
                    await upload.seek(0)  # reset for potential re-use
                elif not dest.exists():
                    dest.write_bytes(data)
                if dest.exists():
                    image_path = f"staging/{batch_id}/{disk_name}"
            elif filename:
                # Check if image already exists from previous save
                existing = batch_dir / disk_name
                if existing.exists():
                    image_path = f"staging/{batch_id}/{disk_name}"

            # Parse numeric fields safely
            def safe_float(val):
                if val is None or val == "":
                    return None
                try:
                    return float(str(val).replace(",", ""))
                except (ValueError, TypeError):
                    return None

            def safe_int(val):
                if val is None or val == "":
                    return None
                try:
                    return int(val)
                except (ValueError, TypeError):
                    return None

            # Pack extra fields into a JSON string
            extra_data = {}
            for f in ["amount_paid", "amount_remaining", "shipping_amount", "order_number", "waybill_number", "phone", "email", "customer_name", "billing_address", "shipping_address", "items_count"]:
                if f in entry:
                    extra_data[f] = entry[f]
            extra_fields_json = json.dumps(extra_data) if extra_data else None

            conn.execute(
                """INSERT INTO staging_receipts
                   (batch_id, vendor, date, invoice_no, amount, tax, total,
                    hostel_no, account_no, ifsc, remarks, status, image_path,
                    gstin, pan, currency, payment_method, due_date, discount,
                    po_number, place_of_supply, extra_fields, confidence,
                    field_confidence, ocr_text, image_hash)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?,
                           ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    batch_id,
                    entry.get("vendor", ""),
                    entry.get("date", ""),
                    entry.get("invoice_no", ""),
                    safe_float(entry.get("amount")),
                    safe_float(entry.get("tax")),
                    safe_float(entry.get("total")),
                    safe_int(entry.get("hostel_no")),
                    entry.get("account_no", ""),
                    entry.get("ifsc", ""),
                    entry.get("remarks", ""),
                    image_path,
                    entry.get("gstin") or None,
                    entry.get("pan") or None,
                    entry.get("currency") or None,
                    entry.get("payment_method") or None,
                    entry.get("due_date") or None,
                    safe_float(entry.get("discount")),
                    entry.get("po_number") or None,
                    entry.get("place_of_supply") or None,
                    extra_fields_json,
                    safe_float(entry.get("confidence")),
                    _json_dict_or_none(entry.get("field_confidence")),
                    entry.get("ocr_text") or None,
                    hashes.get(image_path),
                ),
            )
            saved += 1

    return {"status": "ok", "saved": saved}


# =====================================================
# LOAD DRAFTS
# =====================================================

@router.get("/{batch_id}/drafts")
def load_drafts(batch_id: int):
    """Load all saved draft receipts for a batch."""
    _check_columns_once()

    with get_db() as conn:
        rows = conn.execute(
            """SELECT id, vendor, date, invoice_no, amount, tax, total,
                      hostel_no, account_no, ifsc, remarks, status, image_path,
                      gstin, pan, currency, payment_method, due_date, discount,
                      po_number, place_of_supply, extra_fields, confidence,
                      field_confidence, ocr_text
               FROM staging_receipts
               WHERE batch_id = ?
               ORDER BY id""",
            (batch_id,),
        ).fetchall()

    drafts = []
    for row in rows:
        image_path = row["image_path"] or ""
        # Build full URL for the frontend (served via /data static mount)
        image_url = f"/data/{image_path}" if image_path else ""

        # Get actual file size from disk so frontend doesn't need to download the blob
        file_size = 0
        if image_path:
            abs_img = DATA_DIR / image_path
            if abs_img.exists():
                try:
                    file_size = abs_img.stat().st_size
                except OSError:
                    pass

        # Unpack extra fields JSON flatly
        extra_dict = {}
        if row["extra_fields"]:
            try:
                extra_dict = json.loads(row["extra_fields"])
            except Exception:
                pass

        draft = {
            "id": row["id"],
            "vendor": row["vendor"] or "",
            "date": row["date"] or "",
            "invoice_no": row["invoice_no"] or "",
            "amount": f"{row['amount']:.2f}" if row["amount"] else "0.00",
            "tax": f"{row['tax']:.2f}" if row["tax"] else "0.00",
            "total": f"{row['total']:.2f}" if row["total"] else "0.00",
            "hostel_no": str(row["hostel_no"]) if row["hostel_no"] else "",
            "account_no": row["account_no"] or "",
            "ifsc": row["ifsc"] or "",
            "remarks": row["remarks"] or "",
            "status": row["status"] or "draft",
            "image_path": image_path,
            "image_url": image_url,
            "file_size": file_size,
            "gstin": row["gstin"] or "",
            "pan": row["pan"] or "",
            "currency": row["currency"] or "",
            "payment_method": row["payment_method"] or "",
            "due_date": row["due_date"] or "",
            "discount": f"{row['discount']:.2f}" if row["discount"] else "0.00",
            "po_number": row["po_number"] or "",
            "place_of_supply": row["place_of_supply"] or "",
            "confidence": row["confidence"] if row["confidence"] is not None else None,
            "field_confidence": _parse_dict(row["field_confidence"]),
            "ocr_text": row["ocr_text"] or "",
        }

        # Add the 11 extra fields
        for f in ["amount_paid", "amount_remaining", "shipping_amount", "order_number", "waybill_number", "phone", "email", "customer_name", "billing_address", "shipping_address", "items_count"]:
            draft[f] = extra_dict.get(f) or ""

        drafts.append(draft)

    return {"batch_id": batch_id, "drafts": drafts, "count": len(drafts)}


# =====================================================
# DELETE DRAFTS
# =====================================================

class DeleteRequest(BaseModel):
    ids: list[int] = []


@router.delete("/{batch_id}/drafts")
def clear_drafts(batch_id: int):
    """Clear all drafts for a batch (called after successful push)."""
    with get_db() as conn:
        cursor = conn.execute(
            "DELETE FROM staging_receipts WHERE batch_id = ?", (batch_id,)
        )
        count = cursor.rowcount or 0

    # Also clean up staging images
    batch_dir = STAGING_DIR / str(batch_id)
    if batch_dir.exists():
        shutil.rmtree(batch_dir, ignore_errors=True)

    return {"status": "ok", "deleted": count}


@router.delete("/receipts")
def delete_staging_receipts(body: DeleteRequest):
    if not body.ids:
        return {
            "status": "error",
            "message": "No receipt IDs provided",
            "deleted_count": 0,
        }

    placeholders = ",".join("?" for _ in body.ids)
    sql = f"DELETE FROM staging_receipts WHERE id IN ({placeholders})"

    try:
        with get_db() as conn:
            cursor = conn.execute(sql, body.ids)
            deleted_count = cursor.rowcount if cursor.rowcount is not None else 0
    except Exception as e:
        return {
            "status": "error",
            "message": str(e),
            "deleted_count": 0,
        }

    return {
        "status": "success",
        "message": "Staging receipts deleted",
        "deleted_count": deleted_count,
    }