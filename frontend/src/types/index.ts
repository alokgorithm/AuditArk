export interface Receipt {
  id: number;
  batch_id: number;
  vendor: string | null;
  normalized_vendor: string | null;
  date: string | null;
  invoice_no: string | null;
  amount: number | null;
  tax: number | null;
  total: number | null;
  category: string | null;
  hostel_no: number | null;
  account_no: string | null;
  ifsc: string | null;
  remarks: string | null;
  confidence: number | null;
  image_path: string | null;
  image_hash: string | null;
  status: 'pending' | 'processing' | 'extracted' | 'reviewed' | 'locked';
  gstin?: string | null;
  pan?: string | null;
  currency?: string | null;
  payment_method?: string | null;
  due_date?: string | null;
  paid_at?: string | null;
  reviewed_by?: string | null;
  discount?: number | null;
  po_number?: string | null;
  place_of_supply?: string | null;
  extra_fields?: Record<string, unknown> | null;
  amount_paid?: string | null;
  amount_remaining?: string | null;
  shipping_amount?: string | null;
  order_number?: string | null;
  waybill_number?: string | null;
  phone?: string | null;
  email?: string | null;
  customer_name?: string | null;
  billing_address?: string | null;
  shipping_address?: string | null;
  items_count?: string | null;
  /** OCR certainty per field, 0..1 (vendor, invoice_no, date, amount, tax, total, gstin...). */
  field_confidence?: Record<string, number> | null;
  /** Problems found by the validation rules (on list/detail responses). */
  issues?: ReceiptIssue[] | null;
  created_at: string;
  updated_at: string;
}

export interface ReceiptIssue {
  code: string;
  level: 'error' | 'warning' | 'info';
  field: string | null;
  message: string;
  related_id?: number;
}

export interface FieldConfig {
  active_fields: string[];
  table_columns: string[];
  detail_fields: string[];
  export_columns: string[];
}

export interface AvailableField {
  name: string;
  label: string;
  description: string;
  category: string;
  db_column: string;
}


export interface QueryResponse {
  count: number;
  receipts: Receipt[];
}

export interface Batch {
  id: number;
  name: string;
  source_folder: string;
  created_at?: string;
  receipt_count?: number;
  staging_count?: number;
}

export interface Vendor {
  id: number;
  name: string;
  normalized_name: string;
  canonical_name?: string;
  aliases?: string | null;
  account_no?: string | null;
  ifsc?: string | null;
  bank_name?: string | null;
  default_amount?: number | null;
  default_category?: string | null;
  default_hostel_no?: number | null;
  remarks?: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface VendorEntry {
  date: string;
  invoice_no: string;
  hostel_no: number;
  amount: number;
  tax: number;
  total: number;
}

export interface VendorMonthlySummary {
  month: string;
  total_amount: number;
  total_tax: number;
  grand_total: number;
  entries: number;
}

export interface VendorReportResponse {
  vendor: string;
  all_entries: VendorEntry[];
  monthly_summary: VendorMonthlySummary[];
  final_summary: {
    total_amount: number;
    total_tax: number;
    grand_total: number;
    total_entries: number;
  };
}

export interface MonthlyVendorSummary {
  vendor: string;
  total_amount: number;
  total_tax: number;
  grand_total: number;
  count: number;
}

export interface MonthlyReportResponse {
  month: number;
  year: number;
  vendors: MonthlyVendorSummary[];
  grand_total: number;
  total_entries: number;
}

export interface HostelReportRow {
  sr: number;
  vendor_name: string;
  account_no: string;
  ifsc: string;
  amount: number;
  remarks: string;
}

export interface HostelReportResponse {
  hostel_no: number;
  month: number;
  year: number;
  rows: HostelReportRow[];
  grand_total: number;
}

export interface YearlyVendorSummary {
  vendor: string;
  total_amount: number;
  total_tax: number;
  grand_total: number;
  count: number;
}

export interface YearlyCategorySummary {
  category: string;
  total: number;
  count: number;
}

export interface YearlyMonthlyTrend {
  month: number;
  total_amount: number;
  total_tax: number;
  grand_total: number;
  entries: number;
}

export interface YearlyReportResponse {
  year: number;
  vendor_summary: YearlyVendorSummary[];
  category_summary: YearlyCategorySummary[];
  monthly_trend: YearlyMonthlyTrend[];
  grand_total: number;
  total_entries: number;
}

export interface EditAuditRecord {
  id: number;
  receipt_id: number;
  batch_id: number;
  field_name: string;
  old_value: string | null;
  new_value: string | null;
  edited_at: string;
}

export interface TableColumnDef {
  field: string;
  label: string;
  width_pct: number;
  align: 'left' | 'center' | 'right';
  format: 'text' | 'date' | 'currency' | 'number';
}

export interface SignatureBlock {
  role: string;
  label: string;
  position: 'left' | 'center' | 'right';
  required: boolean;
}

export interface ExportTemplate {
  id: number;
  template_name: string;
  template_type: 'pdf' | 'excel' | 'both';

  logo_path?: string | null;
  logo_position?: 'top-left' | 'top-center' | 'top-right' | null;
  header_text?: string | null;
  sub_header?: string | null;
  header_alignment?: 'left' | 'center' | 'right' | null;
  header_height: number;
  header_show_line: number; // 0 or 1

  watermark_type: 'none' | 'text' | 'image';
  watermark_text?: string | null;
  watermark_image_path?: string | null;
  watermark_opacity: number;
  watermark_rotation: number;

  certification_text?: string | null;
  certification_position: 'before_table' | 'after_table' | 'bottom';

  footer_text?: string | null;
  footer_page_numbers: number; // 0 or 1
  footer_alignment: 'left' | 'center' | 'right';
  footer_height: number;

  table_columns_json: string; // serialized JSON array of TableColumnDef
  show_row_numbers: number; // 0 or 1
  signatures_json: string; // serialized JSON array of SignatureBlock

  primary_color: string;
  font_family: string;
  font_size: number;

  logo_layout?: 'stacked' | 'parallel';
  logo_width?: number;
  is_double_page?: number; // 0 or 1
  layout?: 'table' | 'voucher' | 'excel_file';
  voucher_json?: string | null; // serialized VoucherConfig (voucher layout) or {group_by} (excel_file)
  source_file?: string | null; // excel_file layout: the user's own .xlsx form
  category?: TemplateCategory;

  is_default: number; // 0 or 1
  is_system: number; // 0 or 1
  created_at: string;
  updated_at: string;
}

export type TemplateCategory = 'vouchers' | 'registers' | 'gst' | 'statements' | 'claims' | 'hostel';

export const TEMPLATE_CATEGORIES: { key: TemplateCategory; label: string }[] = [
  { key: 'vouchers', label: 'Vouchers' },
  { key: 'registers', label: 'Registers & Books' },
  { key: 'gst', label: 'GST' },
  { key: 'statements', label: 'Statements & Reports' },
  { key: 'claims', label: 'Claims' },
  { key: 'hostel', label: 'Hostel & Mess' },
];

export interface VoucherCertificateBlock {
  type: 'text' | 'signatures';
  text?: string;          // type 'text'; supports {amount}, {amount_words}, {vendor}, {voucher_no}, {dated}
  labels?: string[];      // type 'signatures'; one entry per signature, may be multi-line
  align?: 'left' | 'center' | 'right'; // single-signature position
}

export interface VoucherConfig {
  subtitle: string;
  group_by: 'vendor' | 'bill';
  particulars: string;    // pattern, e.g. "[Bill No. {invoice_no}][ — {remarks}]"
  remarks: string;
  show_qty_rate: boolean;
  date_format: string;    // Python strftime, e.g. "%d-%m-%Y"
  dated: 'export_date' | 'last_bill_date' | 'blank';
  numbering: { enabled: boolean; prefix: string; next: number; pad: number };
  certificate_title: string;
  certificate: VoucherCertificateBlock[];
}

export interface VoucherMeta {
  defaults: VoucherConfig;
  particulars_suggestions: { label: string; pattern: string }[];
  placeholders: string[];
  text_placeholders: string[];
}

export interface ExportHistory {
  id: number;
  template_id?: number | null;
  export_format: 'pdf' | 'excel';
  filters_json?: string | null;
  receipt_count?: number | null;
  file_path?: string | null;
  exported_at: string;
}

