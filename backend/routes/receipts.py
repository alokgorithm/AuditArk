"""Receipt CRUD + query + delete + status endpoints."""

import sys
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ValidationError

from config import DATA_DIR
from database.connection import get_db
from models.schemas import ReceiptUpdate, ReceiptResponse, QueryResult, EditRecord
from services.receipt_service import (
    update_receipt, get_receipt, get_receipt_edits,
    update_receipt_status, update_receipt_from_ocr,
    delete_receipt, delete_receipt_image, bulk_delete_receipts,
    insert_receipt, ReceiptLocked,
)
from services import auth_service, validation_service
from services.query_engine import query_receipts
from services.ocr_service import process_receipt_image

router = APIRouter(prefix="/api/receipts", tags=["receipts"])


@router.get("", response_model=QueryResult)
def list_receipts(
    vendor: Optional[str] = Query(None),
    month: Optional[int] = Query(None),
    year: Optional[int] = Query(None),
    hostel_no: Optional[int] = Query(None),
    batch_id: Optional[int] = Query(None),
    category: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
):
    with get_db() as conn:
        count, results = query_receipts(
            conn, vendor=vendor, month=month, year=year,
            hostel_no=hostel_no, batch_id=batch_id, category=category,
            date_from=date_from, date_to=date_to,
        )
        ctx = validation_service.build_context(conn)
        for r in results:
            r["issues"] = validation_service.validate(r, ctx)
        # One malformed row (bad date/number from an old import) used to fail
        # validation for the whole list, so the UI showed no receipts at all.
        # Validate row by row and drop only the bad ones.
        valid = []
        for r in results:
            try:
                valid.append(ReceiptResponse.model_validate(r))
            except ValidationError as e:
                print(f"Skipping malformed receipt id={r.get('id')}: {e}", file=sys.stderr)
        return {"count": len(valid), "receipts": valid}


@router.get("/{receipt_id}", response_model=ReceiptResponse)
def get_single_receipt(receipt_id: int):
    with get_db() as conn:
        receipt = get_receipt(conn, receipt_id)
        if not receipt:
            raise HTTPException(status_code=404, detail="Receipt not found")
        receipt["issues"] = validation_service.validate(receipt, validation_service.build_context(conn))
        return receipt


@router.put("/{receipt_id}", response_model=ReceiptResponse)
def update_single_receipt(receipt_id: int, updates: ReceiptUpdate):
    with get_db() as conn:
        try:
            updated = update_receipt(conn, receipt_id, updates.model_dump(exclude_none=True))
        except ReceiptLocked as e:
            raise HTTPException(status_code=423, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
        updated["issues"] = validation_service.validate(updated, validation_service.build_context(conn))
        return updated


@router.get("/{receipt_id}/edits", response_model=list[EditRecord])
def get_edits(receipt_id: int):
    with get_db() as conn:
        return get_receipt_edits(conn, receipt_id)


# --- Status ---

class StatusUpdate(BaseModel):
    status: str  # pending, processing, extracted, reviewed, locked


@router.patch("/{receipt_id}/status")
def patch_status(receipt_id: int, body: StatusUpdate, request: Request):
    with get_db() as conn:
        row = conn.execute("SELECT status FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Receipt not found")
        if body.status not in auth_service.STATUS_ROLES:
            raise HTTPException(status_code=400, detail=f"Unknown status: {body.status}")
        # Without logins everyone is effectively an admin.
        role = getattr(request.state, "role", "admin")
        if not auth_service.can_set_status(role, row["status"], body.status):
            raise HTTPException(
                status_code=403,
                detail=f"Your role ({role}) can't change a {row['status'] or 'new'} receipt to {body.status}.",
            )
        try:
            return update_receipt_status(conn, receipt_id, body.status)
        except PermissionError as e:
            raise HTTPException(status_code=403, detail=str(e))


class BulkStatusUpdate(BaseModel):
    ids: list[int]
    status: str


@router.post("/bulk-status")
def bulk_status(body: BulkStatusUpdate, request: Request):
    """Mark many receipts reviewed (or locked) at once, e.g. a whole batch."""
    role = getattr(request.state, "role", "admin")
    if body.status not in auth_service.STATUS_ROLES:
        raise HTTPException(status_code=400, detail=f"Unknown status: {body.status}")
    changed, skipped = 0, []
    with get_db() as conn:
        for rid in body.ids:
            row = conn.execute("SELECT status FROM receipts WHERE id = ?", (rid,)).fetchone()
            if not row or not auth_service.can_set_status(role, row["status"], body.status):
                skipped.append(rid)
                continue
            try:
                update_receipt_status(conn, rid, body.status)
            except PermissionError:
                skipped.append(rid)
                continue
            changed += 1
    return {"changed": changed, "skipped": skipped}


# --- Delete ---

@router.delete("/{receipt_id}")
def delete_single_receipt(receipt_id: int):
    with get_db() as conn:
        try:
            deleted = delete_receipt(conn, receipt_id)
        except ReceiptLocked as e:
            raise HTTPException(status_code=423, detail=str(e))
        if deleted:
            return {"deleted": True, "id": receipt_id}
        raise HTTPException(status_code=404, detail="Receipt not found")


@router.delete("/{receipt_id}/image")
def remove_image(receipt_id: int):
    with get_db() as conn:
        try:
            removed = delete_receipt_image(conn, receipt_id)
        except ReceiptLocked as e:
            raise HTTPException(status_code=423, detail=str(e))
        if removed:
            return {"image_removed": True, "id": receipt_id}
        raise HTTPException(status_code=404, detail="Receipt not found")


class BulkDeleteRequest(BaseModel):
    ids: list[int]


@router.post("/bulk-delete")
def bulk_delete(body: BulkDeleteRequest):
    with get_db() as conn:
        count = bulk_delete_receipts(conn, body.ids)
        return {"deleted": count}


@router.post("/retry-ocr")
def retry_failed_ocr():
    """Re-run OCR on all receipts that previously failed."""
    data_root = Path(DATA_DIR).resolve()
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, batch_id, image_path FROM receipts "
            "WHERE status = 'pending' AND remarks LIKE 'OCR failed:%'"
        ).fetchall()

        retried = 0
        errors = []
        for row in rows:
            rid, image_path = row["id"], row["image_path"]
            if not image_path:
                errors.append({"id": rid, "error": "No image path recorded"})
                continue

            abs_path = (data_root / image_path).resolve()
            if not abs_path.is_relative_to(data_root) or not abs_path.is_file():
                errors.append({"id": rid, "error": "Image file not found"})
                continue

            try:
                fields = process_receipt_image(str(abs_path))
                update_receipt_from_ocr(conn, rid, fields)
                conn.commit()  # keep each fixed receipt even if a later one fails
            except Exception as e:
                conn.rollback()
                errors.append({"id": rid, "error": str(e)})
                continue

            retried += 1

        return {"retried": retried, "errors": errors}
