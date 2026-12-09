"""Dynamic multi-filter query builder for receipts."""

import sqlite3


def query_receipts(
    conn: sqlite3.Connection,
    vendor: str | None = None,
    month: int | None = None,
    year: int | None = None,
    hostel_no: int | None = None,
    batch_id: int | None = None,
    category: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> tuple[int, list[dict]]:
    """Query receipts with dynamic filters. Returns (count, results)."""
    conditions = []
    params = []

    if vendor:
        conditions.append("normalized_vendor = ?")
        params.append(vendor)
    if month is not None:
        conditions.append("CAST(strftime('%m', date) AS INTEGER) = ?")
        params.append(month)
    if year is not None:
        conditions.append("CAST(strftime('%Y', date) AS INTEGER) = ?")
        params.append(year)
    if hostel_no is not None:
        conditions.append("hostel_no = ?")
        params.append(hostel_no)
    if batch_id is not None:
        conditions.append("batch_id = ?")
        params.append(batch_id)
    if category:
        conditions.append("category = ?")
        params.append(category)
    if date_from:
        conditions.append("date >= ?")
        params.append(date_from)
    if date_to:
        conditions.append("date <= ?")
        params.append(date_to)

    where_clause = " AND ".join(conditions) if conditions else "1=1"
    sql = f"SELECT * FROM receipts WHERE {where_clause} ORDER BY date ASC"

    import json
    rows = conn.execute(sql, params).fetchall()
    results = []
    for r in rows:
        res = dict(r)
        if res.get("field_confidence"):
            try:
                res["field_confidence"] = json.loads(res["field_confidence"])
            except (ValueError, TypeError):
                res["field_confidence"] = None
        res.pop("ocr_text", None)  # large; fetched on the detail view / search only
        extra_dict = {}
        if res.get("extra_fields"):
            try:
                extra_dict = json.loads(res["extra_fields"])
            except Exception:
                pass
        # Unpack the 11 extra fields flatly with safe type conversions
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

        results.append(res)
    return len(results), results
