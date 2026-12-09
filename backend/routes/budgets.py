"""Budgets, budget alerts and spending trends."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from database.connection import get_db
from services import audit_service, budget_service
from services.budget_service import BudgetError

router = APIRouter(prefix="/api/budgets", tags=["budgets"])


class BudgetCreate(BaseModel):
    scope: str
    scope_value: Optional[str] = None
    monthly_limit: float
    warn_pct: int = 80


class BudgetUpdate(BaseModel):
    monthly_limit: Optional[float] = None
    warn_pct: Optional[int] = None


@router.get("")
def list_budgets():
    with get_db() as conn:
        return budget_service.list_budgets(conn)


@router.get("/status")
def budget_status(year: Optional[int] = Query(None), month: Optional[int] = Query(None, ge=1, le=12)):
    with get_db() as conn:
        return budget_service.status(conn, year, month)


@router.get("/trend")
def spending_trend(months: int = Query(12, ge=1, le=36),
                   group: Optional[str] = Query(None, pattern="^(hostel|category)$")):
    with get_db() as conn:
        return budget_service.trend(conn, months, group)


@router.post("", status_code=201)
def create_budget(body: BudgetCreate):
    with get_db() as conn:
        try:
            b = budget_service.create_budget(conn, body.scope, body.scope_value,
                                             body.monthly_limit, body.warn_pct)
        except BudgetError as e:
            raise HTTPException(status_code=400, detail=str(e))
        audit_service.log(conn, "create", "budget", b["id"], body.model_dump())
        return b


@router.put("/{budget_id}")
def update_budget(budget_id: int, body: BudgetUpdate):
    with get_db() as conn:
        try:
            b = budget_service.update_budget(conn, budget_id, body.monthly_limit, body.warn_pct)
        except BudgetError as e:
            raise HTTPException(status_code=400, detail=str(e))
        audit_service.log(conn, "edit", "budget", budget_id, body.model_dump(exclude_none=True))
        return b


@router.delete("/{budget_id}")
def delete_budget(budget_id: int):
    with get_db() as conn:
        if not conn.execute("DELETE FROM budgets WHERE id = ?", (budget_id,)).rowcount:
            raise HTTPException(status_code=404, detail="Budget not found")
        audit_service.log(conn, "delete", "budget", budget_id)
    return {"deleted": True}
