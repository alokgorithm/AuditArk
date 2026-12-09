"""Money view: summary per month, currency rates, approval limit, month close, payments."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from database.connection import get_db
from services import finance_service

router = APIRouter(prefix="/api/finance", tags=["finance"])


@router.get("/summary")
def get_summary(month: Optional[str] = Query(None, description="YYYY-MM; default this month")):
    with get_db() as conn:
        return finance_service.summary(conn, month)


@router.get("/trend")
def get_trend(months: int = Query(6, ge=1, le=36)):
    with get_db() as conn:
        return {"months": finance_service.monthly_trend(conn, months)}


@router.get("/settings")
def get_settings():
    with get_db() as conn:
        return finance_service.settings(conn)


class FinanceSettings(BaseModel):
    rates: Optional[dict[str, float]] = None
    approval_limit: Optional[float] = None


@router.put("/settings")
def put_settings(body: FinanceSettings):
    with get_db() as conn:
        return finance_service.save_settings(conn, body.rates, body.approval_limit)


class CloseRequest(BaseModel):
    force: bool = False


@router.post("/months/{month}/close")
def close_month(month: str, body: CloseRequest):
    with get_db() as conn:
        try:
            return finance_service.close_month(conn, month, body.force)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))


@router.post("/months/{month}/reopen")
def reopen_month(month: str):
    with get_db() as conn:
        return finance_service.reopen_month(conn, month)


class PaidRequest(BaseModel):
    paid: bool
    paid_on: Optional[str] = None


@router.post("/receipts/{receipt_id}/paid")
def mark_paid(receipt_id: int, body: PaidRequest):
    with get_db() as conn:
        try:
            return finance_service.set_paid(conn, receipt_id, body.paid, body.paid_on)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
