"""Pydantic models for request/response validation."""

from __future__ import annotations
from typing import Optional
from pydantic import BaseModel


# --- Batches ---

class BatchCreate(BaseModel):
    name: str
    source_folder: Optional[str] = None


class BatchResponse(BaseModel):
    id: int
    name: str
    source_folder: Optional[str]
    receipt_count: int
    staging_count: int = 0
    created_at: str


# --- Receipts ---

class ReceiptCreate(BaseModel):
    batch_id: int
    vendor: Optional[str] = None
    date: Optional[str] = None
    invoice_no: Optional[str] = None
    amount: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    category: Optional[str] = None
    hostel_no: Optional[int] = None
    account_no: Optional[str] = None
    ifsc: Optional[str] = None
    remarks: Optional[str] = None
    confidence: Optional[float] = None
    image_path: Optional[str] = None


class ReceiptUpdate(BaseModel):
    vendor: Optional[str] = None
    date: Optional[str] = None
    invoice_no: Optional[str] = None
    amount: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    category: Optional[str] = None
    hostel_no: Optional[int] = None
    account_no: Optional[str] = None
    ifsc: Optional[str] = None
    remarks: Optional[str] = None
    gstin: Optional[str] = None
    pan: Optional[str] = None
    currency: Optional[str] = None
    payment_method: Optional[str] = None
    due_date: Optional[str] = None
    discount: Optional[float] = None
    po_number: Optional[str] = None
    place_of_supply: Optional[str] = None
    extra_fields: Optional[str] = None
    # Dynamic extra fields
    amount_paid: Optional[float] = None
    amount_remaining: Optional[float] = None
    shipping_amount: Optional[float] = None
    order_number: Optional[str] = None
    waybill_number: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    customer_name: Optional[str] = None
    billing_address: Optional[str] = None
    shipping_address: Optional[str] = None
    items_count: Optional[int] = None


class ReceiptResponse(BaseModel):
    id: int
    batch_id: Optional[int] = None
    vendor: Optional[str]
    normalized_vendor: Optional[str]
    date: Optional[str]
    invoice_no: Optional[str]
    amount: Optional[float]
    tax: Optional[float]
    total: Optional[float]
    category: Optional[str]
    hostel_no: Optional[int]
    account_no: Optional[str]
    ifsc: Optional[str]
    remarks: Optional[str]
    confidence: Optional[float]
    image_path: Optional[str]
    image_hash: Optional[str] = None
    status: Optional[str] = "extracted"
    gstin: Optional[str] = None
    pan: Optional[str] = None
    currency: Optional[str] = None
    payment_method: Optional[str] = None
    due_date: Optional[str] = None
    discount: Optional[float] = None
    po_number: Optional[str] = None
    place_of_supply: Optional[str] = None
    extra_fields: Optional[str] = None
    # Dynamic extra fields
    amount_paid: Optional[float] = None
    amount_remaining: Optional[float] = None
    shipping_amount: Optional[float] = None
    order_number: Optional[str] = None
    waybill_number: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    customer_name: Optional[str] = None
    billing_address: Optional[str] = None
    shipping_address: Optional[str] = None
    items_count: Optional[int] = None
    field_confidence: Optional[dict] = None
    paid_at: Optional[str] = None
    reviewed_by: Optional[str] = None
    issues: Optional[list[dict]] = None
    created_at: str
    updated_at: str


class EditRecord(BaseModel):
    id: int
    receipt_id: int
    batch_id: Optional[int]
    field_name: str
    old_value: Optional[str]
    new_value: Optional[str]
    edited_at: str


# --- Vendors ---

class VendorResponse(BaseModel):
    id: int
    name: str
    normalized_name: str
    canonical_name: str
    aliases: Optional[str]
    account_no: Optional[str]
    ifsc: Optional[str]
    bank_name: Optional[str] = None
    default_amount: Optional[float] = 0
    remarks: Optional[str] = None
    default_category: Optional[str] = None
    default_hostel_no: Optional[int] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class VendorCreate(BaseModel):
    name: str
    account_no: Optional[str] = None
    ifsc: Optional[str] = None
    bank_name: Optional[str] = None
    default_amount: Optional[float] = 0
    remarks: Optional[str] = None
    default_category: Optional[str] = None
    default_hostel_no: Optional[int] = None


class VendorUpdate(BaseModel):
    name: Optional[str] = None
    account_no: Optional[str] = None
    ifsc: Optional[str] = None
    bank_name: Optional[str] = None
    default_amount: Optional[float] = None
    remarks: Optional[str] = None
    default_category: Optional[str] = None
    default_hostel_no: Optional[int] = None


class VendorMergeRequest(BaseModel):
    source_vendor_id: int
    target_vendor_id: int


# --- Query ---

class QueryParams(BaseModel):
    vendor: Optional[str] = None
    month: Optional[int] = None
    year: Optional[int] = None
    hostel_no: Optional[int] = None
    batch_id: Optional[int] = None
    category: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None


class QueryResult(BaseModel):
    count: int
    receipts: list[ReceiptResponse]


# --- Reports ---

class ReportRequest(BaseModel):
    vendor: Optional[str] = None
    month: Optional[int] = None
    year: Optional[int] = None
    hostel_no: Optional[int] = None
    report_type: str  # "vendor", "monthly", "hostel", "yearly"


# --- Export Templates & History ---

class TemplateCreate(BaseModel):
    template_name: str
    template_type: str = "both"  # pdf, excel, both

    # Header Section
    logo_path: Optional[str] = None
    logo_position: Optional[str] = "top-left"
    header_text: Optional[str] = None
    sub_header: Optional[str] = None
    header_alignment: Optional[str] = "center"
    header_height: Optional[int] = 60
    header_show_line: Optional[int] = 1

    # Background Watermark Section
    watermark_type: Optional[str] = "none"
    watermark_text: Optional[str] = None
    watermark_image_path: Optional[str] = None
    watermark_opacity: Optional[float] = 0.15
    watermark_rotation: Optional[int] = 45

    # Certification Block
    certification_text: Optional[str] = None
    certification_position: Optional[str] = "before_table"

    # Footer Section
    footer_text: Optional[str] = None
    footer_page_numbers: Optional[int] = 1
    footer_alignment: Optional[str] = "center"
    footer_height: Optional[int] = 40

    # Table & Signatures (Serialized in DB, Pydantic handles validation)
    table_columns_json: str
    show_row_numbers: Optional[int] = 1
    signatures_json: Optional[str] = "[]"

    # Theme
    primary_color: Optional[str] = "#1F4E79"
    font_family: Optional[str] = "Helvetica"
    font_size: Optional[int] = 11

    logo_layout: Optional[str] = "stacked"
    logo_width: Optional[int] = 80
    is_double_page: Optional[int] = 0
    layout: Optional[str] = "table"       # "table" | "voucher"
    voucher_json: Optional[str] = None     # voucher settings, see services/voucher_service.py
    category: Optional[str] = None         # gallery filter: vouchers, registers, gst, statements, claims, hostel
    source_file: Optional[str] = None      # layout "excel_file": the user's own .xlsx form

    is_default: Optional[int] = 0
    is_system: Optional[int] = 0


class TemplateUpdate(BaseModel):
    template_name: Optional[str] = None
    template_type: Optional[str] = None

    # Header Section
    logo_path: Optional[str] = None
    logo_position: Optional[str] = None
    header_text: Optional[str] = None
    sub_header: Optional[str] = None
    header_alignment: Optional[str] = None
    header_height: Optional[int] = None
    header_show_line: Optional[int] = None

    # Background Watermark Section
    watermark_type: Optional[str] = None
    watermark_text: Optional[str] = None
    watermark_image_path: Optional[str] = None
    watermark_opacity: Optional[float] = None
    watermark_rotation: Optional[int] = None

    # Certification Block
    certification_text: Optional[str] = None
    certification_position: Optional[str] = None

    # Footer Section
    footer_text: Optional[str] = None
    footer_page_numbers: Optional[int] = None
    footer_alignment: Optional[str] = None
    footer_height: Optional[int] = None

    # Table & Signatures
    table_columns_json: Optional[str] = None
    show_row_numbers: Optional[int] = None
    signatures_json: Optional[str] = None

    # Theme
    primary_color: Optional[str] = None
    font_family: Optional[str] = None
    font_size: Optional[int] = None

    logo_layout: Optional[str] = None
    logo_width: Optional[int] = None
    is_double_page: Optional[int] = None
    layout: Optional[str] = None
    voucher_json: Optional[str] = None
    category: Optional[str] = None
    source_file: Optional[str] = None

    is_default: Optional[int] = None
    is_system: Optional[int] = None


class TemplateResponse(BaseModel):
    id: int
    template_name: str
    template_type: str

    logo_path: Optional[str]
    logo_position: Optional[str]
    header_text: Optional[str]
    sub_header: Optional[str]
    header_alignment: Optional[str]
    header_height: int
    header_show_line: int

    watermark_type: str
    watermark_text: Optional[str]
    watermark_image_path: Optional[str]
    watermark_opacity: float
    watermark_rotation: int

    certification_text: Optional[str]
    certification_position: str

    footer_text: Optional[str]
    footer_page_numbers: int
    footer_alignment: str
    footer_height: int

    table_columns_json: str
    show_row_numbers: int
    signatures_json: str

    primary_color: str
    font_family: str
    font_size: int

    logo_layout: str
    logo_width: int
    is_double_page: int
    layout: Optional[str] = "table"
    voucher_json: Optional[str] = None
    category: Optional[str] = "statements"
    source_file: Optional[str] = None

    is_default: int
    is_system: int
    created_at: str
    updated_at: str


class ExportHistoryResponse(BaseModel):
    id: int
    template_id: Optional[int]
    export_format: str
    filters_json: Optional[str]
    receipt_count: Optional[int]
    file_path: Optional[str]
    exported_at: str

