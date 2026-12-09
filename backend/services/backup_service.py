"""Backup & restore — zip snapshots of the database and receipt images.

A backup zip contains:
  manifest.json   app/version/kind/created_at + row counts
  receipts.db     consistent snapshot taken with SQLite's backup API
  images/ staging/ logos/   the user's files under DATA_DIR

Backups are written to DATA_DIR/backups. Restoring always takes a
"pre-restore" backup first, so a restore can itself be undone.
"""

import json
import re
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from config import DATA_DIR, DB_PATH

APP_VERSION = "2.3.0"
BACKUPS_DIR = DATA_DIR / "backups"
FILE_DIRS = ("images", "staging", "logos")
KINDS = ("manual", "auto", "pre-restore")
AUTO_KEEP = 7

_NAME_RE = re.compile(r"^auditark-backup-(manual|auto|pre-restore)-(\d{8}-\d{6})(-\d+)?\.zip$")


class BackupError(ValueError):
    """Raised for invalid or unusable backup files."""


def _backups_dir() -> Path:
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    return BACKUPS_DIR


def backup_path(name: str) -> Path:
    """Resolve a backup name to its path, rejecting anything that isn't one of ours."""
    if not _NAME_RE.match(name or ""):
        raise BackupError(f"Invalid backup name: {name!r}")
    path = _backups_dir() / name
    if not path.is_file():
        raise FileNotFoundError(name)
    return path


def _describe(path: Path) -> dict:
    m = _NAME_RE.match(path.name)
    created = datetime.strptime(m.group(2), "%Y%m%d-%H%M%S")
    return {
        "name": path.name,
        "kind": m.group(1),
        "created_at": created.isoformat(),
        "size_bytes": path.stat().st_size,
    }


def list_backups() -> list[dict]:
    backups = [_describe(p) for p in _backups_dir().glob("*.zip") if _NAME_RE.match(p.name)]
    return sorted(backups, key=lambda b: b["created_at"], reverse=True)


def _snapshot_db(dest: Path) -> dict:
    """Copy the live DB to `dest` via the backup API (safe while in use). Returns row counts."""
    src = sqlite3.connect(str(DB_PATH))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
        counts = {}
        for table in ("batches", "receipts", "vendors"):
            try:
                counts[table] = dst.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.Error:
                counts[table] = 0
        return counts
    finally:
        dst.close()
        src.close()


def create_backup(kind: str = "manual") -> dict:
    """Write a new backup zip and return its description."""
    if kind not in KINDS:
        raise BackupError(f"Unknown backup kind: {kind}")
    folder = _backups_dir()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"auditark-backup-{kind}-{stamp}.zip"
    n = 1
    while (folder / name).exists():
        name = f"auditark-backup-{kind}-{stamp}-{n}.zip"
        n += 1

    partial = folder / (name + ".partial")
    write_backup_zip(partial, kind)
    partial.replace(folder / name)
    return _describe(folder / name)


def write_backup_zip(dest: Path, kind: str, include_keys: bool = False) -> dict:
    """Write a backup zip to `dest`. Returns its manifest.

    include_keys adds DATA_DIR/keys (audit signing key etc.). Only encrypted
    backups do that: a plain zip with the keys would let anyone holding it
    forge audit-log signatures.
    """
    with tempfile.TemporaryDirectory() as tmp:
        db_copy = Path(tmp) / "receipts.db"
        counts = _snapshot_db(db_copy)
        manifest = {
            "app": "AuditArk",
            "version": APP_VERSION,
            "kind": kind,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "counts": counts,
            "includes_keys": include_keys,
        }
        dirs = FILE_DIRS + (("keys",) if include_keys else ())
        with zipfile.ZipFile(dest, "w") as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            zf.write(db_copy, "receipts.db", compress_type=zipfile.ZIP_DEFLATED)
            for dirname in dirs:
                root = DATA_DIR / dirname
                if not root.is_dir():
                    continue
                for file in root.rglob("*"):
                    if file.is_file() and not file.name.endswith(".tmp"):
                        # Images are already compressed; storing is much faster.
                        zf.write(file, file.relative_to(DATA_DIR).as_posix(),
                                 compress_type=zipfile.ZIP_STORED)
    return manifest


def delete_backup(name: str) -> None:
    backup_path(name).unlink()


def copy_backup_to(name: str, dest: str) -> str:
    """Copy a backup to a user-chosen location (e.g. a USB drive)."""
    target = Path(dest)
    if target.suffix.lower() != ".zip":
        raise BackupError("Destination must be a .zip file")
    shutil.copy2(backup_path(name), target)
    return str(target)


# Keys restored from an encrypted backup. backup.key (this PC's backup
# password) is deliberately not overwritten.
RESTORABLE_KEYS = {"keys/audit.key", "keys/admin_recovery.hash"}


def _validate_members(zf: zipfile.ZipFile, allow_keys: bool = False) -> list[zipfile.ZipInfo]:
    """Return the file entries to extract, rejecting anything that could escape DATA_DIR."""
    names = zf.namelist()
    if "receipts.db" not in names:
        raise BackupError("Not an AuditArk backup (receipts.db missing)")
    files = []
    for info in zf.infolist():
        name = info.filename
        if info.is_dir() or name in ("receipts.db", "manifest.json"):
            continue
        parts = name.split("/")
        if (
            name.startswith(("/", "\\"))
            or "\\" in name
            or ":" in name
            or ".." in parts
            or (parts[0] not in FILE_DIRS and not (allow_keys and parts[0] == "keys"))
        ):
            raise BackupError(f"Unexpected entry in backup: {name!r}")
        if parts[0] == "keys" and name not in RESTORABLE_KEYS:
            continue
        files.append(info)
    return files


def _check_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    try:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError("Database in backup is corrupted")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"receipts", "batches"} <= tables:
            raise BackupError("Database in backup is missing required tables")
    except sqlite3.DatabaseError as e:
        raise BackupError(f"Database in backup is unreadable: {e}") from e
    finally:
        conn.close()


def restore_backup(zip_path: Path, allow_keys: bool = False, display_name: str | None = None) -> dict:
    """Replace current data with the backup's contents.

    Validates everything before touching live data, then takes a
    pre-restore backup, copies the DB in via the backup API, and extracts
    image folders over DATA_DIR.
    """
    if not zipfile.is_zipfile(zip_path):
        raise BackupError("File is not a zip archive")

    with zipfile.ZipFile(zip_path) as zf, tempfile.TemporaryDirectory() as tmp:
        files = _validate_members(zf, allow_keys=allow_keys)
        db_copy = Path(zf.extract("receipts.db", tmp))
        _check_db(db_copy)

        safety = create_backup("pre-restore")

        src = sqlite3.connect(str(db_copy))
        dst = sqlite3.connect(str(DB_PATH), timeout=30)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        data_root = DATA_DIR.resolve()
        for info in files:
            target = (DATA_DIR / info.filename).resolve()
            if data_root not in target.parents:
                raise BackupError(f"Unexpected entry in backup: {info.filename!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src_file, open(target, "wb") as out:
                shutil.copyfileobj(src_file, out)

    # Older backups may predate newer columns/tables.
    from database.init_db import init_db
    init_db()

    # The restored DB has its own users and audit log.
    from services import audit_service, auth_service
    auth_service.invalidate_cache()
    audit_service.reset_head()
    from database.connection import get_db
    with get_db() as conn:
        audit_service.log(conn, "restore", "backup", display_name or zip_path.name,
                          {"files_restored": len(files), "safety_backup": safety["name"]})

    return {"restored_from": display_name or zip_path.name, "files_restored": len(files),
            "safety_backup": safety["name"]}


def auto_backup_if_due(max_age: timedelta = timedelta(hours=24), keep: int = AUTO_KEEP) -> dict | None:
    """Create an automatic backup if the newest one is older than `max_age`; prune old auto backups."""
    if not DB_PATH.exists():
        return None
    backups = list_backups()
    if backups and datetime.now() - datetime.fromisoformat(backups[0]["created_at"]) < max_age:
        return None
    created = create_backup("auto")
    autos = [b for b in list_backups() if b["kind"] == "auto"]
    for old in autos[keep:]:
        delete_backup(old["name"])
    return created
