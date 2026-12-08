"""Full-text search across receipts, including the raw OCR text (SQLite FTS5)."""

import re

from fastapi import APIRouter, Query

from database.connection import get_db

router = APIRouter(prefix="/api/search", tags=["search"])

_TOKEN = re.compile(r"[\w@.\-/]+", re.UNICODE)


def fts_query(text: str) -> str:
    """Turn what a person typed into a safe FTS5 query.

    Every word must appear (AND); each is matched as a prefix, so "shar"
    finds "Sharma". Quoting each token stops FTS syntax (NEAR, -, :, *) in
    the input from being interpreted.
    """
    tokens = [t.replace('"', "") for t in _TOKEN.findall(text or "")]
    return " ".join(f'"{t}"*' for t in tokens if t)


@router.get("")
def search(q: str = Query(..., min_length=1, max_length=200), limit: int = Query(50, ge=1, le=500)):
    match = fts_query(q)
    if not match:
        return {"query": q, "count": 0, "results": []}
    with get_db() as conn:
        rows = conn.execute(
            """SELECT r.id, r.batch_id, r.vendor, r.normalized_vendor, r.date, r.invoice_no,
                      r.total, r.category, r.hostel_no, r.status, r.image_path,
                      snippet(receipts_fts, -1, '[[', ']]', ' … ', 12) AS snippet,
                      bm25(receipts_fts, 4.0, 3.0, 1.0, 1.0, 2.0, 0.5) AS score
               FROM receipts_fts JOIN receipts r ON r.id = receipts_fts.rowid
               WHERE receipts_fts MATCH ?
               ORDER BY score LIMIT ?""",
            (match, limit),
        ).fetchall()
    return {"query": q, "count": len(rows), "results": [dict(r) for r in rows]}
