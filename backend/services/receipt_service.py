"""Receipt CRUD with audit logging, vendor normalization, status tracking."""

import csv
import hashlib
import io
import json
import re
import sqlite3
from datetime import datetime

from services.dates import month_first_for, normalize_date

from services.vendor_service import normalize_vendor
from services import audit_service, vendor_defaults


class ReceiptLocked(ValueError):
    """Raised when changing a receipt an auditor has locked."""


def _ensure_unlocked(row) -> None:
    if row is not None and (row["status"] or "") == "locked":
        raise ReceiptLocked(f"Receipt {row['id']} is locked. An auditor or admin must unlock it first.")


def _json_or_none(value) -> str | None:
    if value in (None, "", {}):
        return None
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True)


def _parse_json_dict(value) -> dict | None:
    if not value:
        return None
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else None
    except (ValueError, TypeError):
        return None


EDITABLE_FIELDS = {
    "vendor", "date", "invoice_no", "amount", "tax", "total",
    "category", "hostel_no", "account_no", "ifsc", "remarks",
    "gstin", "pan", "currency", "payment_method", "due_date",
    "discount", "po_number", "place_of_supply",
}

EXTRA_FIELDS = {
    "amount_paid", "amount_remaining", "shipping_amount", "order_number",
    "waybill_number", "phone", "email", "customer_name", "billing_address",
    "shipping_address", "items_count"
}


def _parse_ocr_date(raw_date: str | None, currency: str | None = None) -> str | None:
    """YYYY-MM-DD, or None when OCR's text isn't a date we can be sure of
    (the raw text stays in ocr_text, and Review flags the missing date)."""
    return normalize_date(raw_date, month_first_for(currency)) or None


def _safe_float(val) -> float | None:
    if val is None or val == "":
        return None
    try:
        return round(float(str(val).replace(",", "")), 2)
    except (ValueError, TypeError):
        return None


def compute_image_hash(content: bytes) -> str:
    """SHA256 hash of image content for duplicate detection."""
    return hashlib.sha256(content).hexdigest()


def check_duplicate(conn: sqlite3.Connection, image_hash: str) -> dict | None:
    """Check if an image with this hash already exists. Returns the receipt if found."""
    row = conn.execute(
        "SELECT id, batch_id, vendor, image_path FROM receipts WHERE image_hash = ? LIMIT 1",
        (image_hash,),
    ).fetchone()
    return dict(row) if row else None


def _build_extra_fields_json(data: dict) -> str | None:
    extra_fields = data.get("extra_fields")
    extra_data = {}
    if extra_fields:
        if isinstance(extra_fields, str):
            try:
                extra_data = json.loads(extra_fields)
            except Exception:
                pass
        elif isinstance(extra_fields, dict):
            extra_data = dict(extra_fields)

    for f in EXTRA_FIELDS:
        if f in data and data[f] is not None:
            extra_data[f] = data[f]

    return json.dumps(extra_data) if extra_data else None


def receipt_data_from_ocr(fields: dict) -> dict:
    """Convert raw ocr_service fields into receipt column + extra_fields dict."""
    hostel_no = None
    if fields.get("hostel_number"):
        try:
            hostel_no = int(fields["hostel_number"])
        except (ValueError, TypeError):
            pass

    payload = {
        "vendor": fields.get("vendor_name"),
        "date": fields.get("date"),
        "invoice_no": fields.get("invoice_number"),
        "amount": fields.get("sub_total"),
        "tax": fields.get("total_tax"),
        "total": fields.get("grand_total"),
        "category": fields.get("category"),
        "hostel_no": hostel_no,
        "account_no": fields.get("account_number"),
        "ifsc": fields.get("ifsc_code"),
        "confidence": fields.get("confidence"),
        "gstin": fields.get("gstin"),
        "pan": fields.get("pan"),
        "currency": fields.get("currency"),
        "payment_method": fields.get("payment_method"),
        "due_date": fields.get("due_date"),
        "discount": fields.get("discount"),
        "po_number": fields.get("po_number"),
        "place_of_supply": fields.get("place_of_supply"),
        "field_confidence": fields.get("field_confidence"),
        "ocr_text": fields.get("ocr_text"),
    }
    for f in EXTRA_FIELDS:
        if f in fields and fields[f] is not None:
            payload[f] = fields[f]
    return payload


def insert_receipt(conn: sqlite3.Connection, data: dict) -> int:
    """Insert a single receipt and run vendor normalization. Returns receipt id."""
    normalized = normalize_vendor(conn, data.get("vendor"))
    status = data.get("status", "extracted")
    extra_fields_json = _build_extra_fields_json(data)
    data = dict(data)
    defaults_applied = vendor_defaults.fill_blanks(conn, normalized, data)

    conn.execute(
        """INSERT INTO receipts
           (batch_id, vendor, normalized_vendor, date, invoice_no,
            amount, tax, total, category, hostel_no, account_no, ifsc,
            remarks, confidence, image_path, image_hash, status,
            gstin, pan, currency, payment_method, due_date,
            discount, po_number, place_of_supply, extra_fields,
            field_confidence, ocr_text)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                   ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            data["batch_id"],
            data.get("vendor"),
            normalized,
            _parse_ocr_date(data.get("date"), data.get("currency")),
            data.get("invoice_no"),
            _safe_float(data.get("amount")),
            _safe_float(data.get("tax")),
            _safe_float(data.get("total")),
            data.get("category"),
            data.get("hostel_no"),
            data.get("account_no"),
            data.get("ifsc"),
            data.get("remarks"),
            _safe_float(data.get("confidence")),
            data.get("image_path"),
            data.get("image_hash"),
            status,
            data.get("gstin"),
            data.get("pan"),
            data.get("currency"),
            data.get("payment_method"),
            _parse_ocr_date(data.get("due_date"), data.get("currency")),
            _safe_float(data.get("discount")),
            data.get("po_number"),
            data.get("place_of_supply"),
            extra_fields_json,
            _json_or_none(data.get("field_confidence")),
            data.get("ocr_text") or None,
        ),
    )
    receipt_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    audit_service.log(conn, "create", "receipt", receipt_id, {
        "batch_id": data.get("batch_id"),
        "vendor": data.get("vendor"),
        "invoice_no": data.get("invoice_no"),
        "total": _safe_float(data.get("total")),
        "status": status,
        **({"vendor_defaults": defaults_applied} if defaults_applied else {}),
    })

    conn.execute(
        "UPDATE batches SET receipt_count = receipt_count + 1 WHERE id = ?",
        (data["batch_id"],),
    )
    return receipt_id


def update_receipt(conn: sqlite3.Connection, receipt_id: int, updates: dict) -> dict:
    """Update receipt fields, log diffs to receipt_edits. Returns the updated receipt."""
    current = conn.execute("SELECT * FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
    if not current:
        raise ValueError(f"Receipt {receipt_id} not found")
    _ensure_unlocked(current)

    vendor_changed = False
    changes: dict[str, list] = {}
    extra_fields_updated = False
    
    # Load current extra fields
    extra_fields_dict = {}
    if current["extra_fields"]:
        try:
            extra_fields_dict = json.loads(current["extra_fields"])
        except Exception:
            pass

    for field, new_value in updates.items():
        if field not in EDITABLE_FIELDS and field not in EXTRA_FIELDS:
            continue

        if field in EXTRA_FIELDS:
            old_value = extra_fields_dict.get(field)
            old_str = str(old_value) if old_value is not None else None
            new_str = str(new_value) if new_value is not None else None

            if old_str == new_str:
                continue

            conn.execute(
                """INSERT INTO receipt_edits (receipt_id, batch_id, field_name, old_value, new_value)
                   VALUES (?, ?, ?, ?, ?)""",
                (receipt_id, current["batch_id"], field, old_str, new_str),
            )
            changes[field] = [old_str, new_str]

            extra_fields_dict[field] = new_value
            extra_fields_updated = True
            continue

        old_value = current[field]

        if field in ("amount", "tax", "total"):
            new_value = _safe_float(new_value)
        elif field == "hostel_no" and new_value is not None:
            new_value = int(new_value)
        elif field == "date":
            # Typed by a person: keep their text if it isn't a date, so Review flags it.
            new_value = (_parse_ocr_date(str(new_value), updates.get("currency") or current["currency"])
                         or str(new_value)) if new_value else None

        old_str = str(old_value) if old_value is not None else None
        new_str = str(new_value) if new_value is not None else None

        if old_str == new_str:
            continue

        conn.execute(
            """INSERT INTO receipt_edits (receipt_id, batch_id, field_name, old_value, new_value)
               VALUES (?, ?, ?, ?, ?)""",
            (receipt_id, current["batch_id"], field, old_str, new_str),
        )
        changes[field] = [old_str, new_str]

        conn.execute(
            f"UPDATE receipts SET {field} = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (new_value, receipt_id),
        )

        if field == "vendor":
            vendor_changed = True

    if extra_fields_updated:
        conn.execute(
            "UPDATE receipts SET extra_fields = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (json.dumps(extra_fields_dict), receipt_id),
        )

    if changes:
        audit_service.log(conn, "edit", "receipt", receipt_id, {"changes": changes})

    if vendor_changed:
        updated = conn.execute("SELECT vendor FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
        normalized = normalize_vendor(conn, updated["vendor"])
        conn.execute(
            "UPDATE receipts SET normalized_vendor = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (normalized, receipt_id),
        )

    return get_receipt(conn, receipt_id)


def update_receipt_from_ocr(conn: sqlite3.Connection, receipt_id: int, ocr_fields: dict) -> None:
    """Populate all extracted OCR fields, normalized_vendor, confidence, and extra_fields on retry."""
    current = conn.execute("SELECT id, status FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
    _ensure_unlocked(current)
    data = receipt_data_from_ocr(ocr_fields)
    normalized = normalize_vendor(conn, data.get("vendor"))
    extra_fields_json = _build_extra_fields_json(data)
    vendor_defaults.fill_blanks(conn, normalized, data)
    conn.execute(
        """UPDATE receipts SET
            vendor = ?, normalized_vendor = ?, date = ?, invoice_no = ?,
            amount = ?, tax = ?, total = ?, category = ?,
            hostel_no = ?, account_no = ?, ifsc = ?,
            confidence = ?, gstin = ?, pan = ?, currency = ?,
            payment_method = ?, due_date = ?, discount = ?,
            po_number = ?, place_of_supply = ?, extra_fields = ?,
            field_confidence = ?, ocr_text = ?,
            status = 'extracted', remarks = NULL,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?""",
        (
            data.get("vendor"),
            normalized,
            _parse_ocr_date(data.get("date"), data.get("currency")),
            data.get("invoice_no"),
            _safe_float(data.get("amount")),
            _safe_float(data.get("tax")),
            _safe_float(data.get("total")),
            data.get("category"),
            data.get("hostel_no"),
            data.get("account_no"),
            data.get("ifsc"),
            _safe_float(data.get("confidence")),
            data.get("gstin"),
            data.get("pan"),
            data.get("currency"),
            data.get("payment_method"),
            _parse_ocr_date(data.get("due_date"), data.get("currency")),
            _safe_float(data.get("discount")),
            data.get("po_number"),
            data.get("place_of_supply"),
            extra_fields_json,
            _json_or_none(data.get("field_confidence")),
            data.get("ocr_text") or None,
            receipt_id,
        ),
    )
    audit_service.log(conn, "ocr", "receipt", receipt_id,
                      {"vendor": data.get("vendor"), "total": _safe_float(data.get("total"))})


def update_receipt_status(conn: sqlite3.Connection, receipt_id: int, status: str) -> dict:
    """Update receipt status (pending/processing/extracted/reviewed/locked).

    Who may set which status is checked by the route (auth_service.can_set_status).
    """
    from services import finance_service

    before = conn.execute("SELECT status FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
    if not before:
        raise ValueError(f"Receipt {receipt_id} not found")
    # Month close and the two-person rule (raises PermissionError).
    finance_service.check_status_change(conn, receipt_id, status)
    conn.execute(
        "UPDATE receipts SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (status, receipt_id),
    )
    if status == "reviewed" and before["status"] != "reviewed":
        conn.execute("UPDATE receipts SET reviewed_by = ? WHERE id = ?",
                     (audit_service.current_user.get(), receipt_id))
    if before["status"] != status:
        action = {"locked": "lock", "reviewed": "review"}.get(status, "status")
        if before["status"] == "locked":
            action = "unlock"
        audit_service.log(conn, action, "receipt", receipt_id,
                          {"from": before["status"], "to": status})
    return get_receipt(conn, receipt_id)


def delete_receipt(conn: sqlite3.Connection, receipt_id: int) -> bool:
    """Delete a receipt and its edit history. Returns True if deleted."""
    row = conn.execute(
        "SELECT id, batch_id, status, vendor, invoice_no, total, date FROM receipts WHERE id = ?",
        (receipt_id,),
    ).fetchone()
    if not row:
        return False
    _ensure_unlocked(row)
    # The edit history goes with the receipt, but the audit log keeps a
    # record of both the receipt and its deletion.
    audit_service.log(conn, "delete", "receipt", receipt_id, {
        "vendor": row["vendor"], "invoice_no": row["invoice_no"],
        "total": row["total"], "date": row["date"], "batch_id": row["batch_id"],
    })
    conn.execute("DELETE FROM receipt_edits WHERE receipt_id = ?", (receipt_id,))
    conn.execute("DELETE FROM receipts WHERE id = ?", (receipt_id,))
    conn.execute("UPDATE batches SET receipt_count = MAX(receipt_count - 1, 0) WHERE id = ?", (row["batch_id"],))
    return True


def delete_receipt_image(conn: sqlite3.Connection, receipt_id: int) -> bool:
    """Remove image reference from receipt (keeps receipt data)."""
    row = conn.execute("SELECT id, status, image_path FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
    if not row:
        return False
    _ensure_unlocked(row)
    audit_service.log(conn, "remove_image", "receipt", receipt_id, {"image_path": row["image_path"]})
    conn.execute(
        "UPDATE receipts SET image_path = NULL, image_hash = NULL, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (receipt_id,),
    )
    return True


def bulk_delete_receipts(conn: sqlite3.Connection, receipt_ids: list[int]) -> int:
    """Delete multiple receipts. Returns count deleted."""
    count = 0
    for rid in receipt_ids:
        try:
            if delete_receipt(conn, rid):
                count += 1
        except ReceiptLocked:
            continue  # locked receipts are skipped, not deleted
    return count


def get_receipt(conn: sqlite3.Connection, receipt_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
    if not row:
        return None
    res = dict(row)
    res["field_confidence"] = _parse_json_dict(res.get("field_confidence"))
    extra_dict = {}
    if res.get("extra_fields"):
        try:
            extra_dict = json.loads(res["extra_fields"])
        except Exception:
            pass
    for f in ["order_number", "waybill_number", "phone", "email", "customer_name", "billing_address", "shipping_address"]:
        res[f] = extra_dict.get(f) or ""
        
    for f in ["amount_paid", "amount_remaining", "shipping_amount"]:
        val = extra_dict.get(f)
        if val is None or val == "":
            res[f] = None
        else:
            try:
                res[f] = float(str(val).replace(",", ""))
            except (ValueError, TypeError):
                res[f] = None
                
    val = extra_dict.get("items_count")
    if val is None or val == "":
        res["items_count"] = None
    else:
        try:
            res["items_count"] = int(val)
        except (ValueError, TypeError):
            res["items_count"] = None
    return res


def get_receipt_edits(conn: sqlite3.Connection, receipt_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM receipt_edits WHERE receipt_id = ? ORDER BY edited_at DESC",
        (receipt_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def bulk_import_csv(conn: sqlite3.Connection, batch_id: int, csv_content: str) -> int:
    reader = csv.DictReader(io.StringIO(csv_content))
    count = 0
    for row in reader:
        data = {
            "batch_id": batch_id,
            "vendor": row.get("vendor_name"),
            "date": row.get("date"),
            "invoice_no": row.get("invoice_number"),
            "amount": row.get("sub_total"),
            "tax": row.get("total_tax"),
            "total": row.get("grand_total"),
            "hostel_no": int(row["hostel_number"]) if row.get("hostel_number") else None,
            "account_no": row.get("account_number"),
            "ifsc": row.get("ifsc_code"),
            "image_path": row.get("filename"),
            "status": "extracted",
        }
        insert_receipt(conn, data)
        count += 1
    return count
