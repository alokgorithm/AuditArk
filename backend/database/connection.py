"""SQLite connection manager with WAL mode and foreign keys."""

import shutil
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from config import DB_PATH, LEGACY_DB_PATH


def migrate_legacy_db(db_path: Path = DB_PATH, legacy_path: Path | None = LEGACY_DB_PATH) -> bool:
    """Copy a database left in the install folder by older builds into DATA_DIR.

    Runs only when the new location has no database yet. The legacy file is
    copied (not moved) so a failure part-way never loses the original.
    """
    if legacy_path is None or db_path.exists() or not legacy_path.exists():
        return False
    for suffix in ("", "-wal", "-shm"):
        src = Path(str(legacy_path) + suffix)
        if src.exists():
            shutil.copy2(src, Path(str(db_path) + suffix))
    print(f"Migrated legacy database from {legacy_path} to {db_path}")
    return True


def get_connection() -> sqlite3.Connection:
    """Create a new SQLite connection with WAL mode and foreign keys enabled."""
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def get_db():
    """Context manager that yields a connection and commits on success."""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
