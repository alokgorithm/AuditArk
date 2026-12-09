"""Watch folder: scans dropped into a folder are queued for OCR automatically.

Config (setting `watch_folder`):
    enabled        bool
    path           folder to watch
    batch_mode     "daily"  -> a batch per day, "Watch folder 2026-12-08"
                   "fixed"  -> always `batch_id`
    batch_id       used with batch_mode "fixed"
    move_imported  move files into an "Imported" subfolder once queued
                   (off by default: the folder is only read)

A file is picked up once its size and modified time have stayed the same for
one scan, so half-copied files from a scanner are not read early. Each file
is imported once (remembered in `watch_imports` by path, size and mtime).
"""

import shutil
import sys
import threading
import time
from datetime import date, datetime
from pathlib import Path

from database.connection import get_db
from services import ocr_queue
from services.settings_service import get_setting, set_setting

SCAN_SECONDS = 10
IMPORTED_DIR = "Imported"
DEFAULT_CONFIG = {"enabled": False, "path": "", "batch_mode": "daily", "batch_id": None,
                  "move_imported": False}

_thread: threading.Thread | None = None
_stop = threading.Event()
_wake = threading.Event()
_lock = threading.Lock()
_pending: dict[str, tuple[int, float]] = {}   # path -> (size, mtime) seen last scan
_state = {"last_scan": None, "last_error": None, "last_imported": 0}


def get_config(conn) -> dict:
    return {**DEFAULT_CONFIG, **(get_setting(conn, "watch_folder") or {})}


def save_config(conn, updates: dict) -> dict:
    cfg = get_config(conn)
    cfg.update({k: v for k, v in updates.items() if k in DEFAULT_CONFIG})
    if cfg["batch_mode"] not in ("daily", "fixed"):
        raise ValueError("batch_mode must be 'daily' or 'fixed'")
    if cfg["enabled"]:
        p = Path(cfg["path"] or "")
        if not cfg["path"] or not p.is_dir():
            raise ValueError("Choose an existing folder to watch.")
        if cfg["batch_mode"] == "fixed" and not conn.execute(
                "SELECT 1 FROM batches WHERE id = ?", (cfg["batch_id"],)).fetchone():
            raise ValueError("Choose the batch new scans should go into.")
    set_setting(conn, "watch_folder", cfg)
    _pending.clear()
    _wake.set()
    return cfg


def state() -> dict:
    return dict(_state)


def _batch_for_today(conn, cfg) -> int:
    if cfg["batch_mode"] == "fixed":
        return int(cfg["batch_id"])
    name = f"Watch folder {date.today().isoformat()}"
    row = conn.execute("SELECT id FROM batches WHERE name = ? ORDER BY id DESC LIMIT 1", (name,)).fetchone()
    if row:
        return row["id"]
    cur = conn.execute("INSERT INTO batches (name, source_folder) VALUES (?, ?)", (name, cfg["path"]))
    return cur.lastrowid


_scan_lock = threading.Lock()


def scan_once() -> int:
    """Look at the folder once; queue files that are new and finished copying."""
    with _scan_lock:
        return _scan_locked()


def _scan_locked() -> int:
    with get_db() as conn:
        cfg = get_config(conn)
    if not cfg["enabled"] or not cfg["path"]:
        return 0
    root = Path(cfg["path"])
    if not root.is_dir():
        _state["last_error"] = f"Folder not found: {root}"
        return 0

    candidates = []
    for p in root.rglob("*"):
        if IMPORTED_DIR in p.relative_to(root).parts[:-1] or not p.is_file():
            continue
        if p.suffix.lower() not in ocr_queue.QUEUEABLE or p.name.startswith(("~", ".")):
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        candidates.append((p, st.st_size, st.st_mtime))

    imported = 0
    seen_now = {}
    with get_db() as conn:
        for p, size, mtime in candidates:
            key = str(p.resolve())
            done = conn.execute(
                "SELECT size, mtime FROM watch_imports WHERE path = ?", (key,)
            ).fetchone()
            if done and done["size"] == size and abs(done["mtime"] - mtime) < 1e-3:
                continue
            seen_now[key] = (size, mtime)
            # Stable since the last scan, and not touched in the last few seconds.
            if _pending.get(key) != (size, mtime) or time.time() - mtime < 3 or size == 0:
                continue
            try:
                content = p.read_bytes()
            except OSError as e:  # still locked by the scanner software
                _state["last_error"] = f"{p.name}: {e}"
                continue
            batch_id = _batch_for_today(conn, cfg)
            job_ids = ocr_queue.enqueue_file(conn, batch_id, p.name, content, "watch")
            conn.execute(
                "INSERT OR REPLACE INTO watch_imports (path, size, mtime, job_id) VALUES (?, ?, ?, ?)",
                (key, size, mtime, job_ids[0] if job_ids else None),
            )
            conn.commit()
            imported += 1
            if cfg["move_imported"]:
                _move_to_imported(root, p)
    _pending.clear()
    _pending.update(seen_now)
    _state["last_scan"] = datetime.now().isoformat(timespec="seconds")
    _state["last_imported"] = imported
    if imported:
        _state["last_error"] = None
    return imported


def _move_to_imported(root: Path, p: Path) -> None:
    dest_dir = root / IMPORTED_DIR / date.today().isoformat()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / p.name
    n = 1
    while dest.exists():
        dest = dest_dir / f"{p.stem}_{n}{p.suffix}"
        n += 1
    try:
        shutil.move(str(p), str(dest))
    except OSError as e:
        _state["last_error"] = f"Imported {p.name} but couldn't move it: {e}"


def _loop() -> None:
    while not _stop.is_set():
        try:
            scan_once()
        except Exception as e:
            _state["last_error"] = str(e)
            print(f"Watch folder error: {e}", file=sys.stderr)
        _wake.wait(timeout=SCAN_SECONDS)
        _wake.clear()


def start() -> None:
    global _thread
    with _lock:
        if _thread and _thread.is_alive():
            return
        _stop.clear()
        _thread = threading.Thread(target=_loop, name="watch-folder", daemon=True)
        _thread.start()


def stop() -> None:
    _stop.set()
    _wake.set()


def scan_now() -> None:
    _wake.set()
