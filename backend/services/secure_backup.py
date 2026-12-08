"""Encrypted backups on a schedule, to a folder of the user's choice
(USB drive, network share, a synced OneDrive/Google Drive folder...).

File format (.aabak):
    b"AABAK1\\n"
    4-byte big-endian header length, header JSON:
        {"kdf": "scrypt", "n":..., "r":..., "p":..., "salt": hex, "chunk": bytes, "created_at", "version"}
    then chunks, each:  4-byte length | 12-byte nonce | AES-256-GCM ciphertext+tag
        AAD = header bytes | 8-byte chunk index | 1 byte "is last chunk"
The AAD ties every chunk to this file, its position and the end of the file,
so chunks can't be reordered, swapped between files, or cut off unnoticed.

The plaintext is a normal backup zip that also carries DATA_DIR/keys, so a
restore on another PC can still verify old audit-log signatures.

The key is derived from a password with scrypt. To run unattended, the
derived key (never the password) is kept in DATA_DIR/keys/backup.key, which
plain backups don't include. Restoring needs the password.
"""

import hashlib
import json
import os
import re
import secrets
import struct
import sys
import tempfile
import threading
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from database.connection import get_db
from services import backup_service, keys
from services.backup_service import BackupError
from services.settings_service import get_setting, set_setting

MAGIC = b"AABAK1\n"
CHUNK = 1024 * 1024
KDF = {"n": 2 ** 15, "r": 8, "p": 1}
KEY_FILE = "backup_key.json"
NAME_RE = re.compile(r"^auditark-secure-(\d{8}-\d{6})(-\d+)?\.aabak$")
DEFAULT_CONFIG = {"enabled": False, "folder": "", "interval_hours": 24, "keep": 10}

_lock = threading.Lock()


class SecureBackupError(BackupError):
    pass


# ── key handling ───────────────────────────────────────────────────────────

def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p,
                          maxmem=256 * 1024 * 1024, dklen=32)


def set_password(password: str) -> None:
    if len(password or "") < 8:
        raise SecureBackupError("Use a backup password of at least 8 characters.")
    salt = secrets.token_bytes(16)
    key = _derive(password, salt, **KDF)
    keys.write_text(KEY_FILE, json.dumps({"salt": salt.hex(), **KDF, "key": key.hex(),
                                          "set_at": datetime.now().isoformat(timespec="seconds")}))


def _stored_key() -> dict | None:
    raw = keys.read_text(KEY_FILE)
    return json.loads(raw) if raw else None


def password_set() -> bool:
    return _stored_key() is not None


# ── encrypt / decrypt ──────────────────────────────────────────────────────

def encrypt_file(src: Path, dest: Path, key: bytes, header: dict) -> None:
    header_bytes = json.dumps(header, sort_keys=True).encode("utf-8")
    aes = AESGCM(key)
    size = src.stat().st_size
    with open(src, "rb") as fin, open(dest, "wb") as fout:
        fout.write(MAGIC)
        fout.write(struct.pack(">I", len(header_bytes)))
        fout.write(header_bytes)
        index, done = 0, 0
        while True:
            block = fin.read(CHUNK)
            done += len(block)
            last = done >= size
            nonce = os.urandom(12)
            aad = header_bytes + struct.pack(">Q", index) + (b"\x01" if last else b"\x00")
            ct = aes.encrypt(nonce, block, aad)
            fout.write(struct.pack(">I", len(ct)) + nonce + ct)
            index += 1
            if last:
                break


def read_header(path: Path) -> tuple[dict, bytes]:
    with open(path, "rb") as f:
        if f.read(len(MAGIC)) != MAGIC:
            raise SecureBackupError("Not an AuditArk encrypted backup.")
        (n,) = struct.unpack(">I", f.read(4))
        if n > 64 * 1024:
            raise SecureBackupError("Backup header is damaged.")
        header_bytes = f.read(n)
    return json.loads(header_bytes), header_bytes


def decrypt_file(src: Path, dest: Path, password: str) -> dict:
    header, header_bytes = read_header(src)
    if header.get("kdf") != "scrypt":
        raise SecureBackupError("Unsupported backup encryption.")
    key = _derive(password, bytes.fromhex(header["salt"]), header["n"], header["r"], header["p"])
    aes = AESGCM(key)
    with open(src, "rb") as fin, open(dest, "wb") as fout:
        fin.seek(len(MAGIC) + 4 + len(header_bytes))
        index, saw_last = 0, False
        while True:
            raw_len = fin.read(4)
            if not raw_len:
                break
            if saw_last:
                raise SecureBackupError("Backup has data after its end marker; it may have been tampered with.")
            (n,) = struct.unpack(">I", raw_len)
            nonce, ct = fin.read(12), fin.read(n)
            if len(ct) != n:
                raise SecureBackupError("Backup file is cut short.")
            for last in (False, True):
                aad = header_bytes + struct.pack(">Q", index) + (b"\x01" if last else b"\x00")
                try:
                    fout.write(aes.decrypt(nonce, ct, aad))
                    saw_last = last
                    break
                except Exception:
                    continue
            else:
                if index == 0:
                    raise SecureBackupError("Wrong password, or the backup is damaged.")
                raise SecureBackupError("Backup is damaged or was modified.")
            index += 1
        if not saw_last:
            raise SecureBackupError("Backup file is cut short.")
    return header


# ── create / list / prune ──────────────────────────────────────────────────

def get_config(conn) -> dict:
    return {**DEFAULT_CONFIG, **(get_setting(conn, "secure_backup") or {})}


def save_config(conn, updates: dict) -> dict:
    cfg = get_config(conn)
    cfg.update({k: v for k, v in updates.items() if k in DEFAULT_CONFIG})
    cfg["interval_hours"] = max(1, int(cfg["interval_hours"]))
    cfg["keep"] = max(1, int(cfg["keep"]))
    if cfg["enabled"]:
        if not cfg["folder"] or not Path(cfg["folder"]).is_dir():
            raise SecureBackupError("Choose an existing folder for encrypted backups.")
        if not password_set():
            raise SecureBackupError("Set a backup password first.")
    set_setting(conn, "secure_backup", cfg)
    return cfg


def get_state(conn) -> dict:
    return get_setting(conn, "secure_backup_state") or {}


def _set_state(**kv) -> None:
    with get_db() as conn:
        st = get_state(conn)
        st.update(kv)
        set_setting(conn, "secure_backup_state", st)


def list_files(folder: str) -> list[dict]:
    root = Path(folder or "")
    if not root.is_dir():
        return []
    out = []
    for p in root.iterdir():
        m = NAME_RE.match(p.name)
        if m and p.is_file():
            out.append({"name": p.name, "path": str(p), "size_bytes": p.stat().st_size,
                        "created_at": datetime.strptime(m.group(1), "%Y%m%d-%H%M%S").isoformat()})
    return sorted(out, key=lambda b: b["created_at"], reverse=True)


def create(folder: str | None = None) -> dict:
    """Write one encrypted backup now. Uses the configured folder unless given."""
    with _lock:
        stored = _stored_key()
        if not stored:
            raise SecureBackupError("Set a backup password first.")
        with get_db() as conn:
            cfg = get_config(conn)
        target_dir = Path(folder or cfg["folder"] or "")
        if not target_dir.is_dir():
            raise SecureBackupError(f"Backup folder not found: {target_dir}")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        name = f"auditark-secure-{stamp}.aabak"
        n = 1
        while (target_dir / name).exists():
            name = f"auditark-secure-{stamp}-{n}.aabak"
            n += 1
        header = {"kdf": "scrypt", "n": stored["n"], "r": stored["r"], "p": stored["p"],
                  "salt": stored["salt"], "chunk": CHUNK, "version": backup_service.APP_VERSION,
                  "created_at": datetime.now().isoformat(timespec="seconds")}
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "backup.zip"
            manifest = backup_service.write_backup_zip(plain, "secure", include_keys=True)
            partial = target_dir / (name + ".partial")
            try:
                encrypt_file(plain, partial, bytes.fromhex(stored["key"]), header)
                partial.replace(target_dir / name)
            finally:
                partial.unlink(missing_ok=True)
        _prune(target_dir, cfg["keep"])
        info = {"name": name, "path": str(target_dir / name),
                "size_bytes": (target_dir / name).stat().st_size, "counts": manifest["counts"]}
        _set_state(last_run=datetime.now().isoformat(timespec="seconds"), last_file=info["path"],
                   last_error=None)
        return info


def _prune(folder: Path, keep: int) -> None:
    for old in list_files(str(folder))[keep:]:
        Path(old["path"]).unlink(missing_ok=True)


def restore(path: str, password: str) -> dict:
    src = Path(path)
    if not src.is_file():
        raise SecureBackupError("Backup file not found.")
    with tempfile.TemporaryDirectory() as tmp:
        plain = Path(tmp) / "restore.zip"
        decrypt_file(src, plain, password)
        return backup_service.restore_backup(plain, allow_keys=True, display_name=src.name)


# ── scheduler ──────────────────────────────────────────────────────────────

_sched: threading.Thread | None = None
_sched_lock = threading.Lock()


def due(conn) -> bool:
    cfg = get_config(conn)
    if not cfg["enabled"] or not cfg["folder"]:
        return False
    last = get_state(conn).get("last_run")
    if not last:
        return True
    return datetime.now() - datetime.fromisoformat(last) >= timedelta(hours=cfg["interval_hours"])


def _loop() -> None:
    stop = threading.Event()
    while True:
        try:
            with get_db() as conn:
                run = due(conn)
            if run:
                create()
        except Exception as e:
            print(f"Scheduled encrypted backup failed: {e}", file=sys.stderr)
            try:
                _set_state(last_error=str(e), last_error_at=datetime.now().isoformat(timespec="seconds"))
            except Exception:
                pass
        stop.wait(600)  # check every 10 minutes


def start_scheduler() -> None:
    global _sched
    with _sched_lock:
        if _sched and _sched.is_alive():
            return
        _sched = threading.Thread(target=_loop, name="secure-backup", daemon=True)
        _sched.start()
