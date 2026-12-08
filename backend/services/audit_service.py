"""Tamper-evident audit log.

Every change (receipt create/edit/status/delete, logins, user and backup
actions...) appends a row to `audit_log`. Rows are then *sealed* in id order:

    hash = sha256(prev_hash | canonical row JSON)      -> the chain
    sig  = HMAC-SHA256(install key, hash)              -> the signature

Editing, deleting or re-ordering any sealed row breaks the chain from that
point on. The install key lives outside the database (services/keys.py), so
someone who can edit the DB file still cannot produce valid signatures.
The id and hash of the newest sealed row are also kept outside the DB, which
catches rows deleted from the end.

Sealing happens on one background thread, a moment after the write commits.
Doing it inside each request would let two concurrent transactions read the
same "previous hash" and fork the chain.
"""

import hashlib
import hmac
import json
import sqlite3
import sys
import threading
from contextvars import ContextVar
from datetime import datetime, timezone

from database.connection import get_connection
from services import keys

GENESIS = "0" * 64
_HEAD_FILE = "audit.head"

# Who is acting in the current request (set by the auth middleware).
current_user: ContextVar[str | None] = ContextVar("current_user", default=None)


def _actor() -> str:
    return current_user.get() or "local"


def log(conn: sqlite3.Connection, action: str, entity: str, entity_id=None,
        details: dict | None = None, username: str | None = None) -> None:
    """Append an event. It is committed with the caller's transaction."""
    conn.execute(
        "INSERT INTO audit_log (ts, username, action, entity, entity_id, details) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            username or _actor(),
            action,
            entity,
            None if entity_id is None else str(entity_id),
            json.dumps(details, sort_keys=True, default=str, separators=(",", ":")) if details else None,
        ),
    )
    _wake_sealer()


def _row_payload(row) -> str:
    return json.dumps(
        [row["id"], row["ts"], row["username"], row["action"], row["entity"],
         row["entity_id"], row["details"]],
        separators=(",", ":"), ensure_ascii=False,
    )


def _chain_hash(prev_hash: str, row) -> str:
    return hashlib.sha256(f"{prev_hash}|{_row_payload(row)}".encode("utf-8")).hexdigest()


def _sign(h: str) -> str:
    return hmac.new(keys.get_or_create_key("audit"), h.encode("ascii"), hashlib.sha256).hexdigest()


_seal_lock = threading.Lock()


def seal_pending() -> int:
    """Chain + sign all unsealed rows, oldest first. Returns how many were sealed."""
    with _seal_lock:
        conn = get_connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            last = conn.execute(
                "SELECT id, hash FROM audit_log WHERE hash IS NOT NULL ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev = last["hash"] if last else GENESIS
            last_id = last["id"] if last else 0
            pending = conn.execute(
                "SELECT * FROM audit_log WHERE hash IS NULL AND id > ? ORDER BY id", (last_id,)
            ).fetchall()
            for row in pending:
                h = _chain_hash(prev, row)
                conn.execute(
                    "UPDATE audit_log SET prev_hash = ?, hash = ?, sig = ? WHERE id = ?",
                    (prev, h, _sign(h), row["id"]),
                )
                prev, last_id = h, row["id"]
            conn.commit()
            if pending:
                keys.write_text(_HEAD_FILE, json.dumps({"id": last_id, "hash": prev}))
            return len(pending)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def reset_head() -> None:
    """Re-anchor the outside-the-DB head marker to the current newest row.

    Needed after restoring a backup: the restored log is legitimately shorter
    than the one the marker remembers.
    """
    seal_pending()
    conn = get_connection()
    try:
        last = conn.execute(
            "SELECT id, hash FROM audit_log WHERE hash IS NOT NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    keys.write_text(_HEAD_FILE, json.dumps({"id": last["id"], "hash": last["hash"]} if last
                                           else {"id": 0, "hash": GENESIS}))


def verify() -> dict:
    """Walk the whole chain. Reports the first problem found, if any."""
    seal_pending()
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
    finally:
        conn.close()

    prev = GENESIS
    bad_sigs = []
    for row in rows:
        if row["hash"] is None:
            return _result(False, len(rows), row["id"], "Entry was never sealed into the chain.")
        if row["prev_hash"] != prev:
            return _result(False, len(rows), row["id"],
                           "Chain broken here: an entry before this one was removed or altered.")
        expected = _chain_hash(prev, row)
        if not hmac.compare_digest(expected, row["hash"]):
            return _result(False, len(rows), row["id"], "This entry's contents were altered.")
        if not hmac.compare_digest(_sign(row["hash"]), row["sig"] or ""):
            bad_sigs.append(row["id"])
        prev = row["hash"]

    head_raw = keys.read_text(_HEAD_FILE)
    if head_raw:
        head = json.loads(head_raw)
        last_id = rows[-1]["id"] if rows else 0
        if head["id"] > last_id or (rows and head["id"] == last_id and head["hash"] != prev):
            return _result(False, len(rows), last_id,
                           "Entries were removed from the end of the log.")

    if bad_sigs:
        # The chain is intact, but signed with a different key (e.g. the DB was
        # restored from a plain backup onto another PC) or re-hashed by hand.
        return _result(False, len(rows), bad_sigs[0],
                       f"{len(bad_sigs)} entries are not signed by this installation's key.",
                       chain_ok=True)
    return _result(True, len(rows), None, "All entries are intact and signed.")


def _result(ok: bool, total: int, first_bad_id, message: str, chain_ok: bool | None = None) -> dict:
    return {
        "ok": ok,
        "chain_ok": ok if chain_ok is None else chain_ok,
        "entries": total,
        "first_bad_id": first_bad_id,
        "message": message,
    }


def list_events(conn: sqlite3.Connection, entity: str | None = None, entity_id=None,
                limit: int = 200, offset: int = 0) -> list[dict]:
    sql = "SELECT id, ts, username, action, entity, entity_id, details, hash IS NOT NULL AS sealed FROM audit_log"
    where, params = [], []
    if entity:
        where.append("entity = ?")
        params.append(entity)
    if entity_id is not None:
        where.append("entity_id = ?")
        params.append(str(entity_id))
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params += [limit, offset]
    out = []
    for r in conn.execute(sql, params).fetchall():
        d = dict(r)
        d["details"] = json.loads(d["details"]) if d["details"] else None
        d["sealed"] = bool(d["sealed"])
        out.append(d)
    return out


# ── background sealer ──────────────────────────────────────────────────────

_wake = threading.Event()
_sealer_started = False
_sealer_lock = threading.Lock()


def _wake_sealer() -> None:
    _wake.set()


def start_sealer() -> None:
    global _sealer_started
    with _sealer_lock:
        if _sealer_started:
            return
        _sealer_started = True

    def _loop():
        while True:
            _wake.wait(timeout=30)
            _wake.clear()
            # Give the writer's transaction a moment to commit.
            threading.Event().wait(0.3)
            try:
                seal_pending()
            except Exception as e:  # never let the sealer die
                print(f"Audit sealer error: {e}", file=sys.stderr)

    threading.Thread(target=_loop, name="audit-sealer", daemon=True).start()
