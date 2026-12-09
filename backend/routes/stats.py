"""Dashboard summary numbers, computed in SQL.

The dashboard used to download every receipt just to count and sum them,
which got slower (and more fragile) as the ledger grew.
"""

from fastapi import APIRouter

from database.connection import get_db

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("")
def get_stats():
    from services.finance_service import inr_sql
    with get_db() as conn:
        inr = inr_sql(conn)  # grand total in rupees, never ₹ + $ added raw
        row = conn.execute(
            f"""
            SELECT
                (SELECT COUNT(*) FROM receipts) AS total_receipts,
                (SELECT COUNT(*) FROM batches) AS total_batches,
                (SELECT COUNT(*) FROM vendors) AS total_vendors,
                (SELECT COALESCE(SUM(CASE WHEN typeof(total) IN ('real', 'integer')
                                          THEN {inr} END), 0)
                   FROM receipts) AS grand_total
            """
        ).fetchone()
        return {
            "total_receipts": row["total_receipts"],
            "total_batches": row["total_batches"],
            "total_vendors": row["total_vendors"],
            "grand_total": float(row["grand_total"] or 0),
        }
