"""OCR queue endpoints: add files, watch progress, pause/resume, retry."""

from typing import Optional

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from database.connection import get_db
from services import ocr_queue
from services.receipt_service import bulk_import_csv
from services.upload_service import MAX_UPLOAD_PDF_BYTES, MAX_UPLOAD_ZIP_BYTES, read_upload_limited

router = APIRouter(prefix="/api/queue", tags=["queue"])


@router.get("")
def queue_status(batch_id: Optional[int] = Query(None), limit: int = Query(500, ge=1, le=5000)):
    with get_db() as conn:
        return ocr_queue.status(conn, batch_id, limit)


@router.post("/batches/{batch_id}")
async def enqueue(batch_id: int, files: list[UploadFile] = File(...)):
    """Add files to the queue and return at once; OCR happens in the background.

    Images, PDFs and ZIPs of them are queued. CSVs (already-extracted data)
    are imported straight away.
    """
    file_data = []
    for f in files:
        name = f.filename or "unknown"
        limit = MAX_UPLOAD_ZIP_BYTES if name.lower().endswith(".zip") else MAX_UPLOAD_PDF_BYTES
        file_data.append((name, await read_upload_limited(f, limit, name)))
    return await run_in_threadpool(_enqueue_all, batch_id, file_data)


def _enqueue_all(batch_id: int, file_data: list[tuple[str, bytes]]) -> dict:
    queued, errors, csv_rows = [], [], 0
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM batches WHERE id = ?", (batch_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Batch not found")
        for name, content in file_data:
            try:
                if name.lower().endswith(".csv"):
                    csv_rows += bulk_import_csv(conn, batch_id, content.decode("utf-8-sig"))
                else:
                    queued += ocr_queue.enqueue_file(conn, batch_id, name, content, "upload")
                conn.commit()
            except Exception as e:
                conn.rollback()
                errors.append(f"{name}: {e}")
    return {"batch_id": batch_id, "queued": len(queued), "job_ids": queued,
            "csv_receipts": csv_rows, "errors": errors}


@router.post("/pause")
def pause():
    ocr_queue.set_paused(True)
    return {"paused": True}


@router.post("/resume")
def resume():
    ocr_queue.set_paused(False)
    return {"paused": False}


class JobIds(BaseModel):
    ids: Optional[list[int]] = None


@router.post("/retry")
def retry(body: JobIds):
    """Retry the given failed/cancelled jobs, or all of them when no ids are given."""
    with get_db() as conn:
        return {"requeued": ocr_queue.retry(conn, body.ids)}


@router.post("/cancel")
def cancel(body: JobIds):
    with get_db() as conn:
        return {"cancelled": ocr_queue.cancel(conn, body.ids or [])}


@router.post("/clear")
def clear(batch_id: Optional[int] = Query(None)):
    with get_db() as conn:
        return {"cleared": ocr_queue.clear_finished(conn, batch_id)}
