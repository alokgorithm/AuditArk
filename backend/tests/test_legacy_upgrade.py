"""Upgrading a database created by v2.0 (receipts.batch_id NOT NULL, edits referencing receipts)."""

import sqlite3

import pytest

import database.connection as connection
from database.init_db import init_db

V2_0_SCHEMA = """
CREATE TABLE batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, source_folder TEXT,
    receipt_count INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE vendors (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, normalized_name TEXT NOT NULL,
    canonical_name TEXT, aliases TEXT, account_no TEXT, ifsc TEXT, bank_name TEXT,
    default_amount REAL DEFAULT 0, remarks TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES batches(id),
    vendor TEXT, normalized_vendor TEXT, date TEXT, invoice_no TEXT,
    amount REAL, tax REAL, total REAL, category TEXT, hostel_no INTEGER,
    account_no TEXT, ifsc TEXT, remarks TEXT, confidence REAL,
    image_path TEXT, image_hash TEXT, status TEXT DEFAULT 'extracted',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE receipt_edits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_id INTEGER NOT NULL REFERENCES receipts(id),
    batch_id INTEGER, field_name TEXT NOT NULL, old_value TEXT, new_value TEXT,
    edited_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE staging_receipts (
    id INTEGER PRIMARY KEY, batch_id INTEGER, vendor TEXT, date TEXT, invoice_no TEXT,
    amount REAL, tax REAL, total REAL, hostel_no INTEGER, remarks TEXT,
    status TEXT DEFAULT 'pending', image_path TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    account_no TEXT, ifsc TEXT
);
INSERT INTO batches (id, name) VALUES (1, 'Demo batch');
INSERT INTO receipts (id, batch_id, vendor, total) VALUES (1, 1, 'PRAKASH BROS', 1180.0);
INSERT INTO receipts (id, batch_id, vendor, total) VALUES (2, 1, 'SHARMA STORE', 250.5);
INSERT INTO receipt_edits (receipt_id, batch_id, field_name, old_value, new_value)
    VALUES (1, 1, 'vendor', 'PARKASH', 'PRAKASH BROS');
"""


@pytest.fixture
def v2_0_db(tmp_path, monkeypatch):
    db = tmp_path / "receipts.db"
    conn = sqlite3.connect(db)
    conn.executescript(V2_0_SCHEMA)
    conn.close()
    monkeypatch.setattr(connection, "DB_PATH", db)
    return db


def test_init_db_upgrades_v2_0_database(v2_0_db):
    init_db()

    conn = sqlite3.connect(v2_0_db)
    try:
        cols = {row[1]: row for row in conn.execute("PRAGMA table_info(receipts)")}
        assert cols["batch_id"][3] == 0, "batch_id should now be nullable"
        assert "gstin" in cols and "extra_fields" in cols

        rows = conn.execute("SELECT id, vendor, total FROM receipts ORDER BY id").fetchall()
        assert rows == [(1, "PRAKASH BROS", 1180.0), (2, "SHARMA STORE", 250.5)]

        # Edit history survives and still points at a real receipt.
        assert conn.execute("SELECT receipt_id, new_value FROM receipt_edits").fetchall() == [(1, "PRAKASH BROS")]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_init_db_is_idempotent_after_upgrade(v2_0_db):
    init_db()
    init_db()
    conn = sqlite3.connect(v2_0_db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 2
    finally:
        conn.close()
