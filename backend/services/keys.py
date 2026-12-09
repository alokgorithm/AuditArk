"""Per-install secret keys, kept as files outside the database.

They live in DATA_DIR/keys, which plain backups do not include, so a copy of
the database alone is not enough to forge audit signatures. Encrypted backups
carry the keys (see secure_backup.py) so a restore on a new PC can still
verify old signatures.
"""

import os
import secrets
from pathlib import Path

from config import DATA_DIR

KEYS_DIR = DATA_DIR / "keys"


def _keys_dir() -> Path:
    KEYS_DIR.mkdir(parents=True, exist_ok=True)
    return KEYS_DIR


def key_path(name: str) -> Path:
    if not name.isidentifier():
        raise ValueError(f"Invalid key name: {name!r}")
    return _keys_dir() / f"{name}.key"


def get_or_create_key(name: str, nbytes: int = 32) -> bytes:
    """Return the named key, creating it (atomically) on first use."""
    path = key_path(name)
    if path.exists():
        data = bytes.fromhex(path.read_text(encoding="ascii").strip())
        if data:
            return data
    data = secrets.token_bytes(nbytes)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(data.hex(), encoding="ascii")
    try:
        # If another thread won the race, keep its key.
        if path.exists():
            tmp.unlink(missing_ok=True)
            return bytes.fromhex(path.read_text(encoding="ascii").strip())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return data


def read_text(name: str) -> str | None:
    path = _keys_dir() / name
    return path.read_text(encoding="utf-8") if path.exists() else None


def write_text(name: str, value: str) -> None:
    path = _keys_dir() / name
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(value, encoding="utf-8")
    os.replace(tmp, path)


def all_key_files() -> list[Path]:
    return sorted(p for p in _keys_dir().iterdir() if p.is_file() and not p.name.endswith(".tmp"))
