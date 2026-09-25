"""Audit C2: the database must live in the data folder, not the install folder."""

import sqlite3
from pathlib import Path

import config
from database.connection import migrate_legacy_db
from tests.conftest import TEST_DATA_DIR


def test_db_path_is_inside_data_dir():
    assert config.DB_PATH.parent == Path(TEST_DATA_DIR)


def _make_db(path: Path, value: str):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (v TEXT)")
    conn.execute("INSERT INTO t VALUES (?)", (value,))
    conn.commit()
    conn.close()


def _read(path: Path) -> str:
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT v FROM t").fetchone()[0]
    finally:
        conn.close()


def test_legacy_db_is_copied_when_new_location_empty(tmp_path):
    legacy = tmp_path / "install" / "receipts.db"
    legacy.parent.mkdir()
    _make_db(legacy, "old-ledger")
    new = tmp_path / "data" / "receipts.db"
    new.parent.mkdir()

    assert migrate_legacy_db(new, legacy) is True
    assert _read(new) == "old-ledger"
    assert legacy.exists(), "original must be kept as a safety copy"


def test_existing_db_is_never_overwritten(tmp_path):
    legacy = tmp_path / "legacy.db"
    new = tmp_path / "new.db"
    _make_db(legacy, "old")
    _make_db(new, "current")

    assert migrate_legacy_db(new, legacy) is False
    assert _read(new) == "current"


def test_no_legacy_db_is_a_no_op(tmp_path):
    assert migrate_legacy_db(tmp_path / "new.db", tmp_path / "missing.db") is False
    assert migrate_legacy_db(tmp_path / "new.db", None) is False
