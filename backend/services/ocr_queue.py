"""Background OCR queue.

Uploads (and the watch folder) drop files here and return immediately; one
worker thread OCRs them in order. Each file is a row in `ocr_jobs`, so the UI
can show per-file progress, and the queue survives an app restart: a job
that was running when the app closed goes back to `queued`.

Job states:  queued -> running -> done | failed | duplicate
             queued -> cancelled          failed/cancelled -> queued (retry)
"""

import io
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path

from config import DATA_DIR, IMAGE_EXTENSIONS
from database.connection import get_connection, get_db
from services import audit_service, ocr_service
import json

from services.dates import month_first_for, normalize_date
from services.receipt_service import (
    EXTRA_FIELDS, check_duplicate, compute_image_hash, insert_receipt, receipt_data_from_ocr,
)
from services.settings_service import get_setting, set_setting
from services.upload_service import (
    MAX_ZIP_FILES, MAX_ZIP_TOTAL_BYTES, _read_zip_member_bounded, _validate_zip_member,
    safe_filename, save_image,
)

QUEUE_DIR = DATA_DIR / "queue"
QUEUEABLE = IMAGE_EXTENSIONS | {".pdf"}
FINISHED = ("done", "failed", "duplicate", "cancelled")

_wake = threading.Event()
_stop = threading.Event()
_paused = threading.Event()
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()
_current: dict | None = None


class QueueError(ValueError):
    pass


def _queue_dir() -> Path:
    QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    return QUEUE_DIR


# ── enqueue ────────────────────────────────────────────────────────────────

def enqueue_file(conn, batch_id: int, filename: str, content: bytes, source: str = "upload") -> list[int]:
    """Queue one uploaded file. ZIPs are expanded into one job per image."""
    ext = Path(filename).suffix.lower()
    if ext == ".zip":
        return _enqueue_zip(conn, batch_id, content, source)
    if ext not in QUEUEABLE:
        raise QueueError(f"Unsupported file type for OCR: {filename}")
    if not content:
        raise QueueError(f"{filename} is empty")
    name = safe_filename(filename)
    stored = _queue_dir() / f"{uuid.uuid4().hex}{ext}"
    stored.write_bytes(content)
    cur = conn.execute(
        "INSERT INTO ocr_jobs (batch_id, filename, file_path, source) VALUES (?, ?, ?, ?)",
        (batch_id, name, stored.relative_to(DATA_DIR).as_posix(), source),
    )
    _wake.set()
    return [cur.lastrowid]


def _enqueue_zip(conn, batch_id: int, zip_bytes: bytes, source: str) -> list[int]:
    ids: list[int] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_FILES:
            raise QueueError(f"ZIP contains too many entries (max {MAX_ZIP_FILES})")
        used = 0
        for info in infos:
            norm = _validate_zip_member(info)
            if norm is None or Path(norm).suffix.lower() not in QUEUEABLE:
                continue
            data = _read_zip_member_bounded(zf, info, MAX_ZIP_TOTAL_BYTES - used)
            used += len(data)
            ids += enqueue_file(conn, batch_id, Path(norm).name, data, source)
    return ids


# ── control ────────────────────────────────────────────────────────────────

def is_paused() -> bool:
    return _paused.is_set()


def set_paused(paused: bool) -> None:
    with get_db() as conn:
        set_setting(conn, "ocr_queue_paused", bool(paused))
    if paused:
        _paused.set()
    else:
        _paused.clear()
        _wake.set()


def retry(conn, job_ids: list[int] | None = None) -> int:
    sql = "UPDATE ocr_jobs SET status = 'queued', error = NULL, started_at = NULL, finished_at = NULL " \
          "WHERE status IN ('failed', 'cancelled')"
    params: list = []
    if job_ids is not None:
        sql += f" AND id IN ({','.join('?' * len(job_ids))})"
        params = list(job_ids)
    n = conn.execute(sql, params).rowcount
    if n:
        _wake.set()
    return n


def cancel(conn, job_ids: list[int]) -> int:
    if not job_ids:
        return 0
    return conn.execute(
        f"UPDATE ocr_jobs SET status = 'cancelled', finished_at = CURRENT_TIMESTAMP "
        f"WHERE status = 'queued' AND id IN ({','.join('?' * len(job_ids))})",
        job_ids,
    ).rowcount


def clear_finished(conn, batch_id: int | None = None) -> int:
    """Forget finished jobs (failed ones stay until retried or cancelled)."""
    where = "status IN ('done', 'duplicate', 'cancelled')"
    params: list = []
    if batch_id is not None:
        where += " AND batch_id = ?"
        params.append(batch_id)
    rows = conn.execute(f"SELECT file_path FROM ocr_jobs WHERE {where}", params).fetchall()
    for r in rows:
        _remove_staged(r["file_path"])
    return conn.execute(f"DELETE FROM ocr_jobs WHERE {where}", params).rowcount


def status(conn, batch_id: int | None = None, limit: int = 500) -> dict:
    where, params = "", []
    if batch_id is not None:
        where, params = "WHERE batch_id = ?", [batch_id]
    counts = {s: 0 for s in ("queued", "running", *FINISHED)}
    for r in conn.execute(f"SELECT status, COUNT(*) n FROM ocr_jobs {where} GROUP BY status", params):
        counts[r["status"]] = r["n"]
    jobs = [dict(r) for r in conn.execute(
        f"""SELECT j.*, b.name AS batch_name FROM ocr_jobs j LEFT JOIN batches b ON b.id = j.batch_id
            {where.replace('batch_id', 'j.batch_id')}
            ORDER BY CASE j.status WHEN 'running' THEN 0 WHEN 'failed' THEN 1 WHEN 'queued' THEN 2 ELSE 3 END,
                     j.id DESC LIMIT ?""",
        [*params, limit],
    )]
    avg = conn.execute(
        """SELECT AVG((julianday(finished_at) - julianday(started_at)) * 86400)
           FROM (SELECT started_at, finished_at FROM ocr_jobs
                 WHERE status = 'done' AND started_at IS NOT NULL ORDER BY id DESC LIMIT 20)"""
    ).fetchone()[0]
    return {
        "paused": is_paused(),
        "counts": counts,
        "jobs": jobs,
        "avg_seconds": round(avg, 1) if avg else None,
        "worker_alive": bool(_worker and _worker.is_alive()),
    }


# ── worker ─────────────────────────────────────────────────────────────────

def start_worker() -> None:
    global _worker
    with _worker_lock:
        if _worker and _worker.is_alive():
            return
        _stop.clear()
        conn = get_connection()
        try:
            # Jobs that were mid-OCR when the app closed: run them again.
            conn.execute("UPDATE ocr_jobs SET status = 'queued', started_at = NULL WHERE status = 'running'")
            paused = bool(get_setting(conn, "ocr_queue_paused"))
            conn.commit()
        finally:
            conn.close()
        if paused:
            _paused.set()
        else:
            _paused.clear()
        _worker = threading.Thread(target=_run, name="ocr-queue", daemon=True)
        _worker.start()
        _wake.set()


def stop_worker() -> None:
    _stop.set()
    _wake.set()


def _claim_next() -> dict | None:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM ocr_jobs WHERE status = 'queued' ORDER BY id LIMIT 1"
        ).fetchone()
        if not row:
            conn.commit()
            return None
        conn.execute(
            "UPDATE ocr_jobs SET status = 'running', started_at = CURRENT_TIMESTAMP, "
            "attempts = attempts + 1 WHERE id = ?",
            (row["id"],),
        )
        conn.commit()
        return dict(row)
    finally:
        conn.close()


def _run() -> None:
    global _current
    while not _stop.is_set():
        if _paused.is_set():
            _wake.wait(timeout=5)
            _wake.clear()
            continue
        job = _claim_next()
        if job is None:
            _wake.wait(timeout=10)
            _wake.clear()
            continue
        _current = job
        try:
            process_job(job)
        except Exception as e:  # keep the worker alive whatever happens
            print(f"OCR queue: job {job['id']} crashed: {e}", file=sys.stderr)
            _finish(job["id"], "failed", error=str(e))
        finally:
            _current = None


def _finish(job_id: int, state: str, error: str | None = None, receipt_id: int | None = None) -> None:
    with get_db() as conn:
        conn.execute(
            "UPDATE ocr_jobs SET status = ?, error = ?, receipt_id = ?, finished_at = CURRENT_TIMESTAMP "
            "WHERE id = ?",
            (state, error, receipt_id, job_id),
        )


def _remove_staged(rel_path: str | None) -> None:
    if not rel_path:
        return
    path = (DATA_DIR / rel_path).resolve()
    if path.is_file() and _queue_dir().resolve() in path.parents:
        path.unlink(missing_ok=True)


def process_job(job: dict) -> None:
    """OCR one queued file into a receipt. Runs on the worker thread."""
    staged = DATA_DIR / job["file_path"]
    if not staged.is_file():
        _finish(job["id"], "failed", error="The queued file is missing.")
        return
    batch_id = job["batch_id"]
    content = staged.read_bytes()

    # Who queued it is unknown on this thread; attribute to the queue.
    audit_service.current_user.set(f"ocr-queue ({job['source']})")

    if Path(job["filename"]).suffix.lower() == ".pdf":
        fields, png, _src = ocr_service.process_receipt_pdf(content)
        image_bytes, store_name = png, f"{Path(job['filename']).stem}.png"
    else:
        fields, image_bytes, store_name = None, content, job["filename"]

    img_hash = compute_image_hash(image_bytes)
    with get_db() as conn:
        if batch_id is not None and not conn.execute(
                "SELECT 1 FROM batches WHERE id = ?", (batch_id,)).fetchone():
            raise QueueError("The batch for this file was deleted.")
        existing = check_duplicate(conn, img_hash)
        draft_dup = None if existing else conn.execute(
            "SELECT id, batch_id FROM staging_receipts WHERE image_hash = ? LIMIT 1", (img_hash,)).fetchone()
    if existing:
        _finish(job["id"], "duplicate",
                error=f"Same image as receipt #{existing['id']}", receipt_id=existing["id"])
        _remove_staged(job["file_path"])
        return
    if draft_dup:
        _finish(job["id"], "duplicate",
                error=f"Same image is already a draft in batch #{draft_dup['batch_id']}")
        _remove_staged(job["file_path"])
        return

    if batch_id is not None:
        _ocr_to_draft(job, batch_id, fields, image_bytes, store_name, img_hash)
        return

    abs_path = save_image(batch_id, store_name, image_bytes)
    try:
        if fields is None:
            fields = ocr_service.process_receipt_image(str(abs_path))
    except Exception as e:
        abs_path.unlink(missing_ok=True)
        _finish(job["id"], "failed", error=f"OCR failed: {e}")
        return

    payload = receipt_data_from_ocr(fields)
    payload.update({
        "batch_id": batch_id,
        "image_path": f"images/{batch_id}/{abs_path.name}",
        "image_hash": img_hash,
        "status": "extracted",
    })
    with get_db() as conn:
        receipt_id = insert_receipt(conn, payload)
        conn.execute(
            "UPDATE ocr_jobs SET status = 'done', error = NULL, receipt_id = ?, "
            "finished_at = CURRENT_TIMESTAMP WHERE id = ?",
            (receipt_id, job["id"]),
        )
    _remove_staged(job["file_path"])


def _ocr_to_draft(job: dict, batch_id: int, fields, image_bytes: bytes, store_name: str,
                  img_hash: str) -> None:
    """Read a batch's file into a draft (staging_receipts), not the ledger.

    Drafts can be checked, edited and exported, then pushed to the database or
    thrown away. The staging screen picks up drafts with status 'new'.
    """
    batch_dir = DATA_DIR / "staging" / str(batch_id)
    batch_dir.mkdir(parents=True, exist_ok=True)
    try:
        name = safe_filename(store_name)
    except ValueError:
        name = f"file{Path(store_name).suffix}"
    dest = batch_dir / f"q{job['id']}_{name}"
    dest.write_bytes(image_bytes)
    try:
        if fields is None:
            fields = ocr_service.process_receipt_image(str(dest))
    except Exception as e:
        dest.unlink(missing_ok=True)
        _finish(job["id"], "failed", error=f"OCR failed: {e}")
        return

    p = receipt_data_from_ocr(fields)
    mf = month_first_for(p.get("currency"))
    extra = {f: p[f] for f in EXTRA_FIELDS if p.get(f) not in (None, "")}
    fc = p.get("field_confidence")
    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO staging_receipts
               (batch_id, vendor, date, invoice_no, amount, tax, total, hostel_no,
                account_no, ifsc, remarks, status, image_path, gstin, pan, currency,
                payment_method, due_date, discount, po_number, place_of_supply,
                extra_fields, confidence, field_confidence, ocr_text, image_hash)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 'new', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (batch_id, p.get("vendor") or "", normalize_date(p.get("date"), mf), p.get("invoice_no") or "",
             _num(p.get("amount")), _num(p.get("tax")), _num(p.get("total")), p.get("hostel_no"),
             p.get("account_no") or "", p.get("ifsc") or "",
             f"staging/{batch_id}/{dest.name}", p.get("gstin"), p.get("pan"), p.get("currency"),
             p.get("payment_method"), normalize_date(p.get("due_date"), mf) or None, _num(p.get("discount")),
             p.get("po_number"), p.get("place_of_supply"), json.dumps(extra) if extra else None,
             _num(p.get("confidence")), json.dumps(fc) if isinstance(fc, dict) and fc else None,
             p.get("ocr_text"), img_hash),
        )
        conn.execute(
            "UPDATE ocr_jobs SET status = 'done', error = NULL, draft_id = ?, "
            "finished_at = CURRENT_TIMESTAMP WHERE id = ?",
            (cur.lastrowid, job["id"]),
        )
    _remove_staged(job["file_path"])


def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def wait_idle(timeout: float = 30.0) -> bool:
    """Test helper: block until nothing is queued or running."""
    end = time.time() + timeout
    while time.time() < end:
        conn = get_connection()
        try:
            busy = conn.execute(
                "SELECT COUNT(*) FROM ocr_jobs WHERE status IN ('queued', 'running')"
            ).fetchone()[0]
        finally:
            conn.close()
        if not busy:
            return True
        _wake.set()
        time.sleep(0.05)
    return False
