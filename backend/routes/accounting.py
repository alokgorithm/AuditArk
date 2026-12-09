"""Tally XML and GST purchase register downloads, and their settings."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from database.connection import get_db
from services import accounting_export as ax
from services import audit_service
from services.query_engine import query_receipts
from services.settings_service import set_setting

router = APIRouter(tags=["accounting"])


def _receipts(conn, *, month, year, date_from, date_to, batch_id, hostel_no, vendor, category,
              approved_only: bool) -> list[dict]:
    _, rows = query_receipts(conn, vendor=vendor, month=month, year=year, hostel_no=hostel_no,
                             batch_id=batch_id, category=category, date_from=date_from, date_to=date_to)
    if approved_only:
        rows = [r for r in rows if r.get("status") in ("reviewed", "locked")]
    return rows


def _filters(
    month: Optional[int] = None, year: Optional[int] = None,
    date_from: Optional[str] = None, date_to: Optional[str] = None,
    batch_id: Optional[int] = None, hostel_no: Optional[int] = None,
    vendor: Optional[str] = None, category: Optional[str] = None,
    approved_only: bool = False,
) -> dict:
    return dict(month=month, year=year, date_from=date_from, date_to=date_to, batch_id=batch_id,
                hostel_no=hostel_no, vendor=vendor, category=category, approved_only=approved_only)


def _stamp(f: dict) -> str:
    if f["year"] and f["month"]:
        return f"{f['year']}-{f['month']:02d}"
    return date.today().isoformat()


@router.get("/api/exports/tally")
def export_tally(
    month: Optional[int] = Query(None, ge=1, le=12), year: Optional[int] = Query(None),
    date_from: Optional[str] = Query(None), date_to: Optional[str] = Query(None),
    batch_id: Optional[int] = Query(None), hostel_no: Optional[int] = Query(None),
    vendor: Optional[str] = Query(None), category: Optional[str] = Query(None),
    approved_only: bool = Query(False),
):
    f = _filters(month, year, date_from, date_to, batch_id, hostel_no, vendor, category, approved_only)
    with get_db() as conn:
        cfg = ax.settings(conn)
        rows = _receipts(conn, **f)
        xml, skipped = ax.tally_xml(rows, cfg)
        audit_service.log(conn, "export", "tally", None,
                          {"filters": f, "vouchers": len(rows) - len(skipped), "skipped": len(skipped)})
    return Response(
        content=xml.encode("utf-8"),
        media_type="application/xml",
        headers={
            "Content-Disposition": f'attachment; filename="auditark-tally-{_stamp(f)}.xml"',
            "X-Exported": str(len(rows) - len(skipped)),
            "X-Skipped": str(len(skipped)),
        },
    )


@router.get("/api/exports/gst-register")
def export_gst_register(
    month: Optional[int] = Query(None, ge=1, le=12), year: Optional[int] = Query(None),
    date_from: Optional[str] = Query(None), date_to: Optional[str] = Query(None),
    batch_id: Optional[int] = Query(None), hostel_no: Optional[int] = Query(None),
    vendor: Optional[str] = Query(None), category: Optional[str] = Query(None),
    approved_only: bool = Query(False),
):
    f = _filters(month, year, date_from, date_to, batch_id, hostel_no, vendor, category, approved_only)
    with get_db() as conn:
        cfg = ax.settings(conn)
        rows = _receipts(conn, **f)
        text, skipped = ax.gst_register_csv(rows, cfg)
        audit_service.log(conn, "export", "gst_register", None,
                          {"filters": f, "rows": len(rows) - len(skipped)})
    return Response(
        content=text.encode("utf-8"),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="auditark-gst-purchases-{_stamp(f)}.csv"',
            "X-Exported": str(len(rows) - len(skipped)),
            "X-Skipped": str(len(skipped)),
        },
    )


@router.get("/api/exports/accounting/preview")
def preview(
    month: Optional[int] = Query(None, ge=1, le=12), year: Optional[int] = Query(None),
    date_from: Optional[str] = Query(None), date_to: Optional[str] = Query(None),
    batch_id: Optional[int] = Query(None), hostel_no: Optional[int] = Query(None),
    approved_only: bool = Query(False),
):
    """How many receipts each export would include, and why any are left out."""
    f = _filters(month, year, date_from, date_to, batch_id, hostel_no, None, None, approved_only)
    with get_db() as conn:
        cfg = ax.settings(conn)
        rows = _receipts(conn, **f)
    _, skipped = ax.tally_xml(rows, cfg)
    totals = {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total": 0.0}
    for r in rows:
        a = ax.amounts(r)
        if not a:
            continue
        split = ax.tax_split(r, cfg, a["tax"])
        totals["taxable"] += a["taxable"]
        totals["total"] += a["total"]
        for k in ("cgst", "sgst", "igst"):
            totals[k] += split[k]
    return {
        "receipts": len(rows),
        "exportable": len(rows) - len(skipped),
        "skipped": skipped[:50],
        "totals": {k: round(v, 2) for k, v in totals.items()},
        "settings_complete": bool(cfg.get("company_state_code")),
    }


class AccountingSettings(BaseModel):
    company_name: Optional[str] = None
    company_state_code: Optional[str] = None
    purchase_ledger: Optional[str] = None
    party_group: Optional[str] = None
    cgst_ledger: Optional[str] = None
    sgst_ledger: Optional[str] = None
    igst_ledger: Optional[str] = None
    round_off_ledger: Optional[str] = None
    voucher_type: Optional[str] = None
    create_party_ledgers: Optional[bool] = None


@router.get("/api/settings/accounting")
def get_accounting_settings():
    with get_db() as conn:
        return {"settings": ax.settings(conn), "state_codes": ax.STATE_CODES}


@router.put("/api/settings/accounting")
def update_accounting_settings(body: AccountingSettings):
    updates = body.model_dump(exclude_none=True)
    code = updates.get("company_state_code")
    if code and code not in ax.STATE_CODES:
        raise HTTPException(status_code=400, detail="Unknown GST state code.")
    for k, v in updates.items():
        if isinstance(v, str):
            updates[k] = v.strip()
            if k.endswith("_ledger") or k in ("party_group", "voucher_type"):
                if not updates[k]:
                    raise HTTPException(status_code=400, detail=f"{k.replace('_', ' ').title()} can't be empty.")
    with get_db() as conn:
        cfg = {**ax.settings(conn), **updates}
        set_setting(conn, "accounting", cfg)
        audit_service.log(conn, "edit", "settings", "accounting", updates)
    return {"settings": cfg}
