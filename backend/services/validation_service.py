"""Receipt validation rules and content-based duplicate detection.

Each rule returns issues shaped like
    {"field": "total", "level": "error"|"warning"|"info", "code": "...",
     "message": "...", "related_id": 12 (optional)}

Rules never block saving; they drive the review queue and the warnings the
UI shows next to a field.
"""

import re
import sqlite3
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from services.settings_service import get_setting
from services.vendor_service import _clean_vendor_name

IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
PAN_RE = re.compile(r"^[A-Z]{5}\d{4}[A-Z]$")
_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

DEFAULT_RULES = {
    "large_amount": 100000.0,      # flag any receipt above this total
    "vendor_outlier_factor": 3.0,  # ...or above N x this vendor's median
    "vendor_outlier_min_receipts": 5,
    "total_tolerance": 1.0,        # rupees of rounding allowed in subtotal + tax = total
    "low_confidence": 0.80,        # fields OCR was less sure about go to review
}


def rules(conn: sqlite3.Connection) -> dict:
    saved = get_setting(conn, "validation_rules") or {}
    return {**DEFAULT_RULES, **{k: v for k, v in saved.items() if k in DEFAULT_RULES}}


# ── field checks ───────────────────────────────────────────────────────────

def gstin_checksum_ok(gstin: str) -> bool:
    total = 0
    for i, ch in enumerate(gstin[:14]):
        v = _GSTIN_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return _GSTIN_CHARS[(36 - total % 36) % 36] == gstin[14]


def _num(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _parse_date(v) -> date | None:
    if not v:
        return None
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def normalize_invoice(v) -> str:
    return re.sub(r"[^0-9A-Z]", "", str(v or "").upper())


def _issue(field_name, level, code, message, related_id=None) -> dict:
    d = {"field": field_name, "level": level, "code": code, "message": message}
    if related_id is not None:
        d["related_id"] = related_id
    return d


CURRENCY_SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "AUD": "A$", "CAD": "C$",
                    "SGD": "S$", "NZD": "NZ$", "AED": "AED ", "ZAR": "R", "CHF": "CHF ", "SAR": "SAR ", "MYR": "RM"}


def _money(x: float, currency: str | None = None) -> str:
    """Amount in the bill's own currency (₹ when none was detected)."""
    code = (currency or "INR").upper()
    return f"{CURRENCY_SYMBOLS.get(code, code + ' ')}{x:,.2f}"


def is_inr(currency) -> bool:
    return (currency or "INR").upper() in ("INR", "")


# ── context: everything that needs the whole ledger, loaded once ──────────

@dataclass
class Context:
    rules: dict
    today: date
    # (vendor key, invoice key) -> receipt ids
    by_invoice: dict = field(default_factory=dict)
    # (vendor key, date, rounded total) -> receipt ids
    by_amount: dict = field(default_factory=dict)
    vendor_median: dict = field(default_factory=dict)
    vendor_count: dict = field(default_factory=dict)
    alias_to_vendor: dict = field(default_factory=dict)
    closed_months: set = field(default_factory=set)

    def vendor_key(self, normalized_vendor, raw_vendor=None) -> str:
        if normalized_vendor:
            return normalized_vendor
        cleaned = _clean_vendor_name(raw_vendor or "")
        return self.alias_to_vendor.get(cleaned, cleaned)


def build_context(conn: sqlite3.Connection, today: date | None = None) -> Context:
    from services.finance_service import settings as finance_settings
    ctx = Context(rules=rules(conn), today=today or date.today(),
                  closed_months=set(finance_settings(conn)["closed_months"]))
    totals_by_vendor: dict[str, list[float]] = {}
    for r in conn.execute(
        "SELECT id, normalized_vendor, vendor, invoice_no, date, total FROM receipts"
    ).fetchall():
        vkey = r["normalized_vendor"] or _clean_vendor_name(r["vendor"] or "")
        if not vkey:
            continue
        inv = normalize_invoice(r["invoice_no"])
        if inv:
            ctx.by_invoice.setdefault((vkey, inv), []).append(r["id"])
        total = _num(r["total"])
        if total is not None:
            totals_by_vendor.setdefault(vkey, []).append(total)
            if r["date"]:
                ctx.by_amount.setdefault((vkey, r["date"], round(total, 2)), []).append(r["id"])
    for vkey, totals in totals_by_vendor.items():
        ctx.vendor_count[vkey] = len(totals)
        ctx.vendor_median[vkey] = statistics.median(totals)
    import json
    for v in conn.execute("SELECT normalized_name, aliases FROM vendors").fetchall():
        try:
            for alias in json.loads(v["aliases"] or "[]"):
                ctx.alias_to_vendor[str(alias).upper()] = v["normalized_name"]
        except (ValueError, TypeError):
            pass
    return ctx


# ── the rules ──────────────────────────────────────────────────────────────

def validate(r: dict, ctx: Context) -> list[dict]:
    """Issues for one receipt (a saved receipt dict or a staging draft)."""
    out: list[dict] = []
    rid = r.get("id")
    rl = ctx.rules

    amount, tax, total = _num(r.get("amount")), _num(r.get("tax")), _num(r.get("total"))
    discount = _num(r.get("discount")) or 0.0
    shipping = _num(r.get("shipping_amount")) or 0.0
    cur = r.get("currency")

    def money(x):
        return _money(x, cur)

    # Required basics
    if not (r.get("vendor") or "").strip():
        out.append(_issue("vendor", "warning", "missing_vendor", "Vendor is missing."))
    if total is None:
        out.append(_issue("total", "warning", "missing_total", "Total is missing."))
    if not r.get("date"):
        out.append(_issue("date", "warning", "missing_date", "Date is missing."))

    for name, val in (("amount", amount), ("tax", tax), ("total", total)):
        if val is not None and val < 0:
            out.append(_issue(name, "error", "negative_amount", f"{name.title()} is negative."))

    # Subtotal + tax (- discount + shipping) = total
    if amount and total is not None and tax is not None:
        expected = amount + tax - discount + shipping
        tol = max(rl["total_tolerance"], abs(total) * 0.001)
        if abs(expected - total) > tol:
            out.append(_issue(
                "total", "warning", "total_mismatch",
                f"Subtotal {money(amount)} + tax {money(tax)}"
                + (f" - discount {money(discount)}" if discount else "")
                + (f" + shipping {money(shipping)}" if shipping else "")
                + f" = {money(expected)}, but the total is {money(total)}.",
            ))
    elif amount and total is not None and amount - discount > total + rl["total_tolerance"]:
        out.append(_issue("amount", "warning", "subtotal_exceeds_total",
                          f"Subtotal {money(amount)} is more than the total {money(total)}."))

    # Bank / tax identifiers
    ifsc = (r.get("ifsc") or "").strip().upper()
    if ifsc and not IFSC_RE.match(ifsc):
        out.append(_issue("ifsc", "error", "ifsc_format",
                          f"IFSC '{ifsc}' is not valid (4 letters, 0, then 6 letters/digits)."))
    gstin = (r.get("gstin") or "").strip().upper()
    if gstin:
        if not GSTIN_RE.match(gstin):
            out.append(_issue("gstin", "error", "gstin_format", f"GSTIN '{gstin}' is not in the right format."))
        elif not gstin_checksum_ok(gstin):
            out.append(_issue("gstin", "error", "gstin_checksum",
                              f"GSTIN '{gstin}' fails its check digit — likely a misread character."))
    pan = (r.get("pan") or "").strip().upper()
    if pan and not PAN_RE.match(pan):
        out.append(_issue("pan", "warning", "pan_format", f"PAN '{pan}' is not in the right format."))

    # Dates
    d = _parse_date(r.get("date"))
    if r.get("date") and d is None:
        out.append(_issue("date", "warning", "date_format", f"Date '{r.get('date')}' couldn't be read as a date."))
    if d:
        if d > ctx.today + timedelta(days=1):
            out.append(_issue("date", "error", "future_date", f"Date {d.isoformat()} is in the future."))
        elif d < ctx.today - timedelta(days=3 * 365):
            out.append(_issue("date", "info", "old_date", f"Date {d.isoformat()} is over 3 years old."))
        due = _parse_date(r.get("due_date"))
        if due and due < d:
            out.append(_issue("due_date", "warning", "due_before_date", "Due date is before the invoice date."))
        if d.strftime("%Y-%m") in ctx.closed_months and r.get("status") != "locked":
            out.append(_issue("date", "warning", "closed_month",
                              f"{d.strftime('%B %Y')} is closed — this bill was added after the month close."))

    # Unusually large
    vkey = ctx.vendor_key(r.get("normalized_vendor"), r.get("vendor"))
    if total is not None:
        # The limit is in rupees, so it only applies to rupee bills.
        if is_inr(cur) and total > rl["large_amount"]:
            out.append(_issue("total", "warning", "large_amount",
                              f"Total {money(total)} is above the {money(rl['large_amount'])} review limit."))
        median = ctx.vendor_median.get(vkey)
        if (median and ctx.vendor_count.get(vkey, 0) >= rl["vendor_outlier_min_receipts"]
                and total > median * rl["vendor_outlier_factor"]):
            out.append(_issue("total", "warning", "unusual_for_vendor",
                              f"Total {money(total)} is over {rl['vendor_outlier_factor']:g}x this vendor's "
                              f"usual {money(median)}."))

    # Duplicates by content
    if vkey:
        inv = normalize_invoice(r.get("invoice_no"))
        others = [i for i in ctx.by_invoice.get((vkey, inv), []) if i != rid] if inv else []
        if others:
            out.append(_issue("invoice_no", "error", "duplicate_invoice",
                              f"Invoice {r.get('invoice_no')} from this vendor is already recorded "
                              f"(receipt #{others[0]}).", related_id=others[0]))
        elif total is not None and r.get("date"):
            same = [i for i in ctx.by_amount.get((vkey, r.get("date"), round(total, 2)), []) if i != rid]
            if same:
                out.append(_issue("total", "warning", "possible_duplicate",
                                  f"Same vendor, date and total as receipt #{same[0]} — possible duplicate.",
                                  related_id=same[0]))
    return out


def low_confidence_fields(r: dict, ctx: Context) -> list[str]:
    fc = r.get("field_confidence") or {}
    if not isinstance(fc, dict):
        return []
    return sorted(k for k, v in fc.items() if isinstance(v, (int, float)) and v < ctx.rules["low_confidence"])


def duplicate_groups(conn: sqlite3.Connection) -> list[dict]:
    """All sets of receipts that look like the same bill entered twice."""
    ctx = build_context(conn)
    groups, seen = [], set()
    for (vkey, inv), ids in ctx.by_invoice.items():
        if len(ids) > 1:
            groups.append({"reason": "same_invoice", "vendor": vkey, "invoice_no": inv, "ids": sorted(ids)})
            seen.add(frozenset(ids))
    for (vkey, d, total), ids in ctx.by_amount.items():
        if len(ids) > 1 and frozenset(ids) not in seen:
            groups.append({"reason": "same_amount_date", "vendor": vkey, "date": d, "total": total,
                           "ids": sorted(ids)})
    return groups
