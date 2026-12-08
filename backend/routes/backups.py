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


# ── encrypted, scheduled backups ───────────────────────────────────────────
# Separate prefix: "/api/backups/secure/..." would collide with "/{name}/...".

from typing import Optional  # noqa: E402

from fastapi.concurrency import run_in_threadpool  # noqa: E402

from database.connection import get_db  # noqa: E402
from services import audit_service, secure_backup  # noqa: E402
from services.secure_backup import SecureBackupError  # noqa: E402

secure_router = APIRouter(prefix="/api/secure-backups", tags=["backups"])


class SecureConfig(BaseModel):
    enabled: Optional[bool] = None
    folder: Optional[str] = None
    interval_hours: Optional[int] = None
    keep: Optional[int] = None


class PasswordRequest(BaseModel):
    password: str


class SecureRestoreRequest(BaseModel):
    path: str
    password: str


@secure_router.get("")
def secure_status():
    with get_db() as conn:
        cfg = secure_backup.get_config(conn)
        state = secure_backup.get_state(conn)
    return {
        "config": cfg,
        "state": state,
        "password_set": secure_backup.password_set(),
        "files": secure_backup.list_files(cfg["folder"]),
    }


@secure_router.put("")
def secure_update(body: SecureConfig):
    with get_db() as conn:
        try:
            cfg = secure_backup.save_config(conn, body.model_dump(exclude_none=True))
        except (SecureBackupError, ValueError) as e:
            raise HTTPException(status_code=400, detail=str(e))
        audit_service.log(conn, "edit", "settings", "secure_backup", cfg)
    return {"config": cfg}


@secure_router.post("/password")
def secure_set_password(body: PasswordRequest):
    try:
        secure_backup.set_password(body.password)
    except SecureBackupError as e:
        raise HTTPException(status_code=400, detail=str(e))
    with get_db() as conn:
        audit_service.log(conn, "set_password", "backup", "secure")
    return {"password_set": True}


@secure_router.post("/run")
async def secure_run_now():
    try:
        info = await run_in_threadpool(secure_backup.create)
    except SecureBackupError as e:
        raise HTTPException(status_code=400, detail=str(e))
    with get_db() as conn:
        audit_service.log(conn, "create", "backup", info["name"], {"encrypted": True})
    return info


@secure_router.post("/restore")
async def secure_restore(body: SecureRestoreRequest):
    try:
        return await run_in_threadpool(secure_backup.restore, body.path, body.password)
    except BackupError as e:
        raise HTTPException(status_code=400, detail=str(e))
