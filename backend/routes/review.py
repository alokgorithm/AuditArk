"""Review queue, validation of unsaved drafts, duplicate report, rule settings."""

from typing import Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel

from database.connection import get_db
from services import validation_service as vs
from services.query_engine import query_receipts
from services.settings_service import set_setting

router = APIRouter(tags=["review"])

_LEVEL_RANK = {"error": 0, "warning": 1, "info": 2}


@router.get("/api/review-queue")
def review_queue(
    batch_id: Optional[int] = Query(None),
    include_reviewed: bool = Query(False),
    limit: int = Query(500, ge=1, le=5000),
):
    """Receipts waiting for a human, most in need of attention first.

    Order: errors, then warnings, then low-confidence fields, then oldest.
    """
    statuses = {"pending", "extracted", "processing", None, ""}
    if include_reviewed:
        statuses.add("reviewed")
    with get_db() as conn:
        ctx = vs.build_context(conn)
        _, rows = query_receipts(conn, batch_id=batch_id)
        items = []
        for r in rows:
            if r.get("status") not in statuses:
                continue
            issues = vs.validate(r, ctx)
            low = vs.low_confidence_fields(r, ctx)
            fc = r.get("field_confidence") or {}
            min_conf = min((v for v in fc.values() if isinstance(v, (int, float))), default=None)
            r["issues"] = issues
            r["low_confidence_fields"] = low
            r["min_field_confidence"] = min_conf
            items.append(r)
        items.sort(key=lambda r: (
            min((_LEVEL_RANK[i["level"]] for i in r["issues"]), default=3),
            -len(r["low_confidence_fields"]),
            r["min_field_confidence"] if r["min_field_confidence"] is not None else 1.0,
            r.get("created_at") or "",
        ))
        counts = {
            "total": len(items),
            "with_errors": sum(1 for r in items if any(i["level"] == "error" for i in r["issues"])),
            "with_warnings": sum(1 for r in items if any(i["level"] == "warning" for i in r["issues"])),
            "low_confidence": sum(1 for r in items if r["low_confidence_fields"]),
        }
        return {"counts": counts, "receipts": items[:limit], "rules": ctx.rules}


class ValidateRequest(BaseModel):
    receipts: list[dict]


@router.post("/api/validate")
def validate_drafts(body: ValidateRequest):
    """Run the rules on receipts that aren't saved yet (staging drafts)."""
    with get_db() as conn:
        ctx = vs.build_context(conn)
        return {"results": [vs.validate(r, ctx) for r in body.receipts]}


@router.get("/api/duplicates")
def duplicates():
    with get_db() as conn:
        return {"groups": vs.duplicate_groups(conn)}


class RulesUpdate(BaseModel):
    large_amount: Optional[float] = None
    vendor_outlier_factor: Optional[float] = None
    vendor_outlier_min_receipts: Optional[int] = None
    total_tolerance: Optional[float] = None
    low_confidence: Optional[float] = None


@router.get("/api/settings/validation")
def get_rules():
    with get_db() as conn:
        return vs.rules(conn)


@router.put("/api/settings/validation")
def update_rules(body: RulesUpdate):
    with get_db() as conn:
        current = vs.rules(conn)
        current.update(body.model_dump(exclude_none=True))
        set_setting(conn, "validation_rules", current)
        return current
