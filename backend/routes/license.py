"""License status, activation and removal (Settings → License)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from database.connection import get_db
from services import license_service

router = APIRouter(prefix="/api/license", tags=["license"])


class ActivateRequest(BaseModel):
    key: str


@router.get("")
def get_license():
    with get_db() as conn:
        return license_service.status(conn)


@router.post("")
def activate_license(req: ActivateRequest):
    with get_db() as conn:
        try:
            return license_service.activate(conn, req.key)
        except license_service.LicenseError as e:
            raise HTTPException(status_code=400, detail=str(e))


@router.delete("")
def remove_license():
    with get_db() as conn:
        return license_service.deactivate(conn)
