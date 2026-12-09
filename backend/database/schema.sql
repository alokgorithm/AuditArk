-- AuditArk - Database Schema
-- SQLite with WAL mode

CREATE TABLE IF NOT EXISTS batches (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    source_folder   TEXT,
    receipt_count   INTEGER DEFAULT 0,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS vendors (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    canonical_name  TEXT,
    aliases         TEXT,            -- JSON array of known aliases (legacy compatibility)
    account_no      TEXT,
    ifsc            TEXT,
    bank_name       TEXT,
    default_amount  REAL DEFAULT 0,
    remarks         TEXT,
    default_category  TEXT,          -- applied to new receipts from this vendor
    default_hostel_no INTEGER,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_vendor_normalized ON vendors(normalized_name);

CREATE TABLE IF NOT EXISTS receipts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id        INTEGER REFERENCES batches(id) ON DELETE SET NULL,
    vendor          TEXT,
    normalized_vendor TEXT,
    date            TEXT,            -- ISO format YYYY-MM-DD
    invoice_no      TEXT,
    amount          REAL,            -- subtotal before tax
    tax             REAL,            -- total tax/GST
    total           REAL,            -- grand total
    category        TEXT,
    hostel_no       INTEGER,
    account_no      TEXT,
    ifsc            TEXT,
    remarks         TEXT,
    confidence      REAL,
    image_path      TEXT,
    image_hash      TEXT,            -- SHA256 hash for duplicate detection
    status          TEXT DEFAULT 'extracted', -- pending, processing, extracted, reviewed, locked
    gstin           TEXT,
    pan             TEXT,
    currency        TEXT,
    payment_method  TEXT,
    due_date        TEXT,
    discount        REAL,
    po_number       TEXT,
    place_of_supply TEXT,
    extra_fields    TEXT,            -- JSON blob for rarely-used fields
    field_confidence TEXT,           -- JSON {field: 0..1} from OCR
    ocr_text        TEXT,            -- raw OCR text, for full-text search
    paid_at         TEXT,            -- YYYY-MM-DD the bill was paid; NULL = unpaid
    reviewed_by     TEXT,            -- who marked it reviewed (two-person rule)
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_receipts_vendor ON receipts(normalized_vendor);
CREATE INDEX IF NOT EXISTS idx_receipts_date ON receipts(date);
CREATE INDEX IF NOT EXISTS idx_receipts_hostel ON receipts(hostel_no);
CREATE INDEX IF NOT EXISTS idx_receipts_batch ON receipts(batch_id);
CREATE INDEX IF NOT EXISTS idx_receipts_hash ON receipts(image_hash);

CREATE TABLE IF NOT EXISTS receipt_edits (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_id      INTEGER NOT NULL REFERENCES receipts(id),
    batch_id        INTEGER,
    field_name      TEXT NOT NULL,
    old_value       TEXT,
    new_value       TEXT,
    edited_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging_receipts (
    id              INTEGER PRIMARY KEY,
    batch_id        INTEGER,
    vendor          TEXT,
    date            TEXT,
    invoice_no      TEXT,
    amount          REAL,
    tax             REAL,
    total           REAL,
    hostel_no       INTEGER,
    account_no      TEXT,
    ifsc            TEXT,
    remarks         TEXT,
    status          TEXT DEFAULT 'pending',
    image_path      TEXT,
    gstin           TEXT,
    pan             TEXT,
    currency        TEXT,
    payment_method  TEXT,
    due_date        TEXT,
    discount        REAL,
    po_number       TEXT,
    place_of_supply TEXT,
    extra_fields    TEXT,
    confidence      REAL,
    field_confidence TEXT,
    ocr_text        TEXT,
    image_hash      TEXT,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_staging_batch ON staging_receipts(batch_id);

CREATE TABLE IF NOT EXISTS user_settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS export_templates (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    template_name           TEXT NOT NULL,
    template_type           TEXT NOT NULL DEFAULT 'both'
                            CHECK(template_type IN ('pdf', 'excel', 'both')),

    -- Header Section (Customizable)
    logo_path               TEXT,
    logo_position           TEXT DEFAULT 'top-left'
                            CHECK(logo_position IN ('top-left','top-center','top-right')),
    header_text             TEXT,
    sub_header              TEXT,
    header_alignment        TEXT DEFAULT 'center'
                            CHECK(header_alignment IN ('left','center','right')),
    header_height           INTEGER DEFAULT 60, -- Customizable header spacing
    header_show_line        INTEGER DEFAULT 1,  -- Line decoration below header

    -- Background Watermark Section
    watermark_type          TEXT DEFAULT 'none' CHECK(watermark_type IN ('none', 'text', 'image')),
    watermark_text          TEXT,
    watermark_image_path    TEXT,
    watermark_opacity       REAL DEFAULT 0.15,  -- Transparency level (0.0 to 1.0)
    watermark_rotation      INTEGER DEFAULT 45, -- Angle of text watermark rotation (degrees)

    -- Certification Block
    certification_text      TEXT,
    certification_position  TEXT DEFAULT 'before_table'
                            CHECK(certification_position IN ('before_table','after_table','bottom')),

    -- Footer (Customizable)
    footer_text             TEXT,
    footer_page_numbers     INTEGER DEFAULT 1,
    footer_alignment        TEXT DEFAULT 'center'
                            CHECK(footer_alignment IN ('left','center','right')),
    footer_height           INTEGER DEFAULT 40, -- Customizable footer spacing

    -- Table Configuration (JSON representing dynamic selected columns)
    table_columns_json      TEXT NOT NULL, -- e.g., [{"field": "date", "label": "Date", "width_pct": 15, "align": "center", "format": "date"}]
    show_row_numbers        INTEGER DEFAULT 1,

    -- Signatures (JSON array)
    signatures_json         TEXT DEFAULT '[]',

    -- Theme / Styling
    primary_color           TEXT DEFAULT '#1F4E79',
    font_family             TEXT DEFAULT 'Helvetica',
    font_size               INTEGER DEFAULT 11,

    -- Custom layout columns
    logo_layout             TEXT DEFAULT 'stacked' CHECK(logo_layout IN ('stacked', 'parallel')),
    logo_width              INTEGER DEFAULT 80,
    is_double_page          INTEGER DEFAULT 0,
    layout                  TEXT DEFAULT 'table',  -- 'table' | 'voucher'
    voucher_json            TEXT,                  -- voucher settings (see services/voucher_service.py)
    category                TEXT DEFAULT 'statements', -- gallery filter: vouchers, registers, gst, statements, claims, hostel
    source_file             TEXT,                  -- layout 'excel_file': the user's own .xlsx form (/data/excel_templates/...)

    -- Management
    is_default              INTEGER DEFAULT 0,
    is_system               INTEGER DEFAULT 0,
    created_at              TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at              TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS export_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    template_id     INTEGER REFERENCES export_templates(id),
    export_format   TEXT NOT NULL CHECK(export_format IN ('pdf', 'excel')),
    filters_json    TEXT,
    receipt_count   INTEGER,
    file_path       TEXT,
    exported_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);



-- ── 2.2: OCR queue ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ocr_jobs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id      INTEGER REFERENCES batches(id) ON DELETE CASCADE,
    filename      TEXT NOT NULL,          -- original name, for display
    file_path     TEXT NOT NULL,          -- relative to DATA_DIR (queue/...)
    source        TEXT NOT NULL DEFAULT 'upload',  -- upload | watch
    status        TEXT NOT NULL DEFAULT 'queued',  -- queued | running | done | failed | duplicate | cancelled
    error         TEXT,
    receipt_id    INTEGER,
    draft_id      INTEGER,                -- staging_receipts row it became
    attempts      INTEGER NOT NULL DEFAULT 0,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    started_at    TIMESTAMP,
    finished_at   TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_ocr_jobs_status ON ocr_jobs(status);
CREATE INDEX IF NOT EXISTS idx_ocr_jobs_batch ON ocr_jobs(batch_id);

-- ── 2.2: watch folder ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS watch_imports (
    path          TEXT PRIMARY KEY,       -- absolute path of the imported file
    size          INTEGER NOT NULL,
    mtime         REAL NOT NULL,
    job_id        INTEGER,
    imported_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ── 2.2: budgets ──────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS budgets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    scope         TEXT NOT NULL CHECK(scope IN ('overall', 'hostel', 'category')),
    scope_value   TEXT,                   -- hostel number / category name; NULL for overall
    monthly_limit REAL NOT NULL CHECK(monthly_limit > 0),
    warn_pct      INTEGER NOT NULL DEFAULT 80,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(scope, scope_value)
);

-- ── 2.2: users and the signed audit log ──────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name  TEXT,
    role          TEXT NOT NULL CHECK(role IN ('admin', 'entry', 'reviewer', 'auditor')),
    password_hash TEXT NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS audit_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT NOT NULL,
    username      TEXT,
    action        TEXT NOT NULL,          -- create | edit | status | delete | login | ...
    entity        TEXT NOT NULL,          -- receipt | batch | vendor | user | backup | ...
    entity_id     TEXT,
    details       TEXT,                   -- canonical JSON
    -- Filled in shortly after the row is written, strictly in id order, by
    -- audit_service's sealer (so concurrent writers can't fork the chain).
    prev_hash     TEXT,
    hash          TEXT,                   -- sha256(prev_hash | row) : the chain
    sig           TEXT                    -- HMAC(install key, hash) : the signature
);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log(entity, entity_id);

-- ── 2.2: full-text search over receipts (external-content FTS5) ──────────
CREATE VIRTUAL TABLE IF NOT EXISTS receipts_fts USING fts5(
    vendor, invoice_no, remarks, category, gstin, ocr_text,
    content='receipts', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS receipts_fts_ai AFTER INSERT ON receipts BEGIN
    INSERT INTO receipts_fts(rowid, vendor, invoice_no, remarks, category, gstin, ocr_text)
    VALUES (new.id, new.vendor, new.invoice_no, new.remarks, new.category, new.gstin, new.ocr_text);
END;
CREATE TRIGGER IF NOT EXISTS receipts_fts_ad AFTER DELETE ON receipts BEGIN
    INSERT INTO receipts_fts(receipts_fts, rowid, vendor, invoice_no, remarks, category, gstin, ocr_text)
    VALUES ('delete', old.id, old.vendor, old.invoice_no, old.remarks, old.category, old.gstin, old.ocr_text);
END;
CREATE TRIGGER IF NOT EXISTS receipts_fts_au AFTER UPDATE ON receipts BEGIN
    INSERT INTO receipts_fts(receipts_fts, rowid, vendor, invoice_no, remarks, category, gstin, ocr_text)
    VALUES ('delete', old.id, old.vendor, old.invoice_no, old.remarks, old.category, old.gstin, old.ocr_text);
    INSERT INTO receipts_fts(rowid, vendor, invoice_no, remarks, category, gstin, ocr_text)
    VALUES (new.id, new.vendor, new.invoice_no, new.remarks, new.category, new.gstin, new.ocr_text);
END;
