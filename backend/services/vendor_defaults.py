"""Per-vendor default category and hostel.

New receipts from a vendor that has defaults get them filled in when OCR
(or the person entering it) left those fields blank.
"""

import sqlite3

from services import audit_service


def defaults_for(conn: sqlite3.Connection, normalized_vendor: str | None) -> dict:
    if not normalized_vendor:
        return {}
    row = conn.execute(
        "SELECT default_category, default_hostel_no FROM vendors WHERE normalized_name = ?",
        (normalized_vendor,),
    ).fetchone()
    if not row:
        return {}
    out = {}
    if row["default_category"]:
        out["category"] = row["default_category"]
    if row["default_hostel_no"] is not None:
        out["hostel_no"] = row["default_hostel_no"]
    return out


def fill_blanks(conn: sqlite3.Connection, normalized_vendor: str | None, data: dict) -> dict:
    """Return the defaults that were applied (only to empty fields)."""
    applied = {}
    for field, value in defaults_for(conn, normalized_vendor).items():
        if data.get(field) in (None, ""):
            data[field] = value
            applied[field] = value
    return applied


def suggest(conn: sqlite3.Connection, normalized_vendor: str) -> dict:
    """Most frequent category / hostel on this vendor's receipts, as suggestions."""
    cat = conn.execute(
        """SELECT category, COUNT(*) n FROM receipts
           WHERE normalized_vendor = ? AND category IS NOT NULL AND category != ''
           GROUP BY category ORDER BY n DESC LIMIT 1""",
        (normalized_vendor,),
    ).fetchone()
    hostel = conn.execute(
        """SELECT hostel_no, COUNT(*) n FROM receipts
           WHERE normalized_vendor = ? AND hostel_no IS NOT NULL
           GROUP BY hostel_no ORDER BY n DESC LIMIT 1""",
        (normalized_vendor,),
    ).fetchone()
    total = conn.execute(
        "SELECT COUNT(*) FROM receipts WHERE normalized_vendor = ?", (normalized_vendor,)
    ).fetchone()[0]
    return {
        "category": cat["category"] if cat else None,
        "category_share": round(cat["n"] / total, 2) if cat and total else 0,
        "hostel_no": hostel["hostel_no"] if hostel else None,
        "hostel_share": round(hostel["n"] / total, 2) if hostel and total else 0,
        "receipts": total,
    }


def apply_to_existing(conn: sqlite3.Connection, vendor_id: int) -> dict:
    v = conn.execute(
        "SELECT normalized_name, default_category, default_hostel_no FROM vendors WHERE id = ?",
        (vendor_id,),
    ).fetchone()
    if not v:
        raise ValueError("Vendor not found")
    updated = {"category": 0, "hostel_no": 0}
    if v["default_category"]:
        updated["category"] = conn.execute(
            """UPDATE receipts SET category = ?, updated_at = CURRENT_TIMESTAMP
               WHERE normalized_vendor = ? AND (category IS NULL OR category = '')
                 AND COALESCE(status, '') != 'locked'""",
            (v["default_category"], v["normalized_name"]),
        ).rowcount
    if v["default_hostel_no"] is not None:
        updated["hostel_no"] = conn.execute(
            """UPDATE receipts SET hostel_no = ?, updated_at = CURRENT_TIMESTAMP
               WHERE normalized_vendor = ? AND hostel_no IS NULL
                 AND COALESCE(status, '') != 'locked'""",
            (v["default_hostel_no"], v["normalized_name"]),
        ).rowcount
    if updated["category"] or updated["hostel_no"]:
        audit_service.log(conn, "apply_defaults", "vendor", vendor_id,
                          {"vendor": v["normalized_name"], **updated})
    return {"updated": updated}
