"""Backup & restore endpoints."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from services import backup_service
from services.backup_service import BackupError

router = APIRouter(prefix="/api/backups", tags=["backups"])


class CopyRequest(BaseModel):
    dest: str


class RestoreFileRequest(BaseModel):
    path: str


def _resolve(name: str) -> Path:
    try:
        return backup_service.backup_path(name)
    except BackupError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Backup not found")


@router.get("")
def list_backups():
    return {"folder": str(backup_service.BACKUPS_DIR), "backups": backup_service.list_backups()}


@router.post("")
def create_backup():
    return backup_service.create_backup("manual")


@router.delete("/{name}")
def delete_backup(name: str):
    _resolve(name).unlink()
    return {"status": "ok"}


@router.post("/{name}/copy")
def copy_backup(name: str, req: CopyRequest):
    """Save a copy of a backup to a location the user picked (e.g. a USB drive)."""
    _resolve(name)
    try:
        return {"path": backup_service.copy_backup_to(name, req.dest)}
    except BackupError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Could not save backup: {e}")


@router.post("/{name}/restore")
def restore_backup(name: str):
    return _restore(_resolve(name))


@router.post("/restore-file")
def restore_from_file(req: RestoreFileRequest):
    """Restore from a backup zip anywhere on disk (e.g. copied from another PC)."""
    path = Path(req.path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Backup file not found")
    return _restore(path)


def _restore(path: Path) -> dict:
    try:
        return backup_service.restore_backup(path)
    except BackupError as e:
        raise HTTPException(status_code=400, detail=str(e))
