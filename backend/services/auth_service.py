"""Users, roles and login sessions.

Until the first user is created the app runs in single-user mode: no login,
everything allowed, exactly as before. Creating the first user (always an
admin) switches logins on.

Roles:
  admin     everything, including users, settings, backups and the license
  reviewer  enter and edit receipts, mark them reviewed, delete, budgets
  entry     enter and edit receipts (not reviewed/locked ones' status)
  auditor   read everything, export, lock/unlock receipts, verify the audit log;
            cannot change receipt data
"""

import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass

from services import keys

ROLES = ("admin", "reviewer", "entry", "auditor")
SESSION_TTL = 12 * 3600          # sliding: renewed on every request
_SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{2,32}$")
_RECOVERY_FILE = "admin_recovery.hash"


class AuthError(ValueError):
    pass


# ── passwords ──────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${dk.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        algo, salt_hex, dk_hex = stored.split("$")
    except ValueError:
        return False
    if algo != "scrypt":
        return False
    dk = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), **_SCRYPT)
    return hmac.compare_digest(dk.hex(), dk_hex)


def validate_password(password: str) -> None:
    if len(password or "") < 6:
        raise AuthError("Password must be at least 6 characters.")


# ── users ──────────────────────────────────────────────────────────────────

_users_exist_cache: bool | None = None
_cache_lock = threading.Lock()


def users_exist(conn: sqlite3.Connection) -> bool:
    global _users_exist_cache
    with _cache_lock:
        if _users_exist_cache is None:
            _users_exist_cache = conn.execute(
                "SELECT 1 FROM users WHERE active = 1 LIMIT 1"
            ).fetchone() is not None
        return _users_exist_cache


def login_required() -> bool:
    """users_exist() without opening a connection on the hot path."""
    cached = _users_exist_cache
    if cached is not None:
        return cached
    from database.connection import get_connection
    conn = get_connection()
    try:
        return users_exist(conn)
    finally:
        conn.close()


def invalidate_cache() -> None:
    global _users_exist_cache
    with _cache_lock:
        _users_exist_cache = None


def _public(row) -> dict:
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"] or row["username"],
        "role": row["role"],
        "active": bool(row["active"]),
        "created_at": row["created_at"],
        "last_login_at": row["last_login_at"],
    }


def list_users(conn: sqlite3.Connection) -> list[dict]:
    return [_public(r) for r in conn.execute("SELECT * FROM users ORDER BY username").fetchall()]


def create_user(conn: sqlite3.Connection, username: str, password: str, role: str,
                display_name: str | None = None) -> tuple[dict, str | None]:
    """Create a user. The very first user must be an admin and gets a recovery code
    (returned once, never stored in plain text)."""
    username = (username or "").strip()
    if not _USERNAME_RE.match(username):
        raise AuthError("Username: 2-32 letters, digits, dot, dash or underscore.")
    if role not in ROLES:
        raise AuthError(f"Unknown role: {role}")
    validate_password(password)
    first = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    if first and role != "admin":
        raise AuthError("The first user must be an admin.")
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise AuthError("That username is taken.")
    conn.execute(
        "INSERT INTO users (username, display_name, role, password_hash) VALUES (?, ?, ?, ?)",
        (username, (display_name or "").strip() or None, role, hash_password(password)),
    )
    row = conn.execute("SELECT * FROM users WHERE id = last_insert_rowid()").fetchone()
    invalidate_cache()
    recovery = None
    if first:
        recovery = new_recovery_code()
    return _public(row), recovery


def new_recovery_code() -> str:
    """Issue a fresh admin recovery code; only its hash is kept (outside the DB)."""
    code = "-".join(secrets.token_hex(2).upper() for _ in range(5))
    keys.write_text(_RECOVERY_FILE, hash_password(code))
    return code


def update_user(conn: sqlite3.Connection, user_id: int, *, role: str | None = None,
                display_name: str | None = None, active: bool | None = None,
                password: str | None = None) -> dict:
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        raise AuthError("User not found.")
    if role is not None and role not in ROLES:
        raise AuthError(f"Unknown role: {role}")
    # Never leave the app without an active admin.
    demoting = (role is not None and role != "admin") or active is False
    if row["role"] == "admin" and demoting:
        admins = conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1 AND id != ?", (user_id,)
        ).fetchone()[0]
        if admins == 0:
            raise AuthError("Keep at least one active admin.")
    if role is not None:
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
    if display_name is not None:
        conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (display_name.strip() or None, user_id))
    if active is not None:
        conn.execute("UPDATE users SET active = ? WHERE id = ?", (1 if active else 0, user_id))
        if not active:
            drop_sessions_for(row["username"])
    if password is not None:
        validate_password(password)
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(password), user_id))
        drop_sessions_for(row["username"])
    invalidate_cache()
    return _public(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> dict:
    row = conn.execute(
        "SELECT * FROM users WHERE username = ? AND active = 1", ((username or "").strip(),)
    ).fetchone()
    # Hash anyway when the user is unknown, so timing doesn't reveal usernames.
    ok = check_password(password or "", row["password_hash"] if row else hash_password("x"))
    if not row or not ok:
        raise AuthError("Wrong username or password.")
    conn.execute("UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE id = ?", (row["id"],))
    return _public(row)


def recover_admin(conn: sqlite3.Connection, code: str, username: str, new_password: str) -> dict:
    stored = keys.read_text(_RECOVERY_FILE)
    if not stored or not check_password((code or "").strip().upper(), stored):
        raise AuthError("That recovery code is not valid.")
    row = conn.execute(
        "SELECT * FROM users WHERE username = ? AND role = 'admin'", ((username or "").strip(),)
    ).fetchone()
    if not row:
        raise AuthError("No admin with that username.")
    user = update_user(conn, row["id"], password=new_password, active=True)
    return user


# ── sessions (in memory: a backend restart signs everyone out) ────────────

@dataclass
class Session:
    username: str
    role: str
    expires: float


_sessions: dict[str, Session] = {}
_sessions_lock = threading.Lock()


def start_session(user: dict) -> str:
    token = secrets.token_urlsafe(32)
    with _sessions_lock:
        _sessions[token] = Session(user["username"], user["role"], time.time() + SESSION_TTL)
    return token


def get_session(token: str | None) -> Session | None:
    if not token:
        return None
    with _sessions_lock:
        s = _sessions.get(token)
        if not s:
            return None
        if s.expires < time.time():
            _sessions.pop(token, None)
            return None
        s.expires = time.time() + SESSION_TTL
        return s


def end_session(token: str | None) -> None:
    with _sessions_lock:
        _sessions.pop(token or "", None)


def drop_sessions_for(username: str) -> None:
    with _sessions_lock:
        for t in [t for t, s in _sessions.items() if s.username.lower() == username.lower()]:
            _sessions.pop(t, None)


def refresh_roles(conn: sqlite3.Connection) -> None:
    """Apply role changes to live sessions."""
    roles = {r["username"].lower(): r["role"] for r in conn.execute("SELECT username, role FROM users")}
    with _sessions_lock:
        for s in _sessions.values():
            if s.username.lower() in roles:
                s.role = roles[s.username.lower()]


# ── permissions ────────────────────────────────────────────────────────────

ALL = set(ROLES)
WRITERS = {"admin", "reviewer", "entry"}

# (method or "*", path regex, allowed roles). First match wins; anything not
# listed falls back to: reads -> everyone, writes -> WRITERS.
_RULES: list[tuple[str, re.Pattern, set[str]]] = [
    ("*", re.compile(r"^/api/auth/"), ALL),
    ("*", re.compile(r"^/api/users"), {"admin"}),
    ("GET", re.compile(r"^/api/backups"), {"admin", "auditor"}),
    ("*", re.compile(r"^/api/backups"), {"admin"}),
    ("GET", re.compile(r"^/api/secure-backups"), {"admin", "auditor"}),
    ("*", re.compile(r"^/api/secure-backups"), {"admin"}),
    ("GET", re.compile(r"^/api/license"), ALL),   # the sidebar shows trial status
    ("*", re.compile(r"^/api/license"), {"admin"}),
    ("GET", re.compile(r"^/api/audit"), {"admin", "auditor", "reviewer"}),
    ("*", re.compile(r"^/api/audit"), {"admin", "auditor"}),
    # Status changes are checked per target status inside the route.
    ("PATCH", re.compile(r"^/api/receipts/\d+/status$"), ALL),
    ("POST", re.compile(r"^/api/receipts/bulk-status$"), ALL),
    ("DELETE", re.compile(r"^/api/receipts"), {"admin", "reviewer"}),
    ("POST", re.compile(r"^/api/receipts/bulk-delete$"), {"admin", "reviewer"}),
    ("DELETE", re.compile(r"^/api/batches/\d+$"), {"admin", "reviewer"}),
    ("GET", re.compile(r"^/api/finance"), ALL),
    ("PUT", re.compile(r"^/api/finance/settings"), {"admin"}),
    ("POST", re.compile(r"^/api/finance/months/[^/]+/close$"), {"admin", "auditor"}),
    ("POST", re.compile(r"^/api/finance/months/[^/]+/reopen$"), {"admin"}),
    ("GET", re.compile(r"^/api/budgets"), ALL),
    ("*", re.compile(r"^/api/budgets"), {"admin", "reviewer"}),
    ("PUT", re.compile(r"^/api/watch"), {"admin"}),
    ("PUT", re.compile(r"^/api/settings"), {"admin"}),
    ("POST", re.compile(r"^/api/settings"), {"admin"}),
    # Exports only read data, so auditors may export.
    ("*", re.compile(r"^/api/exports"), ALL),
    ("*", re.compile(r"^/api/validate"), ALL),
    ("*", re.compile(r"^/api/search"), ALL),
]


def allowed(role: str, method: str, path: str) -> bool:
    for m, pattern, roles in _RULES:
        if (m == "*" or m == method) and pattern.search(path):
            return role in roles
    if method in ("GET", "HEAD", "OPTIONS"):
        return True
    return role in WRITERS


# Receipt status transitions by role.
STATUS_ROLES = {
    "pending": {"admin", "reviewer", "entry"},
    "extracted": {"admin", "reviewer", "entry"},
    "reviewed": {"admin", "reviewer"},
    "locked": {"admin", "auditor"},
}


def can_set_status(role: str, current: str | None, target: str) -> bool:
    if target not in STATUS_ROLES:
        return False
    if current == "locked" and role not in {"admin", "auditor"}:
        return False  # only auditors/admins unlock
    return role in STATUS_ROLES[target]
