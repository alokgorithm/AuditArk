"""Money view of the ledger: totals per currency, GST credit, payables, month close,
and the two-person rule for large bills.

Amounts in other currencies are converted to rupees with the rates saved in
settings ("finance"), so totals never add dollars to rupees.
"""

import re
import sqlite3
from datetime import date, datetime

from services import accounting_export, audit_service, auth_service
from services.settings_service import get_setting, set_setting

DEFAULTS = {
    # Rupees per unit. Edit in Settings → Money; used only for totals and limits.
    "rates": {"INR": 1.0, "USD": 84.0, "EUR": 90.0, "GBP": 106.0, "AED": 22.9, "SGD": 62.0,
              "AUD": 55.0, "CAD": 61.0, "JPY": 0.56},
    # Bills above this (in ₹) need a second person to lock them. 0 = off.
    "approval_limit": 50000.0,
    "closed_months": [],
}

GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class SecondPersonRequired(PermissionError):
    pass


class MonthClosed(PermissionError):
    pass


# ── settings ───────────────────────────────────────────────────────────────

def settings(conn: sqlite3.Connection) -> dict:
    saved = get_setting(conn, "finance") or {}
    out = {**DEFAULTS, **saved}
    out["rates"] = {**DEFAULTS["rates"], **(saved.get("rates") or {}), "INR": 1.0}
    return out


def save_settings(conn: sqlite3.Connection, rates: dict | None = None, approval_limit: float | None = None) -> dict:
    cur = settings(conn)
    if rates is not None:
        clean = {}
        for code, v in rates.items():
            code = str(code).strip().upper()
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if re.fullmatch(r"[A-Z]{3}", code) and v > 0:
                clean[code] = v
        cur["rates"] = {**clean, "INR": 1.0}
    if approval_limit is not None:
        cur["approval_limit"] = max(0.0, float(approval_limit))
    set_setting(conn, "finance", cur)
    audit_service.log(conn, "settings", "finance", None,
                      {"rates": cur["rates"], "approval_limit": cur["approval_limit"]})
    return cur


def inr_sql(conn: sqlite3.Connection, col: str = "total", cur: str = "currency") -> str:
    """SQL for a column's rupee value; bills in a currency with no rate count as 0."""
    rates = settings(conn)["rates"]
    whens = " ".join(f"WHEN '{c}' THEN {float(r)!r}" for c, r in rates.items() if re.fullmatch(r"[A-Z]{3}", c))
    return f"({col} * CASE UPPER(COALESCE(NULLIF(TRIM({cur}), ''), 'INR')) {whens} ELSE 0 END)"


def to_inr(amount, currency, rates: dict) -> float | None:
    """Rupee value, or None when the currency has no saved rate."""
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return None
    rate = rates.get((currency or "INR").strip().upper() or "INR")
    return round(amount * rate, 2) if rate else None


# ── two-person rule ────────────────────────────────────────────────────────

def check_status_change(conn: sqlite3.Connection, receipt_id: int, target: str) -> None:
    """Raise if this change breaks the month-close or two-person rule.

    Locking a bill above the approval limit needs someone other than the
    person who marked it reviewed. Only applies when people sign in.
    """
    row = conn.execute("SELECT status, total, currency, date, reviewed_by FROM receipts WHERE id = ?",
                       (receipt_id,)).fetchone()
    if not row:
        return
    cfg = settings(conn)
    if row["status"] == "locked" and target != "locked" and (row["date"] or "")[:7] in cfg["closed_months"]:
        raise MonthClosed(f"{(row['date'] or '')[:7]} is closed. Reopen the month in Dashboard to unlock this bill.")
    if target != "locked" or not auth_service.login_required():
        return
    limit = cfg["approval_limit"] or 0
    inr = to_inr(row["total"], row["currency"], cfg["rates"])
    if not limit or inr is None or inr <= limit:
        return
    me = audit_service.current_user.get()
    if not row["reviewed_by"]:
        raise SecondPersonRequired(
            f"This bill is over ₹{limit:,.0f}: someone must mark it reviewed before it can be locked.")
    if me and row["reviewed_by"] == me:
        raise SecondPersonRequired(
            f"This bill is over ₹{limit:,.0f}: a second person must lock it — you reviewed it.")


# ── payments ───────────────────────────────────────────────────────────────

def set_paid(conn: sqlite3.Connection, receipt_id: int, paid: bool, paid_on: str | None = None) -> dict:
    row = conn.execute("SELECT id, paid_at FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
    if not row:
        raise ValueError(f"Receipt {receipt_id} not found")
    value = (paid_on or date.today().isoformat()) if paid else None
    conn.execute("UPDATE receipts SET paid_at = ? WHERE id = ?", (value, receipt_id))
    if (row["paid_at"] or None) != value:
        audit_service.log(conn, "paid" if paid else "unpaid", "receipt", receipt_id, {"paid_at": value})
    return {"id": receipt_id, "paid_at": value}


# ── month close ────────────────────────────────────────────────────────────

def close_month(conn: sqlite3.Connection, month: str, force: bool = False) -> dict:
    """Lock every reviewed bill dated in `month` and mark the month closed.

    Refuses while bills are unreviewed, unless forced (they are then listed
    and stay open). Big bills the two-person rule blocks are listed too.
    """
    from services.receipt_service import update_receipt_status

    if not MONTH_RE.match(month or ""):
        raise ValueError("Month must look like 2026-11")
    rows = conn.execute("SELECT id, status FROM receipts WHERE substr(date, 1, 7) = ?", (month,)).fetchall()
    unreviewed = [r["id"] for r in rows if r["status"] not in ("reviewed", "locked")]
    if unreviewed and not force:
        return {"closed": False, "month": month, "unreviewed": unreviewed, "locked": 0, "blocked": []}
    locked, blocked = 0, []
    for r in rows:
        if r["status"] != "reviewed":
            continue
        try:
            update_receipt_status(conn, r["id"], "locked")
            locked += 1
        except SecondPersonRequired as e:
            blocked.append({"id": r["id"], "reason": str(e)})
    cfg = settings(conn)
    months = sorted(set(cfg["closed_months"]) | {month})
    set_setting(conn, "finance", {**cfg, "closed_months": months})
    audit_service.log(conn, "close_month", "period", None,
                      {"month": month, "locked": locked, "left_open": unreviewed, "blocked": [b["id"] for b in blocked]})
    return {"closed": True, "month": month, "unreviewed": unreviewed, "locked": locked, "blocked": blocked}


def reopen_month(conn: sqlite3.Connection, month: str) -> dict:
    cfg = settings(conn)
    months = [m for m in cfg["closed_months"] if m != month]
    set_setting(conn, "finance", {**cfg, "closed_months": months})
    audit_service.log(conn, "reopen_month", "period", None, {"month": month})
    return {"month": month, "closed_months": months}


# ── summary ────────────────────────────────────────────────────────────────

def _prev_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def summary(conn: sqlite3.Connection, month: str | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    month = month if MONTH_RE.match(month or "") else today.strftime("%Y-%m")
    cfg = settings(conn)
    rates = cfg["rates"]
    acct = accounting_export.settings(conn)

    def month_rows(m):
        return [dict(r) for r in conn.execute(
            """SELECT id, vendor, normalized_vendor, total, tax, amount, currency, gstin, status
               FROM receipts WHERE substr(date, 1, 7) = ?""", (m,))]

    rows = month_rows(month)
    spent = sum(v for v in (to_inr(r["total"], r["currency"], rates) for r in rows) if v)
    prev = sum(v for v in (to_inr(r["total"], r["currency"], rates) for r in month_rows(_prev_month(month))) if v)

    by_currency: dict[str, dict] = {}
    for r in rows:
        cur = (r["currency"] or "INR").upper()
        b = by_currency.setdefault(cur, {"currency": cur, "count": 0, "total": 0.0, "inr": 0.0, "rate": rates.get(cur)})
        b["count"] += 1
        b["total"] += float(r["total"] or 0)
        v = to_inr(r["total"], cur, rates)
        if v is None:
            b["inr"] = None
        elif b["inr"] is not None:
            b["inr"] += v
    currencies = sorted(by_currency.values(), key=lambda b: -(b["inr"] or 0))
    for b in currencies:
        b["total"] = round(b["total"], 2)
        b["inr"] = round(b["inr"], 2) if b["inr"] is not None else None

    vendors: dict[str, float] = {}
    for r in rows:
        v = to_inr(r["total"], r["currency"], rates)
        if v:
            name = r["normalized_vendor"] or r["vendor"] or "Unknown"
            vendors[name] = vendors.get(name, 0) + v
    ranked = sorted(vendors.items(), key=lambda kv: -kv[1])
    top = [{"vendor": k, "inr": round(v, 2)} for k, v in ranked[:5]]
    others = sum(v for _, v in ranked[5:])

    gst = {"cgst": 0.0, "sgst": 0.0, "igst": 0.0, "bills": 0, "no_gstin": 0, "no_gstin_tax": 0.0}
    for r in rows:
        tax = float(r["tax"] or 0)
        if tax <= 0 or (r["currency"] or "INR").upper() != "INR":
            continue
        if GSTIN_RE.match((r["gstin"] or "").strip().upper()):
            split = accounting_export.tax_split(r, acct, tax)
            for k in ("cgst", "sgst", "igst"):
                gst[k] += split[k]
            gst["bills"] += 1
        else:
            gst["no_gstin"] += 1
            gst["no_gstin_tax"] += tax
    gst = {k: round(v, 2) if isinstance(v, float) else v for k, v in gst.items()}
    gst["total"] = round(gst["cgst"] + gst["sgst"] + gst["igst"], 2)

    pending = conn.execute(
        "SELECT total, currency, created_at FROM receipts WHERE status IN ('extracted', 'pending', 'processing')"
    ).fetchall()
    oldest = min((r["created_at"] for r in pending if r["created_at"]), default=None)
    oldest_days = None
    if oldest:
        try:
            oldest_days = (today - datetime.fromisoformat(oldest[:19]).date()).days
        except ValueError:
            pass
    review = {"count": len(pending),
              "inr": round(sum(v for v in (to_inr(r["total"], r["currency"], rates) for r in pending) if v), 2),
              "oldest_days": oldest_days}

    drafts_rows = conn.execute("SELECT total, currency FROM staging_receipts").fetchall()
    drafts = {"count": len(drafts_rows),
              "inr": round(sum(v for v in (to_inr(r["total"], r["currency"], rates) for r in drafts_rows) if v), 2)}

    buckets = {k: {"count": 0, "inr": 0.0} for k in ("overdue", "this_week", "next_week", "later")}
    for r in conn.execute(
            """SELECT due_date, total, currency FROM receipts
               WHERE due_date IS NOT NULL AND due_date != '' AND (paid_at IS NULL OR paid_at = '')"""):
        try:
            due = date.fromisoformat(r["due_date"][:10])
        except ValueError:
            continue
        days = (due - today).days
        key = "overdue" if days < 0 else "this_week" if days <= 7 else "next_week" if days <= 14 else "later"
        buckets[key]["count"] += 1
        buckets[key]["inr"] += to_inr(r["total"], r["currency"], rates) or 0
    for b in buckets.values():
        b["inr"] = round(b["inr"], 2)

    dup_count = conn.execute(
        """SELECT COUNT(*) FROM ocr_jobs
           WHERE status = 'duplicate' AND substr(COALESCE(finished_at, created_at), 1, 7) = ?""",
        (month,)).fetchone()[0]
    dup_rows = conn.execute(
        """SELECT r.total, r.currency FROM ocr_jobs j JOIN receipts r ON r.id = j.receipt_id
           WHERE j.status = 'duplicate' AND substr(COALESCE(j.finished_at, j.created_at), 1, 7) = ?""",
        (month,)).fetchall()
    duplicates = {"count": dup_count,
                  "inr": round(sum(v for v in (to_inr(r["total"], r["currency"], rates) for r in dup_rows) if v), 2)}

    status_counts = {s: 0 for s in ("extracted", "reviewed", "locked")}
    for r in rows:
        if r["status"] in status_counts:
            status_counts[r["status"]] += 1

    return {
        "month": month,
        "closed": month in cfg["closed_months"],
        "closed_months": cfg["closed_months"],
        "spent_inr": round(spent, 2),
        "prev_spent_inr": round(prev, 2),
        "bill_count": len(rows),
        "status_counts": status_counts,
        "by_currency": currencies,
        "unconverted": [b["currency"] for b in currencies if b["inr"] is None],
        "top_vendors": top,
        "other_vendors_inr": round(others, 2),
        "other_vendor_count": max(0, len(ranked) - 5),
        "gst_credit": gst,
        "review": review,
        "drafts": drafts,
        "payables": buckets,
        "duplicates": duplicates,
        "approval_limit": cfg["approval_limit"],
        "rates": rates,
    }


def monthly_trend(conn: sqlite3.Connection, months: int = 6, today: date | None = None) -> list[dict]:
    """Rupee spend per month for the last `months` months, all currencies converted."""
    today = today or date.today()
    rates = settings(conn)["rates"]
    keys, m = [], today.strftime("%Y-%m")
    for _ in range(months):
        keys.append(m)
        m = _prev_month(m)
    keys.reverse()
    out = {k: 0.0 for k in keys}
    for r in conn.execute(
            "SELECT substr(date, 1, 7) m, total, currency FROM receipts WHERE substr(date, 1, 7) >= ?", (keys[0],)):
        if r["m"] in out:
            out[r["m"]] += to_inr(r["total"], r["currency"], rates) or 0
    return [{"month": k, "inr": round(v, 2)} for k, v in out.items()]

