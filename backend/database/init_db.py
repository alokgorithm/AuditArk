"""Initialize the database by running schema.sql + migrations."""

import re
import json
from pathlib import Path
from database.connection import get_db, migrate_legacy_db

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def init_db():
    """Create all tables and indexes if they don't exist, then run migrations."""
    migrate_legacy_db()
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")

    with get_db() as conn:
        # Run migrations FIRST to add missing columns before schema.sql
        # tries to create indexes on them
        _run_migrations(conn)
        _v22_migrations(conn)

        # Now run schema.sql — CREATE TABLE IF NOT EXISTS is safe,
        # and CREATE INDEX IF NOT EXISTS now works because columns exist
        conn.executescript(schema_sql)
        _sync_fts(conn)
        _repair_dates(conn)

        # Seed default settings if not present
        _seed_default_settings(conn)

        # Seed system templates if not present
        _seed_system_templates(conn)
        _upgrade_system_templates(conn)
        _seed_voucher_template(conn)

    print("Database initialized.")


def init_database():
    """Backward-compatible alias used by existing imports."""
    init_db()


def _seed_default_settings(conn):
    """Insert default field configuration if not already set."""
    row = conn.execute("SELECT key FROM user_settings WHERE key = 'field_config'").fetchone()
    if not row:
        default_config = {
            "active_fields": [
                "vendor_name", "invoice_number", "date", "grand_total",
                "sub_total", "total_tax", "gstin", "currency"
            ],
            "table_columns": [
                "date", "vendor", "invoice_no", "hostel_no",
                "amount", "tax", "total", "category", "status"
            ],
            "detail_fields": [
                "vendor", "date", "invoice_no", "hostel_no",
                "amount", "tax", "total", "category",
                "account_no", "ifsc", "remarks"
            ],
            "export_columns": [
                "date", "vendor", "invoice_no", "amount", "tax", "total",
                "category", "gstin", "currency"
            ]
        }
        conn.execute(
            "INSERT INTO user_settings (key, value) VALUES (?, ?)",
            ("field_config", json.dumps(default_config)),
        )
        print("  Seeded default field configuration.")


def _run_migrations(conn):
    """Add columns that may be missing from older schemas."""
    # Check if the receipts table exists at all
    table_exists = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='receipts'"
    ).fetchone()[0]

    if not table_exists:
        # Fresh install — schema.sql will create everything
        return

    existing = {row[1] for row in conn.execute("PRAGMA table_info(receipts)").fetchall()}

    if "status" not in existing:
        conn.execute("ALTER TABLE receipts ADD COLUMN status TEXT DEFAULT 'extracted'")
        print("  Migration: added 'status' column")

    if "image_hash" not in existing:
        conn.execute("ALTER TABLE receipts ADD COLUMN image_hash TEXT")
        print("  Migration: added 'image_hash' column")

    # New columns for bill_extractor integration
    new_receipt_columns = {
        "gstin": "TEXT",
        "pan": "TEXT",
        "currency": "TEXT",
        "payment_method": "TEXT",
        "due_date": "TEXT",
        "discount": "REAL",
        "po_number": "TEXT",
        "place_of_supply": "TEXT",
        "extra_fields": "TEXT",
    }

    for col_name, col_type in new_receipt_columns.items():
        if col_name not in existing:
            conn.execute(f"ALTER TABLE receipts ADD COLUMN {col_name} {col_type}")
            print(f"  Migration: added '{col_name}' column to receipts")

    # Staging receipts migrations
    staging_exists = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='staging_receipts'"
    ).fetchone()[0]

    if staging_exists:
        staging_cols = {row[1] for row in conn.execute("PRAGMA table_info(staging_receipts)").fetchall()}
        for col_name, col_type in new_receipt_columns.items():
            if col_name not in staging_cols:
                conn.execute(f"ALTER TABLE staging_receipts ADD COLUMN {col_name} {col_type}")
                print(f"  Migration: added '{col_name}' column to staging_receipts")

    # Vendor table migrations for Phase 10 vendor management
    vendor_exists = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='vendors'"
    ).fetchone()[0]

    if vendor_exists:
        vendor_columns = {row[1] for row in conn.execute("PRAGMA table_info(vendors)").fetchall()}

        if "name" not in vendor_columns:
            conn.execute("ALTER TABLE vendors ADD COLUMN name TEXT")
            print("  Migration: added 'name' column to vendors")

        if "normalized_name" not in vendor_columns:
            conn.execute("ALTER TABLE vendors ADD COLUMN normalized_name TEXT")
            print("  Migration: added 'normalized_name' column to vendors")

        if "canonical_name" not in vendor_columns:
            conn.execute("ALTER TABLE vendors ADD COLUMN canonical_name TEXT")
            print("  Migration: added 'canonical_name' column to vendors")

        if "aliases" not in vendor_columns:
            conn.execute("ALTER TABLE vendors ADD COLUMN aliases TEXT")
            print("  Migration: added 'aliases' column to vendors")

        if "bank_name" not in vendor_columns:
            conn.execute("ALTER TABLE vendors ADD COLUMN bank_name TEXT")
            print("  Migration: added 'bank_name' column to vendors")

        if "default_amount" not in vendor_columns:
            conn.execute("ALTER TABLE vendors ADD COLUMN default_amount REAL DEFAULT 0")
            print("  Migration: added 'default_amount' column to vendors")

        if "remarks" not in vendor_columns:
            conn.execute("ALTER TABLE vendors ADD COLUMN remarks TEXT")
            print("  Migration: added 'remarks' column to vendors")

        if "created_at" not in vendor_columns:
            conn.execute("ALTER TABLE vendors ADD COLUMN created_at TIMESTAMP")
            print("  Migration: added 'created_at' column to vendors")

        if "updated_at" not in vendor_columns:
            conn.execute("ALTER TABLE vendors ADD COLUMN updated_at TIMESTAMP")
            print("  Migration: added 'updated_at' column to vendors")

        conn.execute(
            "UPDATE vendors SET name = COALESCE(NULLIF(name, ''), canonical_name, normalized_name) "
            "WHERE name IS NULL OR name = ''"
        )
        conn.execute(
            "UPDATE vendors SET normalized_name = COALESCE(NULLIF(normalized_name, ''), canonical_name, UPPER(TRIM(name))) "
            "WHERE normalized_name IS NULL OR normalized_name = ''"
        )
        conn.execute(
            "UPDATE vendors SET canonical_name = COALESCE(NULLIF(canonical_name, ''), normalized_name) "
            "WHERE canonical_name IS NULL OR canonical_name = ''"
        )
        conn.execute(
            "UPDATE vendors SET created_at = COALESCE(created_at, CURRENT_TIMESTAMP), "
            "updated_at = COALESCE(updated_at, CURRENT_TIMESTAMP)"
        )

        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_vendor_normalized ON vendors(normalized_name)"
        )

    # --- Staging receipts: add confidence column ---
    if staging_exists:
        staging_cols2 = {row[1] for row in conn.execute("PRAGMA table_info(staging_receipts)").fetchall()}
        if "confidence" not in staging_cols2:
            conn.execute("ALTER TABLE staging_receipts ADD COLUMN confidence REAL")
            print("  Migration: added 'confidence' column to staging_receipts")

    # --- Receipts: make batch_id nullable (remove NOT NULL constraint) ---
    if table_exists:
        col_info = conn.execute("PRAGMA table_info(receipts)").fetchall()
        batch_col = next((c for c in col_info if c[1] == "batch_id"), None)
        if batch_col and batch_col[3] == 1:  # notnull == 1 means NOT NULL is set
            print("  Migration: making receipts.batch_id nullable...")
            # Get all current column names
            col_names = [c[1] for c in col_info]
            col_list = ", ".join(col_names)

            # PRAGMA foreign_keys is a no-op inside a transaction, and the
            # ALTERs above have opened one. Commit first, or DROP TABLE below
            # fails because receipt_edits references receipts.
            conn.commit()
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.execute(f"""
                CREATE TABLE receipts_new (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id        INTEGER REFERENCES batches(id) ON DELETE SET NULL,
                    vendor          TEXT,
                    normalized_vendor TEXT,
                    date            TEXT,
                    invoice_no      TEXT,
                    amount          REAL,
                    tax             REAL,
                    total           REAL,
                    category        TEXT,
                    hostel_no       INTEGER,
                    account_no      TEXT,
                    ifsc            TEXT,
                    remarks         TEXT,
                    confidence      REAL,
                    image_path      TEXT,
                    image_hash      TEXT,
                    status          TEXT DEFAULT 'extracted',
                    gstin           TEXT,
                    pan             TEXT,
                    currency        TEXT,
                    payment_method  TEXT,
                    due_date        TEXT,
                    discount        REAL,
                    po_number       TEXT,
                    place_of_supply TEXT,
                    extra_fields    TEXT,
                    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Copy data — only copy columns that exist in both old and new
            new_cols = {c[1] for c in conn.execute("PRAGMA table_info(receipts_new)").fetchall()}
            shared = [c for c in col_names if c in new_cols]
            shared_list = ", ".join(shared)
            conn.execute(f"INSERT INTO receipts_new ({shared_list}) SELECT {shared_list} FROM receipts")
            conn.execute("DROP TABLE receipts")
            conn.execute("ALTER TABLE receipts_new RENAME TO receipts")

            # Recreate indexes
            conn.execute("CREATE INDEX IF NOT EXISTS idx_receipts_vendor ON receipts(normalized_vendor)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_receipts_date ON receipts(date)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_receipts_hostel ON receipts(hostel_no)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_receipts_batch ON receipts(batch_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_receipts_hash ON receipts(image_hash)")

            conn.commit()
            conn.execute("PRAGMA foreign_keys=ON")
            print("  Migration: receipts.batch_id is now nullable with ON DELETE SET NULL")

    # Clean up corrupt empty-bytes image hashes (SHA256 of empty string)
    if table_exists:
        empty_sha256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        cursor = conn.execute("UPDATE receipts SET image_hash = NULL WHERE image_hash = ?", (empty_sha256,))
        if cursor.rowcount > 0:
            print(f"  Migration: cleared {cursor.rowcount} corrupt empty-bytes image hashes")

    # --- export_templates table migrations for logo layouts and double page ---
    templates_exists = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='export_templates'"
    ).fetchone()[0]

    if templates_exists:
        tpl_cols = {row[1] for row in conn.execute("PRAGMA table_info(export_templates)").fetchall()}
        if "logo_layout" not in tpl_cols:
            conn.execute("ALTER TABLE export_templates ADD COLUMN logo_layout TEXT DEFAULT 'stacked'")
            print("  Migration: added 'logo_layout' column to export_templates")
        if "logo_width" not in tpl_cols:
            conn.execute("ALTER TABLE export_templates ADD COLUMN logo_width INTEGER DEFAULT 80")
            print("  Migration: added 'logo_width' column to export_templates")
        if "is_double_page" not in tpl_cols:
            conn.execute("ALTER TABLE export_templates ADD COLUMN is_double_page INTEGER DEFAULT 0")
            print("  Migration: added 'is_double_page' column to export_templates")
        if "layout" not in tpl_cols:
            conn.execute("ALTER TABLE export_templates ADD COLUMN layout TEXT DEFAULT 'table'")
            print("  Migration: added 'layout' column to export_templates")
        if "voucher_json" not in tpl_cols:
            conn.execute("ALTER TABLE export_templates ADD COLUMN voucher_json TEXT")
            print("  Migration: added 'voucher_json' column to export_templates")
        if "category" not in tpl_cols:
            conn.execute("ALTER TABLE export_templates ADD COLUMN category TEXT DEFAULT 'statements'")
            conn.execute("UPDATE export_templates SET category = 'vouchers' WHERE layout = 'voucher'")
            print("  Migration: added 'category' column to export_templates")
        if "source_file" not in tpl_cols:
            conn.execute("ALTER TABLE export_templates ADD COLUMN source_file TEXT")
            print("  Migration: added 'source_file' column to export_templates")


# Columns added in 2.2. Tables that don't exist yet get them from schema.sql.
_V22_COLUMNS = {
    "receipts": {"field_confidence": "TEXT", "ocr_text": "TEXT", "paid_at": "TEXT", "reviewed_by": "TEXT"},
    "staging_receipts": {"field_confidence": "TEXT", "ocr_text": "TEXT", "image_hash": "TEXT"},
    "ocr_jobs": {"draft_id": "INTEGER"},
    "vendors": {"default_category": "TEXT", "default_hostel_no": "INTEGER"},
}


def _v22_migrations(conn):
    for table, cols in _V22_COLUMNS.items():
        exists = conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()[0]
        if not exists:
            continue
        have = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col, col_type in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")
                print(f"  Migration: added '{col}' column to {table}")


_ISO_GLOB = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"


def _repair_dates(conn):
    """Convert dates saved as raw OCR text ("12/29/2023", "21-Dec-20") to YYYY-MM-DD.

    2.2.0's background queue stored them unconverted. Only rows that read
    clearly are changed; locked receipts are left exactly as they are.
    """
    from services import audit_service
    from services.dates import month_first_for, normalize_date

    rows = conn.execute(
        f"""SELECT id, date, due_date, currency FROM receipts
            WHERE COALESCE(status, '') != 'locked'
              AND ((date IS NOT NULL AND date != '' AND date NOT GLOB '{_ISO_GLOB}')
                OR (due_date IS NOT NULL AND due_date != '' AND due_date NOT GLOB '{_ISO_GLOB}'))"""
    ).fetchall()
    fixed = 0
    for r in rows:
        changes = {}
        for col in ("date", "due_date"):
            raw = r[col]
            if raw and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
                iso = normalize_date(raw, month_first_for(r["currency"]))
                if iso:
                    changes[col] = [raw, iso]
        if changes:
            sets = ", ".join(f"{c} = ?" for c in changes)
            conn.execute(f"UPDATE receipts SET {sets} WHERE id = ?", [v[1] for v in changes.values()] + [r["id"]])
            audit_service.log(conn, "edit", "receipt", r["id"], {"changes": changes, "reason": "date format repair"},
                              username="system")
            fixed += 1
    if fixed:
        print(f"  Repaired the date format on {fixed} receipt(s)")


def _sync_fts(conn):
    """(Re)build the search index when it is out of step with receipts.

    Happens on first run after upgrading, and after a migration that rebuilt
    the receipts table (which drops its triggers).
    """
    indexed = conn.execute("SELECT count(*) FROM receipts_fts_docsize").fetchone()[0]
    total = conn.execute("SELECT count(*) FROM receipts").fetchone()[0]
    if indexed != total:
        conn.execute("INSERT INTO receipts_fts(receipts_fts) VALUES('rebuild')")
        print(f"  Search index rebuilt for {total} receipts")


def _upgrade_system_templates(conn):
    """Rewrite built-in templates to the current definitions, once per version.

    Rows are updated in place (by id) rather than deleted, because export
    history references them. If a built-in template was the default (or none
    was), the first new built-in becomes the default; a user's own default is kept.
    """
    from database.seed_templates import SYSTEM_TEMPLATES, SYSTEM_TEMPLATES_VERSION
    from services.template_service import create_template

    row = conn.execute("SELECT value FROM user_settings WHERE key = 'system_templates_version'").fetchone()
    if row and int(row[0]) >= SYSTEM_TEMPLATES_VERSION:
        return

    if not row or int(row[0]) < 4:
        # Before v4 the PDF renderer picked the two-page layout from words in the
        # template NAME ("ledger", "voucher", "double-page"). It now uses the
        # is_double_page setting only, so turn that on for user templates that
        # relied on their name — they keep printing exactly as before.
        conn.execute(
            "UPDATE export_templates SET is_double_page = 1 "
            "WHERE is_system = 0 AND COALESCE(layout, 'table') = 'table' AND COALESCE(is_double_page, 0) = 0 "
            "AND (LOWER(template_name) LIKE '%ledger%' OR LOWER(template_name) LIKE '%voucher%' "
            "OR LOWER(template_name) LIKE '%double-page%')"
        )

    existing = [r[0] for r in conn.execute("SELECT id FROM export_templates WHERE is_system = 1 ORDER BY id")]
    default_row = conn.execute("SELECT is_system FROM export_templates WHERE is_default = 1").fetchone()
    reset_default = default_row is None or default_row[0] == 1

    ids = []
    for i, tpl in enumerate(SYSTEM_TEMPLATES):
        values = {k: v for k, v in tpl.items() if k != "is_default"}
        if i < len(existing) and values.get("layout") == "voucher":
            values["voucher_json"] = _keep_voucher_counter(conn, existing[i], values["voucher_json"])
        if i < len(existing):
            cols = ", ".join(f"{k} = ?" for k in values)
            conn.execute(f"UPDATE export_templates SET {cols}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                         (*values.values(), existing[i]))
            ids.append(existing[i])
        else:
            ids.append(create_template(conn, {**values, "is_default": 0})["id"])
    # Any older built-ins beyond the new set become ordinary (editable, deletable) templates.
    for extra in existing[len(SYSTEM_TEMPLATES):]:
        conn.execute("UPDATE export_templates SET is_system = 0 WHERE id = ?", (extra,))

    if reset_default and ids:
        conn.execute("UPDATE export_templates SET is_default = 0")
        conn.execute("UPDATE export_templates SET is_default = 1 WHERE id = ?", (ids[0],))

    conn.execute(
        "INSERT INTO user_settings (key, value) VALUES ('system_templates_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(SYSTEM_TEMPLATES_VERSION),),
    )
    print(f"  Upgraded built-in export templates to version {SYSTEM_TEMPLATES_VERSION}")


def _keep_voucher_counter(conn, template_id: int, new_json: str) -> str:
    """Carry an existing voucher counter over when a built-in voucher is upgraded."""
    row = conn.execute("SELECT voucher_json FROM export_templates WHERE id = ?", (template_id,)).fetchone()
    try:
        old_next = json.loads(row[0] or "{}").get("numbering", {}).get("next") if row else None
    except (TypeError, ValueError):
        old_next = None
    if not old_next:
        return new_json
    data = json.loads(new_json)
    data.setdefault("numbering", {})["next"] = old_next
    return json.dumps(data)


def _seed_voucher_template(conn):
    """Add the purchase-voucher format once (also to existing databases).

    Tracked by a settings flag rather than by name, so a user who deletes or
    renames it doesn't get it back on the next start.
    """
    if conn.execute("SELECT 1 FROM user_settings WHERE key = 'seeded_voucher_template'").fetchone():
        return
    from database.seed_templates import VOUCHER_TEMPLATE
    from services.template_service import create_template
    create_template(conn, dict(VOUCHER_TEMPLATE))
    conn.execute("INSERT INTO user_settings (key, value) VALUES ('seeded_voucher_template', '1')")


def _seed_system_templates(conn):
    """Insert default system templates if not already set."""
    row = conn.execute("SELECT count(*) FROM export_templates").fetchone()
    if row and row[0] == 0:
        from database.seed_templates import SYSTEM_TEMPLATES
        for tpl in SYSTEM_TEMPLATES:
            conn.execute(
                """
                INSERT INTO export_templates (
                    template_name, template_type, logo_path, logo_position,
                    header_text, sub_header, header_alignment, header_height, header_show_line,
                    watermark_type, watermark_text, watermark_image_path, watermark_opacity, watermark_rotation,
                    certification_text, certification_position,
                    footer_text, footer_page_numbers, footer_alignment, footer_height,
                    table_columns_json, show_row_numbers, signatures_json,
                    primary_color, font_family, font_size, is_default, is_system,
                    logo_layout, logo_width, is_double_page
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    tpl["template_name"],
                    tpl["template_type"],
                    tpl["logo_path"],
                    tpl["logo_position"],
                    tpl["header_text"],
                    tpl["sub_header"],
                    tpl["header_alignment"],
                    tpl["header_height"],
                    tpl["header_show_line"],
                    tpl["watermark_type"],
                    tpl["watermark_text"],
                    tpl["watermark_image_path"],
                    tpl["watermark_opacity"],
                    tpl["watermark_rotation"],
                    tpl["certification_text"],
                    tpl["certification_position"],
                    tpl["footer_text"],
                    tpl["footer_page_numbers"],
                    tpl["footer_alignment"],
                    tpl["footer_height"],
                    tpl["table_columns_json"],
                    tpl["show_row_numbers"],
                    tpl["signatures_json"],
                    tpl["primary_color"],
                    tpl["font_family"],
                    tpl["font_size"],
                    tpl["is_default"],
                    tpl["is_system"],
                    tpl.get("logo_layout", "stacked"),
                    tpl.get("logo_width", 80),
                    tpl.get("is_double_page", 0)
                )
            )
        print("  Seeded default system templates.")

