"""Settings service — manages user preferences and field configuration."""

import json
import sqlite3


DEFAULT_FIELD_CONFIG = {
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

AVAILABLE_FIELDS = [
    # Core
    {"name": "vendor_name", "label": "Vendor Name", "description": "Business/company name", "category": "Core", "db_column": "vendor"},
    {"name": "invoice_number", "label": "Invoice Number", "description": "Invoice/bill/receipt number", "category": "Core", "db_column": "invoice_no"},
    {"name": "date", "label": "Date", "description": "Transaction date", "category": "Core", "db_column": "date"},
    {"name": "due_date", "label": "Due Date", "description": "Payment due date", "category": "Core", "db_column": "due_date"},
    # Financial
    {"name": "grand_total", "label": "Grand Total", "description": "Final total amount", "category": "Financial", "db_column": "total"},
    {"name": "sub_total", "label": "Sub Total", "description": "Amount before tax", "category": "Financial", "db_column": "amount"},
    {"name": "total_tax", "label": "Total Tax", "description": "Total tax/GST amount", "category": "Financial", "db_column": "tax"},
    {"name": "discount", "label": "Discount", "description": "Discount amount", "category": "Financial", "db_column": "discount"},
    {"name": "amount_paid", "label": "Amount Paid", "description": "Amount actually paid", "category": "Financial", "db_column": "extra_fields"},
    {"name": "amount_remaining", "label": "Amount Remaining", "description": "Outstanding balance", "category": "Financial", "db_column": "extra_fields"},
    {"name": "shipping_amount", "label": "Shipping Amount", "description": "Shipping/delivery charges", "category": "Financial", "db_column": "extra_fields"},
    # Tax & Legal
    {"name": "gstin", "label": "GSTIN", "description": "GST Identification Number", "category": "Tax & Legal", "db_column": "gstin"},
    {"name": "pan", "label": "PAN", "description": "Permanent Account Number", "category": "Tax & Legal", "db_column": "pan"},
    {"name": "place_of_supply", "label": "Place of Supply", "description": "State/region for GST", "category": "Tax & Legal", "db_column": "place_of_supply"},
    # Banking
    {"name": "account_number", "label": "Account Number", "description": "Bank account number", "category": "Banking", "db_column": "account_no"},
    {"name": "ifsc_code", "label": "IFSC Code", "description": "Bank IFSC code", "category": "Banking", "db_column": "ifsc"},
    # Reference
    {"name": "hostel_number", "label": "Hostel Number", "description": "Hostel/institution number", "category": "Reference", "db_column": "hostel_no"},
    {"name": "po_number", "label": "PO Number", "description": "Purchase order number", "category": "Reference", "db_column": "po_number"},
    {"name": "order_number", "label": "Order Number", "description": "Order reference number", "category": "Reference", "db_column": "extra_fields"},
    {"name": "waybill_number", "label": "Waybill Number", "description": "Shipping waybill number", "category": "Reference", "db_column": "extra_fields"},
    # Contact
    {"name": "phone", "label": "Phone", "description": "Contact phone number", "category": "Contact", "db_column": "extra_fields"},
    {"name": "email", "label": "Email", "description": "Contact email address", "category": "Contact", "db_column": "extra_fields"},
    {"name": "customer_name", "label": "Customer Name", "description": "Buyer/customer name", "category": "Contact", "db_column": "extra_fields"},
    {"name": "billing_address", "label": "Billing Address", "description": "Billing address", "category": "Contact", "db_column": "extra_fields"},
    {"name": "shipping_address", "label": "Shipping Address", "description": "Shipping/delivery address", "category": "Contact", "db_column": "extra_fields"},
    # Meta
    {"name": "currency", "label": "Currency", "description": "Auto-detected currency (INR, USD, etc.)", "category": "Meta", "db_column": "currency"},
    {"name": "payment_method", "label": "Payment Method", "description": "Cash, Card, UPI, etc.", "category": "Meta", "db_column": "payment_method"},
    {"name": "items_count", "label": "Items Count", "description": "Number of line items", "category": "Meta", "db_column": "extra_fields"},
]

PRESETS = {
    "basic_invoice": {
        "name": "Basic Invoice",
        "description": "Essential fields for simple invoices",
        "active_fields": ["vendor_name", "invoice_number", "date", "grand_total", "sub_total", "total_tax", "currency"],
        "table_columns": ["date", "vendor", "invoice_no", "amount", "tax", "total", "status"],
        "detail_fields": ["vendor", "date", "invoice_no", "amount", "tax", "total", "remarks"],
        "export_columns": ["date", "vendor", "invoice_no", "amount", "tax", "total", "currency", "status"]
    },
    "full_tax_audit": {
        "name": "Full Tax Audit",
        "description": "All fields for comprehensive tax compliance",
        "active_fields": [
            "vendor_name", "invoice_number", "date", "grand_total", "sub_total", "total_tax",
            "gstin", "pan", "place_of_supply", "currency", "payment_method",
            "account_number", "ifsc_code", "discount"
        ],
        "table_columns": [
            "date", "vendor", "invoice_no", "gstin", "amount", "tax", "total",
            "payment_method", "currency", "status"
        ],
        "detail_fields": [
            "vendor", "date", "invoice_no", "gstin", "pan", "place_of_supply",
            "amount", "tax", "total", "discount", "currency", "payment_method",
            "account_no", "ifsc", "remarks"
        ],
        "export_columns": [
            "date", "vendor", "invoice_no", "gstin", "pan", "place_of_supply",
            "amount", "tax", "total", "discount", "currency", "payment_method",
            "account_no", "ifsc", "status"
        ]
    },
    "restaurant_receipt": {
        "name": "Restaurant Receipt",
        "description": "Quick fields for food & dining receipts",
        "active_fields": ["vendor_name", "date", "grand_total", "total_tax", "currency", "payment_method"],
        "table_columns": ["date", "vendor", "total", "tax", "payment_method", "status"],
        "detail_fields": ["vendor", "date", "total", "tax", "payment_method", "currency", "remarks"],
        "export_columns": ["date", "vendor", "total", "tax", "payment_method", "currency", "status"]
    },
    "hostel_ledger": {
        "name": "Hostel Ledger",
        "description": "Fields for institutional hostel tracking",
        "active_fields": [
            "vendor_name", "invoice_number", "date", "grand_total", "sub_total",
            "total_tax", "account_number", "ifsc_code", "hostel_number"
        ],
        "table_columns": [
            "date", "vendor", "invoice_no", "hostel_no", "amount", "tax", "total",
            "account_no", "ifsc", "status"
        ],
        "detail_fields": [
            "vendor", "date", "invoice_no", "hostel_no", "amount", "tax", "total",
            "category", "account_no", "ifsc", "remarks"],
        "export_columns": [
            "date", "vendor", "invoice_no", "hostel_no", "amount", "tax", "total",
            "account_no", "ifsc", "status"
        ]
    },
}


def get_setting(conn: sqlite3.Connection, key: str):
    """Get a setting value by key. Returns parsed JSON or None."""
    row = conn.execute("SELECT value FROM user_settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else None


def set_setting(conn: sqlite3.Connection, key: str, value):
    """Set a setting value. Value is JSON-serialized."""
    conn.execute(
        "INSERT OR REPLACE INTO user_settings (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)",
        (key, json.dumps(value)),
    )


def get_field_config(conn: sqlite3.Connection) -> dict:
    """Get the current field configuration."""
    config = get_setting(conn, "field_config")
    if not config:
        return DEFAULT_FIELD_CONFIG
    # Auto-migration: ensure export_columns is present
    if "export_columns" not in config:
        config["export_columns"] = DEFAULT_FIELD_CONFIG["export_columns"]
        set_field_config(conn, config)
    return config


def set_field_config(conn: sqlite3.Connection, config: dict):
    """Save field configuration."""
    set_setting(conn, "field_config", config)


def get_available_fields() -> list[dict]:
    """Return all available field definitions."""
    return AVAILABLE_FIELDS


def get_presets() -> dict:
    """Return all available presets."""
    return PRESETS
