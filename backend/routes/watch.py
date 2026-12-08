"""Watch folder settings and status."""

from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from database.connection import get_db
from services import audit_service, watch_service

router = APIRouter(prefix="/api/watch", tags=["watch"])


class WatchConfig(BaseModel):
    enabled: Optional[bool] = None
    path: Optional[str] = None
    batch_mode: Optional[str] = None
    batch_id: Optional[int] = None
    move_imported: Optional[bool] = None


@router.get("")
def get_watch():
    with get_db() as conn:
        cfg = watch_service.get_config(conn)
        imported = conn.execute("SELECT COUNT(*) FROM watch_imports").fetchone()[0]
    return {"config": cfg, "state": watch_service.state(), "imported_total": imported}


@router.put("")
def update_watch(body: WatchConfig):
    with get_db() as conn:
        try:
            cfg = watch_service.save_config(conn, body.model_dump(exclude_none=True))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        audit_service.log(conn, "edit", "settings", "watch_folder", cfg)
    return {"config": cfg}


@router.post("/scan")
async def scan_now():
    """Scan right away (files still need to be unchanged since the previous scan)."""
    imported = await run_in_threadpool(watch_service.scan_once)
    return {"imported": imported, "state": watch_service.state()}
