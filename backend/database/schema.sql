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

