import { useMemo } from 'react';
import type { ExportTemplate, TableColumnDef, SignatureBlock } from '../../types';
import { 
  FileText 
} from 'lucide-react';
import { API_BASE, withToken } from '../../api/client';

const resolveImagePath = (path: string | null | undefined): string => {
  if (!path) return '';
  if (path.startsWith('http://') || path.startsWith('https://') || path.startsWith('data:image')) {
    return path;
  }
  const base = API_BASE.endsWith('/') ? API_BASE.slice(0, -1) : API_BASE;
  const p = path.startsWith('/') ? path : `/${path}`;
  return withToken(`${base}${p}`);
};

interface TemplatePreviewProps {
  template: Partial<ExportTemplate>;
}

const MOCK_CONTEXT = {
  batch_name: 'May 2026 Vendor Ledger',
  total_receipts: '124',
  total_amount: 154820.00,
  total_tax: 27867.60,
  total_amount_words: 'One Lakh Fifty Four Thousand Eight Hundred and Twenty Rupees Only',
  current_date: 'May 22, 2026',
  institution_name: 'NIT Kurukshetra Mess Committee',
  hostel_number: 'Hostel No. 7',
  batch_date_range: '2026-05-01 to 2026-05-20',
};

// Client-side simple interpolator for preview rendering
function previewInterpolate(text: string | null | undefined): string {
  if (!text) return '';
  return text.replace(/\{\{([^}]+)\}\}/g, (_, varName) => {
    const key = varName.trim();
    const val = MOCK_CONTEXT[key as keyof typeof MOCK_CONTEXT];
    if (val === undefined) return `{{${key}}}`;
    if (typeof val === 'number') {
      return `₹${val.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
    return String(val);
  });
}

export default function TemplatePreview({ template }: TemplatePreviewProps) {
  const primaryColor = template.primary_color || '#1F4E79';
  const fontFamily = template.font_family || 'Helvetica';
  const fontSize = template.font_size || 11;

  // Detect if template should render as double-page Ledger-Voucher format
  const tplName = template.template_name || '';
  const isDoublePage = template.is_double_page === 1 || tplName.toLowerCase().includes('ledger') || tplName.toLowerCase().includes('voucher') || tplName.toLowerCase().includes('double-page');

  // Parse columns
  const columns = useMemo<TableColumnDef[]>(() => {
    if (!template.table_columns_json) return [];
    try {
      return JSON.parse(template.table_columns_json);
    } catch {
      return [];
    }
  }, [template.table_columns_json]);

  // Parse signatures
  const signatures = useMemo<SignatureBlock[]>(() => {
    if (!template.signatures_json) return [];
    try {
      return JSON.parse(template.signatures_json);
    } catch {
      return [];
    }
  }, [template.signatures_json]);

  // Group signatures by position
  const groupedSignatures = useMemo(() => {
    const left = signatures.filter(s => s.position === 'left');
    const center = signatures.filter(s => s.position === 'center');
    const right = signatures.filter(s => s.position === 'right');
    return { left, center, right };
  }, [signatures]);

  // Generate sample rows
  const sampleRows = [
    {
      id: 1,
      vendor_name: 'Ramesh Provision Store',
      invoice_number: 'INV-2026-089',
      date: '2026-05-02',
      grand_total: 45200.00,
      total_tax: 2260.00,
      hostel_number: 7,
      items_count: 14,
    },
    {
      id: 2,
      vendor_name: 'Sharma Milk Agency',
      invoice_number: 'INV-2026-092',
      date: '2026-05-05',
      grand_total: 82500.00,
      total_tax: 0.00,
      hostel_number: 7,
      items_count: 32,
    },
    {
      id: 3,
      vendor_name: 'Aggarwal & Sons',
      invoice_number: 'INV-10492',
      date: '2026-05-12',
      grand_total: 27120.00,
      total_tax: 1356.00,
      hostel_number: 7,
      items_count: 8,
    }
  ];

  // Dynamic empty padding row generation to simulate full size ledger sheets
  const displayRows = useMemo(() => {
    if (!isDoublePage) return sampleRows;
    const rows = [...sampleRows];
    while (rows.length < 10) {
      rows.push({
        id: rows.length + 1,
        vendor_name: '',
        invoice_number: '',
        date: '',
        grand_total: 0,
        total_tax: 0,
        hostel_number: 0,
        items_count: 0
      });
    }
    return rows;
  }, [isDoublePage]);

  // Map fields to mock receipt values
  const getCellValue = (row: typeof sampleRows[0], field: string, format: string) => {
    let rawVal = row[field as keyof typeof row] ?? '';
    if (!rawVal && field !== 'id') return '';
    
    if (format === 'currency' && typeof rawVal === 'number' && rawVal > 0) {
      return `₹${rawVal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
    }
    if (format === 'date' && typeof rawVal === 'string') {
      return rawVal; 
    }
    if (typeof rawVal === 'number') {
      return rawVal > 0 ? rawVal.toString() : '';
    }
    return String(rawVal);
  };

  // Font class simulator
  const fontStyle = {
    fontFamily: fontFamily === 'Courier' 
      ? 'monospace' 
      : fontFamily === 'Times-Roman' 
        ? 'Georgia, serif' 
        : 'Inter, system-ui, sans-serif',
    fontSize: `${Math.max(fontSize - 1, 9)}px`,
    lineHeight: '1.4',
  };

  return (
    <div className="flex flex-col gap-6 items-center w-full">
      <div className="text-xs text-slate-400 font-semibold uppercase tracking-wider flex items-center gap-1 shrink-0">
        <FileText size={14} />
        {isDoublePage ? 'A4 Double-Page Institutional Mockup (Stacked)' : 'A4 Live Document Mockup (A4 Ratio)'}
      </div>

      {/* PAGE 1: TABULAR LEDGER SHEET */}
      <div className="flex flex-col gap-1.5 items-center w-full">
        {isDoublePage && (
          <div className="text-[10px] font-bold text-slate-500 uppercase tracking-widest bg-slate-100/80 px-2 py-0.5 rounded border border-slate-200/80 select-none">
            Page 1: Ledger Table Grid
          </div>
        )}
        <div 
          id="a4-preview-page"
          className="w-full max-w-[620px] aspect-[1/1.414] bg-white border border-slate-300 shadow-xl rounded-sm p-8 flex flex-col relative overflow-hidden select-none"
          style={fontStyle}
        >
          {/* Dynamic Watermark Background Overlay */}
          {template.watermark_type === 'text' && template.watermark_text && (
            <div 
              className="absolute inset-0 flex items-center justify-center pointer-events-none z-0"
              style={{ opacity: template.watermark_opacity ?? 0.15 }}
            >
              <div 
                className="text-center font-bold text-slate-500 whitespace-nowrap"
                style={{ 
                  transform: `rotate(-${template.watermark_rotation ?? 45}deg)`,
                  fontSize: `${Math.max(50 - template.watermark_text.length, 24)}px`,
                  letterSpacing: '0.1em'
                }}
              >
                {template.watermark_text}
              </div>
            </div>
          )}

          {template.watermark_type === 'image' && template.logo_path && (
            <div 
              className="absolute inset-0 flex items-center justify-center pointer-events-none z-0"
              style={{ opacity: template.watermark_opacity ?? 0.15 }}
            >
              <img 
                src={resolveImagePath(template.logo_path)} 
                alt="Watermark background" 
                className="w-1/2 aspect-square object-contain max-h-[220px]"
              />
            </div>
          )}

          {/* Dynamic Header Section */}
          <div className="flex flex-col mb-4 relative z-10 shrink-0">
            <div 
              className={`w-full ${template.logo_layout === 'parallel' && template.logo_path ? 'flex flex-row items-center gap-4' : 'flex flex-col'}`}
              style={{ 
                minHeight: `${template.header_height ?? 60}px`,
                textAlign: template.logo_layout === 'parallel' ? 'left' : (template.header_alignment === 'left' ? 'left' : template.header_alignment === 'right' ? 'right' : 'center')
              }}
            >
              {/* Parallel layout logo rendering */}
              {template.logo_layout === 'parallel' && template.logo_path && (
                <div className="shrink-0 flex items-center justify-start">
                  <img 
                    src={resolveImagePath(template.logo_path)} 
                    alt="Template Logo" 
                    className="h-auto object-contain rounded border border-slate-100 p-0.5 bg-slate-50/50" 
                    style={{ width: `${template.logo_width ?? 80}px` }}
                    onError={(e) => {
                      e.currentTarget.style.display = 'none';
                    }}
                  />
                </div>
              )}

              {/* Text container */}
              <div className="flex-1 flex flex-col">
                {/* Logo element rendering (Stacked layout only) */}
                {template.logo_layout !== 'parallel' && template.logo_path && (
                  <div 
                    className={`flex mb-2 ${
                      template.logo_position === 'top-center' 
                        ? 'justify-center' 
                        : template.logo_position === 'top-right' 
                          ? 'justify-end' 
                          : 'justify-start'
                    }`}
                  >
                    <img 
                      src={resolveImagePath(template.logo_path)} 
                      alt="Template Logo" 
                      className="h-10 w-auto max-w-[120px] object-contain rounded border border-slate-100 p-0.5 bg-slate-50/50 shrink-0" 
                      onError={(e) => {
                        e.currentTarget.style.display = 'none';
                        const parent = e.currentTarget.parentElement;
                        if (parent && !parent.querySelector('.logo-preview-error')) {
                          const errLabel = document.createElement('div');
                          errLabel.className = 'logo-preview-error px-2 py-0.5 bg-amber-50 border border-amber-200 text-amber-600 text-[8px] font-bold rounded uppercase tracking-wide';
                          errLabel.innerText = 'Logo Path Error';
                          parent.appendChild(errLabel);
                        }
                      }}
                    />
                  </div>
                )}

                {/* Header Texts */}
                {template.header_text ? (
                  <h2 className="font-bold text-slate-800 text-xs md:text-sm leading-tight whitespace-pre-line">
                    {previewInterpolate(template.header_text)}
                  </h2>
                ) : (
                  <h2 className="font-bold text-slate-300 italic text-sm">(Configure Header Text)</h2>
                )}
                
                {template.sub_header && (
                  <p className="text-slate-500 text-[9px] mt-0.5 font-medium whitespace-pre-line">
                    {previewInterpolate(template.sub_header)}
                  </p>
                )}
              </div>
            </div>

            {/* Divider Line */}
            {template.header_show_line === 1 && (
              <div 
                className="w-full h-[1.5px] mt-3"
                style={{ backgroundColor: primaryColor }}
              ></div>
            )}
          </div>

          {/* Certification (Before Table) — Suppressed on Page 1 if Double-Page (moves to Page 2) */}
          {!isDoublePage && template.certification_position === 'before_table' && template.certification_text && (
            <div 
              className="p-2.5 rounded-lg border my-3 text-[10px] text-slate-600 bg-slate-50/40 relative z-10 leading-relaxed font-sans"
              style={{ borderColor: `${primaryColor}20` }}
            >
              {previewInterpolate(template.certification_text)}
            </div>
          )}

          {/* Receipt Ledger Table Mock */}
          <div className="my-3 flex-1 overflow-hidden relative z-10 flex flex-col">
            {columns.length === 0 ? (
              <div className="flex-1 border border-dashed border-slate-200 rounded-xl flex items-center justify-center text-slate-300 text-xs font-semibold p-8 italic text-center">
                (No columns selected. Standard report view will display all columns)
              </div>
            ) : (
              <table className="w-full border-collapse text-[10px]">
                {/* Header row */}
                <thead>
                  <tr 
                    className="text-white border-b-2 font-bold"
                    style={{ 
                      backgroundColor: primaryColor,
                      borderColor: primaryColor
                    }}
                  >
                    {template.show_row_numbers === 1 && (
                      <th className="px-2 py-1 text-center w-[6%] border border-slate-200/20">Sr.</th>
                    )}
                    {columns.map((col) => (
                      <th 
                        key={col.field}
                        className="px-2 py-1 font-bold border border-slate-200/20"
                        style={{ 
                          width: `${col.width_pct}%`,
                          textAlign: col.align === 'center' ? 'center' : col.align === 'right' ? 'right' : 'left'
                        }}
                      >
                        {col.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                
                {/* Mock Rows */}
                <tbody>
                  {displayRows.map((row, rIdx) => (
                    <tr key={row.id} className="border-b border-slate-100 hover:bg-slate-50/30 text-slate-700">
                      {template.show_row_numbers === 1 && (
                        <td className="px-2 py-1 text-center text-slate-400 font-semibold border border-slate-100">{rIdx + 1}</td>
                      )}
                      {columns.map((col) => (
                        <td 
                          key={col.field}
                          className="px-2 py-1 font-medium truncate border border-slate-100"
                          style={{ 
                            textAlign: col.align === 'center' ? 'center' : col.align === 'right' ? 'right' : 'left'
                          }}
                        >
                          {getCellValue(row, col.field, col.format)}
                        </td>
                      ))}
                    </tr>
                  ))}

                  {/* Table Total Sum Summary Row */}
                  <tr className="font-bold border-t border-slate-300 bg-slate-50/30 text-slate-800">
                    {template.show_row_numbers === 1 && (
                      <td className="px-2 py-1 text-center text-xs font-bold border border-slate-200">Total</td>
                    )}
                    {columns.map((col, cIdx) => {
                      const isFirstCol = template.show_row_numbers === 0 ? cIdx === 0 : false;
                      const isTotalField = col.field === 'grand_total' || col.field === 'total';
                      const isTaxField = col.field === 'total_tax' || col.field === 'tax';
                      
                      let totalText = '';
                      if (isFirstCol) totalText = 'Total Sum';
                      else if (isTotalField) totalText = '₹1,54,820.00';
                      else if (isTaxField) totalText = '₹3,616.00';

                      return (
                        <td 
                          key={col.field}
                          className="px-2 py-1 border border-slate-200"
                          style={{ 
                            textAlign: col.align === 'center' ? 'center' : col.align === 'right' ? 'right' : 'left'
                          }}
                        >
                          {totalText}
                        </td>
                      );
                    })}
                  </tr>
                </tbody>
              </table>
            )}
          </div>

          {/* Certification (After Table) — Suppressed on Page 1 if Double-Page */}
          {!isDoublePage && template.certification_position === 'after_table' && template.certification_text && (
            <div 
              className="p-2.5 rounded-lg border my-3 text-[10px] text-slate-600 bg-slate-50/40 relative z-10 leading-relaxed font-sans"
              style={{ borderColor: `${primaryColor}20` }}
            >
              {previewInterpolate(template.certification_text)}
            </div>
          )}

          {/* Dynamic Signatures Layout — Suppressed on Page 1 if Double-Page */}
          {!isDoublePage && signatures.length > 0 && (
            <div className="mt-6 border-t border-slate-100 pt-4 flex flex-row justify-between gap-4 relative z-10 text-[9px]">
              {/* Left aligned signatures */}
              <div className="flex flex-col gap-3 items-start flex-1">
                {groupedSignatures.left.map((sig, idx) => (
                  <div key={idx} className="flex flex-col gap-1 border-t border-slate-300 border-dashed pt-1 w-28 text-left">
                    <span className="font-bold text-slate-800 leading-tight">{sig.role}</span>
                    <span className="text-slate-400 italic text-[8px] whitespace-pre-line">{sig.label}</span>
                  </div>
                ))}
              </div>

              {/* Center aligned signatures */}
              <div className="flex flex-col gap-3 items-center flex-1">
                {groupedSignatures.center.map((sig, idx) => (
                  <div key={idx} className="flex flex-col gap-1 border-t border-slate-300 border-dashed pt-1 w-28 text-center">
                    <span className="font-bold text-slate-800 leading-tight">{sig.role}</span>
                    <span className="text-slate-400 italic text-[8px] whitespace-pre-line">{sig.label}</span>
                  </div>
                ))}
              </div>

              {/* Right aligned signatures */}
              <div className="flex flex-col gap-3 items-end flex-1">
                {groupedSignatures.right.map((sig, idx) => (
                  <div key={idx} className="flex flex-col gap-1 border-t border-slate-300 border-dashed pt-1 w-28 text-right">
                    <span className="font-bold text-slate-800 leading-tight">{sig.role}</span>
                    <span className="text-slate-400 italic text-[8px] whitespace-pre-line">{sig.label}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Certification (Bottom Placement) — Suppressed on Page 1 if Double-Page */}
          {!isDoublePage && template.certification_position === 'bottom' && template.certification_text && (
            <div 
              className="p-2.5 rounded-lg border mt-auto mb-3 text-[10px] text-slate-600 bg-slate-50/40 relative z-10 leading-relaxed font-sans"
              style={{ borderColor: `${primaryColor}20` }}
            >
              {previewInterpolate(template.certification_text)}
            </div>
          )}

          {/* Dynamic Footer Layout */}
          <div 
            className="mt-auto pt-3 border-t border-slate-100 flex items-center justify-between text-[8px] text-slate-400 font-semibold uppercase tracking-wider relative z-10 shrink-0"
            style={{ 
              minHeight: `${template.footer_height ?? 40}px`
            }}
          >
            {/* Footer Text */}
            <div 
              className="flex-1 mr-4 truncate"
              style={{ 
                textAlign: template.footer_alignment === 'left' ? 'left' : template.footer_alignment === 'right' ? 'right' : 'center'
              }}
            >
              {template.footer_text ? previewInterpolate(template.footer_text) : 'Report generated dynamically by AuditArk'}
            </div>

            {/* Page numbers */}
            {template.footer_page_numbers === 1 && (
              <div className="shrink-0 text-slate-400 font-bold ml-auto font-mono">
                Page 1 of {isDoublePage ? '2' : '1'}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* PAGE 2: CERTIFICATE VOUCHER (Only rendered in Ledger/Double-Page mode) */}
      {isDoublePage && (
        <div className="flex flex-col gap-1.5 items-center w-full mt-4 border-t border-dashed border-slate-300 pt-6">
          <div className="text-[10px] font-bold text-slate-500 uppercase tracking-widest bg-slate-100/80 px-2 py-0.5 rounded border border-slate-200/80 select-none">
            Page 2: Certification & Adjustment passed form
          </div>
          <div 
            id="a4-preview-page-2"
            className="w-full max-w-[620px] aspect-[1/1.414] bg-white border border-slate-300 shadow-xl rounded-sm p-8 flex flex-col relative overflow-hidden select-none text-[9.5px] text-slate-700 leading-normal"
            style={fontStyle}
          >
            {/* Dynamic Watermark Background Overlay */}
            {template.watermark_type === 'text' && template.watermark_text && (
              <div 
                className="absolute inset-0 flex items-center justify-center pointer-events-none z-0"
                style={{ opacity: template.watermark_opacity ?? 0.15 }}
              >
                <div 
                  className="text-center font-bold text-slate-500 whitespace-nowrap"
                  style={{ 
                    transform: `rotate(-${template.watermark_rotation ?? 45}deg)`,
                    fontSize: `${Math.max(50 - template.watermark_text.length, 24)}px`,
                    letterSpacing: '0.1em'
                  }}
                >
                  {template.watermark_text}
                </div>
              </div>
            )}

            {/* Title: Certificate */}
            <div className="text-center font-bold text-xs uppercase tracking-wider underline mt-3 mb-4 text-slate-800">
              Certificate
            </div>

            {/* Clauses */}
            <div className="flex flex-col gap-2.5 mb-4 text-slate-600 text-[9px] font-sans leading-relaxed">
              {(template.certification_text ? template.certification_text.split('\n') : [
                '1. Certified that purchase has been made on the lowest rate keeping in view the quality of the item.',
                '2. Certified that the item has been Purchased by the Purchase Committee and the purchase has been attached at the lowest rates on the basis of personal enquiry.'
              ]).map((clause, idx) => (
                clause.trim() && <p key={idx}>{previewInterpolate(clause.trim())}</p>
              ))}
            </div>

            {/* Purchase Committee signature box (Right aligned) */}
            <div className="flex justify-end mb-4 select-none">
              <div className="border border-slate-200 bg-slate-50/50 rounded-lg p-2.5 text-[8.5px] w-48 text-right flex flex-col gap-0.5">
                <span className="font-bold text-slate-800">Purchase Committee</span>
                <span className="text-slate-400 italic text-[7.5px]">1. ________________________</span>
                <span className="text-slate-400 italic text-[7.5px]">2. ________________________</span>
              </div>
            </div>

            {/* Store-keeper stock register entry block */}
            <div className="border border-slate-200 bg-slate-50/50 rounded-lg p-3 text-[9px] mb-4 text-center leading-relaxed flex flex-col gap-1.5 border-dashed">
              <p className="text-slate-600">Received according to the Weight as entered in the bill and entered on page __________ of Stock Register.</p>
              <span className="font-bold text-slate-800 tracking-wider text-[8px]">STORE-KEEPER</span>
            </div>

            {/* Pay adjustment details */}
            <div className="text-center font-bold text-[9px] text-slate-800 tracking-widest uppercase mb-1">
              PAY / ADJUSTMENT
            </div>
            <p className="text-[9px] text-slate-600 leading-relaxed text-center mb-4 whitespace-normal">
              Checked and Passed for Payment/Adjustment for ( Rs. 1,54,820.00/- .............................................................. <br />
              Rs. {MOCK_CONTEXT.total_amount_words} ).
            </p>

            {/* Supervisor Supervisor Row */}
            <div className="flex justify-between text-[8.5px] font-bold text-slate-800 mb-6 px-1 uppercase tracking-wide">
              <span>MHMC</span>
              <span>Hostel Supervisor</span>
            </div>

            {/* Cheque info */}
            <p className="text-[9px] font-bold text-slate-800 mb-4 tracking-wide">
              Paid Vide Cheque No. ____________________ Dated ____________________ For Rs. 1,54,820.00/-
            </p>

            {/* Warden warden signatures */}
            <div className="flex justify-between text-[8.5px] font-bold text-slate-800 mb-5 px-1 uppercase tracking-wide">
              <span>Warden</span>
              <span>Warden</span>
            </div>

            {/* Supplier Sign */}
            <div className="text-center text-[8.5px] font-bold text-slate-800 uppercase tracking-widest border-t border-dashed border-slate-200 pt-3">
              Signature Of Supplier
            </div>

            {/* Dynamic Footer Layout */}
            <div 
              className="mt-auto pt-3 border-t border-slate-100 flex items-center justify-between text-[8px] text-slate-400 font-semibold uppercase tracking-wider relative z-10 shrink-0"
              style={{ 
                minHeight: `${template.footer_height ?? 40}px`
              }}
            >
              {/* Footer Text */}
              <div 
                className="flex-1 mr-4 truncate"
                style={{ 
                  textAlign: template.footer_alignment === 'left' ? 'left' : template.footer_alignment === 'right' ? 'right' : 'center'
                }}
              >
                {template.footer_text ? previewInterpolate(template.footer_text) : 'Report generated dynamically by AuditArk'}
              </div>

              {/* Page numbers */}
              {template.footer_page_numbers === 1 && (
                <div className="shrink-0 text-slate-400 font-bold ml-auto font-mono">
                  Page 2 of 2
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

