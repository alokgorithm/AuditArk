import { useState, useEffect, useMemo } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  Save,
  FileText,
  FileSpreadsheet,
  Image as ImageIcon,
  ChevronDown,
  ChevronUp,
  Settings as SettingsIcon,
  Heading,
  Fingerprint,
  PenTool,
  Palette,
  AlignJustify,
  AlertTriangle
} from 'lucide-react';
import {
  useTemplate,
  useCreateTemplate,
  useUpdateTemplate,
  useUploadLogo
} from '../hooks/useTemplates';
import { TEMPLATE_CATEGORIES } from '../types';
import type { ExportTemplate, TableColumnDef, SignatureBlock, TemplateCategory } from '../types';
import VariableAutocomplete from '../components/templates/VariableAutocomplete';
import ColumnPicker from '../components/templates/ColumnPicker';
import { API_BASE, withToken } from '../api/client';

const resolveImagePath = (path: string | null | undefined): string => {
  if (!path) return '';
  if (path.startsWith('http://') || path.startsWith('https://') || path.startsWith('data:image')) {
    return path;
  }
  return withToken(`${API_BASE}${path}`);
};
import SignatureDesigner from '../components/templates/SignatureDesigner';
import TemplatePreview from '../components/templates/TemplatePreview';
import VoucherSettings from '../components/templates/VoucherSettings';
import VoucherPdfPreview from '../components/templates/VoucherPdfPreview';
import ExcelFileSettings from '../components/templates/ExcelFileSettings';
import ExcelFilePreview from '../components/templates/ExcelFilePreview';
import { useToast } from '../hooks/useToast';

// Default values for a blank new template
const DEFAULT_NEW_TEMPLATE: Omit<ExportTemplate, 'id' | 'created_at' | 'updated_at' | 'is_system'> = {
  template_name: 'Custom Export Template',
  template_type: 'both',
  logo_path: '',
  logo_position: 'top-left',
  header_text: '{{institution_name}}\nMONTHLY VENDOR PAYMENTS REPORT',
  sub_header: 'Batch: {{batch_name}} | Period: {{batch_date_range}}',
  header_alignment: 'center',
  header_height: 70,
  header_show_line: 1,

  watermark_type: 'none',
  watermark_text: 'CONFIDENTIAL',
  watermark_image_path: '',
  watermark_opacity: 0.15,
  watermark_rotation: 45,

  certification_text: 'Certified that all receipts compiled in this report represent valid payments and services delivered to the hostel mess during the period. The expenditures have been checked against the daily store ledger entries.',
  certification_position: 'before_table',

  footer_text: 'AuditArk Ledger Automation Platform • Generated on {{current_date}}',
  footer_page_numbers: 1,
  footer_alignment: 'center',
  footer_height: 40,

  table_columns_json: JSON.stringify([
    { field: 'date', label: 'Date', width_pct: 12, align: 'center', format: 'date' },
    { field: 'vendor_name', label: 'Vendor', width_pct: 25, align: 'left', format: 'text' },
    { field: 'invoice_number', label: 'Invoice No', width_pct: 18, align: 'left', format: 'text' },
    { field: 'total_tax', label: 'Tax', width_pct: 15, align: 'right', format: 'currency' },
    { field: 'grand_total', label: 'Total Amount', width_pct: 20, align: 'right', format: 'currency' }
  ]),
  show_row_numbers: 1,
  signatures_json: JSON.stringify([
    { role: 'Accountant', label: 'Prepared By', position: 'left', required: true },
    { role: 'Mess Warden', label: 'Approved By', position: 'right', required: true }
  ]),

  primary_color: '#1F4E79',
  font_family: 'Helvetica',
  font_size: 11,

  logo_layout: 'stacked',
  logo_width: 80,
  is_double_page: 0,
  layout: 'table',
  voucher_json: null,
  source_file: null,
  category: 'statements',

  is_default: 0
};

export default function TemplateBuilder() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { addToast } = useToast();

  const templateId = id ? parseInt(id) : undefined;
  const isEditMode = !!templateId;

  const { data: template, isLoading: isFetching } = useTemplate(templateId);
  const createMutation = useCreateTemplate();
  const updateMutation = useUpdateTemplate();
  const uploadLogoMutation = useUploadLogo();

  // Accordion active sections
  const [activeSections, setActiveSections] = useState<Record<string, boolean>>({
    general: true,
    voucher: true,
    header: false,
    watermark: false,
    certification: false,
    columns: false,
    signatures: false,
    theme: false,
    footer: false
  });

  // Local form state
  const [formState, setFormState] = useState<Omit<ExportTemplate, 'id' | 'created_at' | 'updated_at' | 'is_system'>>({
    ...DEFAULT_NEW_TEMPLATE
  });

  // Initialize state on edit mode
  useEffect(() => {
    if (isEditMode && template) {
      setFormState({
        template_name: template.template_name,
        template_type: template.template_type,
        logo_path: template.logo_path || '',
        logo_position: template.logo_position || 'top-left',
        header_text: template.header_text || '',
        sub_header: template.sub_header || '',
        header_alignment: template.header_alignment || 'center',
        header_height: template.header_height,
        header_show_line: template.header_show_line,
        watermark_type: template.watermark_type,
        watermark_text: template.watermark_text || '',
        watermark_image_path: template.watermark_image_path || '',
        watermark_opacity: template.watermark_opacity,
        watermark_rotation: template.watermark_rotation,
        certification_text: template.certification_text || '',
        certification_position: template.certification_position,
        footer_text: template.footer_text || '',
        footer_page_numbers: template.footer_page_numbers,
        footer_alignment: template.footer_alignment,
        footer_height: template.footer_height,
        table_columns_json: template.table_columns_json,
        show_row_numbers: template.show_row_numbers,
        signatures_json: template.signatures_json,
        primary_color: template.primary_color,
        font_family: template.font_family,
        font_size: template.font_size,
        is_default: template.is_default,
        logo_layout: template.logo_layout || 'stacked',
        logo_width: template.logo_width || 80,
        is_double_page: template.is_double_page || 0,
        layout: template.layout || 'table',
        voucher_json: template.voucher_json || null,
        source_file: template.source_file || null,
        category: template.category || 'statements'
      });
    }
  }, [isEditMode, template]);

  const toggleSection = (section: string) => {
    setActiveSections(prev => ({
      ...prev,
      [section]: !prev[section]
    }));
  };

  const handleFieldChange = (key: keyof typeof formState, value: any) => {
    setFormState(prev => ({
      ...prev,
      [key]: value
    }));
  };

  // Safe JSON Parsing for column list state
  const columnsList = useMemo<TableColumnDef[]>(() => {
    try {
      return JSON.parse(formState.table_columns_json);
    } catch {
      return [];
    }
  }, [formState.table_columns_json]);

  const handleColumnsChange = (newCols: TableColumnDef[]) => {
    handleFieldChange('table_columns_json', JSON.stringify(newCols));
  };

  // Safe JSON Parsing for signature list state
  const signaturesList = useMemo<SignatureBlock[]>(() => {
    try {
      return JSON.parse(formState.signatures_json);
    } catch {
      return [];
    }
  }, [formState.signatures_json]);

  const handleSignaturesChange = (newSigs: SignatureBlock[]) => {
    handleFieldChange('signatures_json', JSON.stringify(newSigs));
  };

  // Handle image upload and store relative path
  const handleLogoUpload = async (e: React.ChangeEvent<HTMLInputElement>, field: 'logo_path' | 'watermark_image_path') => {
    const file = e.target.files?.[0];
    if (!file) return;

    try {
      const res = await uploadLogoMutation.mutateAsync(file);
      handleFieldChange(field, res.logo_url);
      addToast('Image uploaded successfully', 'success');
    } catch (err) {
      addToast('Failed to upload image. Make sure it is a valid format.', 'error');
    }
  };

  const handleSave = () => {
    // Basic validation
    if (!formState.template_name.trim()) {
      addToast('Template name is required', 'error');
      return;
    }

    if (formState.layout === 'excel_file' && !formState.source_file) {
      addToast('Upload your Excel form first', 'error');
      return;
    }

    // Verify column width sums
    let totalColWidth = 0;
    if (formState.layout !== 'excel_file') try {
      const cols = JSON.parse(formState.table_columns_json) as TableColumnDef[];
      totalColWidth = cols.reduce((sum, c) => sum + (c.width_pct || 0), 0);
    } catch {}

    if (totalColWidth > 0 && totalColWidth !== 100) {
      addToast(`Column width percentages must sum to 100% (currently ${totalColWidth}%)`, 'warning');
    }

    const payload = {
      ...formState
    };

    if (isEditMode && templateId) {
      updateMutation.mutate(
        { id: templateId, payload },
        {
          onSuccess: () => {
            addToast('Template updated successfully', 'success');
            navigate('/templates');
          },
          onError: (err: any) => {
            const detail = err.response?.data?.detail || 'Failed to update template';
            addToast(detail, 'error');
          }
        }
      );
    } else {
      createMutation.mutate(payload, {
        onSuccess: () => {
          addToast('Template created successfully', 'success');
          navigate('/templates');
        },
        onError: (err: any) => {
          const detail = err.response?.data?.detail || 'Failed to create template';
          addToast(detail, 'error');
        }
      });
    }
  };

  const isSaving = createMutation.isPending || updateMutation.isPending;

  if (isEditMode && isFetching) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 bg-slate-50/50">
        <div className="w-10 h-10 border-4 border-t-transparent border-[#1F4E79] rounded-full animate-spin"></div>
        <span className="text-slate-500 text-sm font-medium">Loading template editor...</span>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col bg-slate-50">
      {/* Dynamic Header Workspace panel */}
      <div className="flex items-center justify-between px-6 py-4 bg-white border-b border-slate-200 shadow-sm shrink-0">
        <div className="flex items-center gap-3">
          <button
            onClick={() => navigate('/templates')}
            className="p-2 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded-lg transition-all"
            title="Back to templates"
          >
            <ArrowLeft size={18} />
          </button>
          <div>
            <h1 className="text-lg font-bold text-slate-800 flex items-center gap-2">
              {isEditMode ? 'Edit Export Template' : 'Create New Template'}
              {isEditMode && template?.is_system === 1 && (
                <span className="text-[10px] bg-slate-100 border text-slate-500 font-bold px-2 py-0.5 rounded uppercase tracking-wider">
                  Built-In
                </span>
              )}
            </h1>
            <p className="text-xs text-slate-400 font-medium">
              Configure headers, tables, footers, signature slots, and custom watermarks.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={() => navigate('/templates')}
            className="px-4 py-2 border border-slate-200 text-slate-600 rounded-lg text-xs font-bold hover:bg-slate-50 active:scale-95 transition-all"
          >
            Cancel
          </button>
          <button
            onClick={handleSave}
            disabled={isSaving}
            className="flex items-center gap-1.5 rounded-lg bg-[#1F4E79] px-4 py-2 text-xs font-bold text-white shadow hover:bg-[#163a5c] active:scale-95 transition-all disabled:opacity-50"
          >
            <Save size={14} />
            {isSaving ? 'Saving...' : isEditMode ? 'Save Updates' : 'Create Template'}
          </button>
        </div>
      </div>

      {/* Main Designer Grid Workspace */}
      <div className="flex flex-1 min-h-0 overflow-hidden">
        {/* Left Settings sidebar */}
        <div className="w-[42%] border-r border-slate-200 bg-white flex flex-col min-h-0 overflow-y-auto">
          <div className="p-4 border-b border-slate-100 bg-slate-50/50 flex items-center gap-2 text-xs font-bold text-slate-600 uppercase tracking-wider">
            <SettingsIcon size={15} className="text-slate-400" />
            Configuration Sections
          </div>

          <div className="divide-y divide-slate-100 flex-1">
            {/* Accordion 1: General Info */}
            <div className="flex flex-col">
              <button
                onClick={() => toggleSection('general')}
                className="flex items-center justify-between w-full p-4 font-bold text-slate-700 hover:bg-slate-50 transition-colors text-left"
              >
                <span className="flex items-center gap-2 text-sm">
                  <SettingsIcon size={16} className="text-[#1F4E79]" />
                  1. General Info
                </span>
                {activeSections.general ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
              </button>
              {activeSections.general && (
                <div className="px-5 pb-5 pt-1 flex flex-col gap-4">
                  {/* Template Name */}
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Template Name</label>
                    <input
                      type="text"
                      value={formState.template_name}
                      onChange={(e) => handleFieldChange('template_name', e.target.value)}
                      className="w-full text-sm p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/20 focus:border-[#1F4E79] bg-white font-semibold"
                      placeholder="e.g., Monthly Warden Report"
                    />
                  </div>

                  {/* Layout: table report or purchase voucher */}
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Format Type</label>
                    <div className="flex gap-2">
                      {([['table', 'Table report', 'Rows & columns ledger'], ['voucher', 'Purchase voucher', 'Payment form + certificate page'], ['excel_file', 'My Excel file', 'Fill your own .xlsx form']] as const).map(([val, title, hint]) => (
                        <button
                          key={val}
                          type="button"
                          onClick={() => setFormState(prev => ({
                            ...prev,
                            layout: val,
                            ...(val === 'excel_file' ? { template_type: 'excel' as const } : {}),
                            // voucher_json holds different settings per layout
                            ...(val !== (prev.layout || 'table') ? { voucher_json: null } : {}),
                          }))}
                          className={`flex flex-col items-start gap-0.5 px-3 py-2 rounded-xl border text-left flex-1 transition-all ${
                            (formState.layout || 'table') === val
                              ? 'bg-slate-100 text-[#1F4E79] border-slate-300'
                              : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'
                          }`}
                        >
                          <span className="text-xs font-bold">{title}</span>
                          <span className="text-[10px] text-slate-400">{hint}</span>
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Gallery category */}
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Category</label>
                    <select
                      value={formState.category || 'statements'}
                      onChange={(e) => handleFieldChange('category', e.target.value as TemplateCategory)}
                      className="w-full text-sm p-2.5 rounded-xl border border-slate-200 bg-white"
                    >
                      {TEMPLATE_CATEGORIES.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}
                    </select>
                    <span className="text-[10px] text-slate-400">Where this template appears in the Template Library filters.</span>
                  </div>

                  {/* Template Type */}
                  {formState.layout !== 'excel_file' && (
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Supported Formats</label>
                    <div className="flex gap-2">
                      {(['pdf', 'excel', 'both'] as const).map((type) => (
                        <button
                          key={type}
                          type="button"
                          onClick={() => handleFieldChange('template_type', type)}
                          className={`flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl border text-xs font-bold flex-1 transition-all ${
                            formState.template_type === type
                              ? 'bg-slate-100 text-[#1F4E79] border-slate-300'
                              : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'
                          }`}
                        >
                          {type === 'pdf' ? (
                            <>
                              <FileText size={14} className="text-red-600" />
                              PDF
                            </>
                          ) : type === 'excel' ? (
                            <>
                              <FileSpreadsheet size={14} className="text-emerald-600" />
                              Excel
                            </>
                          ) : (
                            <>
                              <FileText size={14} className="text-[#1F4E79]" />
                              Both
                            </>
                          )}
                        </button>
                      ))}
                    </div>
                  </div>
                  )}

                  {/* Set System Default checkbox */}
                  <label className="flex items-center gap-2.5 mt-2 bg-slate-50 p-3 rounded-xl border border-slate-100 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={formState.is_default === 1}
                      onChange={(e) => handleFieldChange('is_default', e.target.checked ? 1 : 0)}
                      className="w-4.5 h-4.5 rounded border-slate-300 text-[#1F4E79] focus:ring-[#1F4E79] shrink-0"
                    />
                    <div className="flex flex-col">
                      <span className="text-xs font-bold text-slate-700">Set as System-wide Default</span>
                      <span className="text-[10px] text-slate-400">Pre-select this template in all exports.</span>
                    </div>
                  </label>

                  {/* Enable Double-Page Institutional Layout */}
                  {(formState.layout || 'table') === 'table' && (
                  <label className="flex items-center gap-2.5 bg-slate-50 p-3 rounded-xl border border-slate-100 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={formState.is_double_page === 1}
                      onChange={(e) => handleFieldChange('is_double_page', e.target.checked ? 1 : 0)}
                      className="w-4.5 h-4.5 rounded border-slate-300 text-[#1F4E79] focus:ring-[#1F4E79] shrink-0"
                    />
                    <div className="flex flex-col">
                      <span className="text-xs font-bold text-slate-700">Enable Double-Page Institutional Layout</span>
                      <span className="text-[10px] text-slate-400">Page 1: Ledger Table Grid, Page 2: Certification Voucher.</span>
                    </div>
                  </label>
                  )}
                </div>
              )}
            </div>

            {formState.layout === 'excel_file' ? (
              <div className="flex flex-col">
                <div className="flex items-center gap-2 p-4 text-sm font-bold text-slate-700">
                  <FileSpreadsheet size={16} className="text-emerald-600" />
                  Your Excel Form
                </div>
                <ExcelFileSettings
                  sourceFile={formState.source_file}
                  optionsJson={formState.voucher_json}
                  onSourceChange={(path) => handleFieldChange('source_file', path)}
                  onOptionsChange={(json) => handleFieldChange('voucher_json', json)}
                />
              </div>
            ) : (<>
            {/* Accordion 2: Header Section */}
            <div className="flex flex-col">
              <button
                onClick={() => toggleSection('header')}
                className="flex items-center justify-between w-full p-4 font-bold text-slate-700 hover:bg-slate-50 transition-colors text-left"
              >
                <span className="flex items-center gap-2 text-sm">
                  <Heading size={16} className="text-[#1F4E79]" />
                  2. Header Customization
                </span>
                {activeSections.header ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
              </button>
              {activeSections.header && (
                <div className="px-5 pb-5 pt-1 flex flex-col gap-4">
                  {/* Logo upload */}
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Logo Image</label>
                    <div className="flex items-center gap-3">
                      <label className="flex items-center justify-center gap-1.5 px-3 py-2 bg-slate-100 border border-slate-200 text-xs font-bold text-slate-600 rounded-lg cursor-pointer hover:bg-slate-200 transition-all shrink-0">
                        <ImageIcon size={14} />
                        Choose Logo Image
                        <input
                          type="file"
                          accept="image/*"
                          onChange={(e) => handleLogoUpload(e, 'logo_path')}
                          className="hidden"
                        />
                      </label>
                      {formState.logo_path ? (
                        <div className="flex items-center gap-2 overflow-hidden flex-1">
                          <img
                            src={resolveImagePath(formState.logo_path)}
                            alt="Logo preview"
                            className="h-8 max-w-[80px] object-contain rounded border border-slate-100 p-0.5 bg-slate-50"
                          />
                          <button
                            type="button"
                            onClick={() => handleFieldChange('logo_path', '')}
                            className="text-[10px] font-bold text-red-500 hover:underline"
                          >
                            Remove
                          </button>
                        </div>
                      ) : (
                        <span className="text-[10px] text-slate-400">No logo image selected</span>
                      )}
                    </div>
                  </div>

                  {/* Logo Layout Toggle */}
                  {formState.logo_path && (
                    <div className="flex flex-col gap-1.5">
                      <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Logo Layout</label>
                      <div className="flex gap-2">
                        {(['stacked', 'parallel'] as const).map((layout) => (
                          <button
                            key={layout}
                            type="button"
                            onClick={() => handleFieldChange('logo_layout', layout)}
                            className={`px-3 py-1.5 rounded-lg border text-xs font-semibold flex-1 transition-all ${
                              (formState.logo_layout || 'stacked') === layout
                                ? 'bg-slate-100 text-[#1F4E79] border-slate-300 font-bold'
                                : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'
                            }`}
                          >
                            {layout === 'stacked' ? 'Stacked' : 'Parallel'}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Logo Width Slider (Parallel only) */}
                  {formState.logo_path && (formState.logo_layout || 'stacked') === 'parallel' && (
                    <div className="flex flex-col gap-1.5">
                      <div className="flex justify-between items-center">
                        <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Logo Width</label>
                        <span className="text-xs font-bold text-[#1F4E79]">{formState.logo_width || 80} px</span>
                      </div>
                      <input
                        type="range"
                        min="30"
                        max="200"
                        value={formState.logo_width || 80}
                        onChange={(e) => handleFieldChange('logo_width', parseInt(e.target.value))}
                        className="w-full h-1.5 bg-slate-200 rounded-lg appearance-none cursor-pointer accent-[#1F4E79]"
                      />
                    </div>
                  )}

                  {/* Logo Position (Stacked only) */}
                  {formState.logo_path && (formState.logo_layout || 'stacked') === 'stacked' && (
                    <div className="flex flex-col gap-1.5">
                      <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Logo Position</label>
                      <div className="flex gap-2">
                        {(['top-left', 'top-center', 'top-right'] as const).map((pos) => (
                          <button
                            key={pos}
                            type="button"
                            onClick={() => handleFieldChange('logo_position', pos)}
                            className={`px-3 py-1.5 rounded-lg border text-xs font-semibold flex-1 transition-all ${
                              formState.logo_position === pos
                                ? 'bg-slate-100 text-[#1F4E79] border-slate-300 font-bold'
                                : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'
                            }`}
                          >
                            {pos === 'top-left' ? 'Left' : pos === 'top-center' ? 'Center' : 'Right'}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Header Alignment */}
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Text Alignment</label>
                    <div className="flex gap-2">
                      {(['left', 'center', 'right'] as const).map((align) => (
                        <button
                          key={align}
                          type="button"
                          onClick={() => handleFieldChange('header_alignment', align)}
                          className={`px-3 py-1.5 rounded-lg border text-xs font-semibold flex-1 transition-all ${
                            formState.header_alignment === align
                              ? 'bg-slate-100 text-[#1F4E79] border-slate-300 font-bold'
                              : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'
                          }`}
                        >
                          {align === 'left' ? 'Left' : align === 'center' ? 'Center' : 'Right'}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Header Height */}
                  <div className="flex flex-col gap-1.5">
                    <div className="flex justify-between items-center">
                      <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Header Height / Padding</label>
                      <span className="text-xs font-bold text-[#1F4E79]">{formState.header_height} px</span>
                    </div>
                    <input
                      type="range"
                      min="30"
                      max="150"
                      value={formState.header_height}
                      onChange={(e) => handleFieldChange('header_height', parseInt(e.target.value))}
                      className="w-full h-1.5 bg-slate-200 rounded-lg appearance-none cursor-pointer accent-[#1F4E79]"
                    />
                  </div>

                  {/* Divider line */}
                  <label className="flex items-center gap-2 cursor-pointer mt-1">
                    <input
                      type="checkbox"
                      checked={formState.header_show_line === 1}
                      onChange={(e) => handleFieldChange('header_show_line', e.target.checked ? 1 : 0)}
                      className="w-4 h-4 rounded border-slate-300 text-[#1F4E79] focus:ring-[#1F4E79]"
                    />
                    <span className="text-xs font-bold text-slate-700">Show primary color divider line below header</span>
                  </label>

                  {/* Header text with autocomplete */}
                  <VariableAutocomplete
                    label="Header Main Title"
                    value={formState.header_text || ''}
                    onChange={(val) => handleFieldChange('header_text', val)}
                    placeholder="Enter main heading text..."
                    rows={2}
                    description="Configure the primary document heading. Supports variable tags like {{institution_name}}."
                  />

                  {/* Sub header with autocomplete */}
                  <VariableAutocomplete
                    label="Header Sub Title"
                    value={formState.sub_header || ''}
                    onChange={(val) => handleFieldChange('sub_header', val)}
                    placeholder="Enter sub-heading text..."
                    rows={2}
                    description="Optional line below the main heading. Supports {{batch_name}}, {{batch_date_range}}, etc."
                  />
                </div>
              )}
            </div>

            {formState.layout === 'voucher' && (
              <div className="flex flex-col">
                <button
                  onClick={() => toggleSection('voucher')}
                  className="flex items-center justify-between w-full p-4 font-bold text-slate-700 hover:bg-slate-50 transition-colors text-left"
                >
                  <span className="flex items-center gap-2 text-sm">
                    <FileText size={16} className="text-[#1F4E79]" />
                    Voucher Settings
                  </span>
                  {activeSections.voucher ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                </button>
                {activeSections.voucher && (
                  <VoucherSettings
                    value={formState.voucher_json}
                    onChange={(json) => handleFieldChange('voucher_json', json)}
                  />
                )}
              </div>
            )}

            {/* Accordion 3: Background Watermark Section */}
            <div className="flex flex-col">
              <button
                onClick={() => toggleSection('watermark')}
                className="flex items-center justify-between w-full p-4 font-bold text-slate-700 hover:bg-slate-50 transition-colors text-left"
              >
                <span className="flex items-center gap-2 text-sm">
                  <Fingerprint size={16} className="text-[#1F4E79]" />
                  3. Background Watermark
                </span>
                {activeSections.watermark ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
              </button>
              {activeSections.watermark && (
                <div className="px-5 pb-5 pt-1 flex flex-col gap-4">
                  {/* Watermark Type */}
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Watermark Type</label>
                    <div className="flex gap-2">
                      {(['none', 'text', 'image'] as const).map((type) => (
                        <button
                          key={type}
                          type="button"
                          onClick={() => handleFieldChange('watermark_type', type)}
                          className={`px-3 py-1.5 rounded-lg border text-xs font-semibold flex-1 transition-all ${
                            formState.watermark_type === type
                              ? 'bg-slate-100 text-[#1F4E79] border-slate-300 font-bold'
                              : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'
                          }`}
                        >
                          {type === 'none' ? 'No Watermark' : type === 'text' ? 'Diagonal Text' : 'Centered Image'}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Watermark Text details */}
                  {formState.watermark_type === 'text' && (
                    <div className="flex flex-col gap-1.5">
                      <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Watermark Text</label>
                      <input
                        type="text"
                        value={formState.watermark_text || ''}
                        onChange={(e) => handleFieldChange('watermark_text', e.target.value)}
                        placeholder="e.g., CONFIDENTIAL, DRAFT"
                        className="w-full text-sm p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/20 focus:border-[#1F4E79] bg-white font-semibold"
                      />
                    </div>
                  )}

                  {/* Watermark Image upload */}
                  {formState.watermark_type === 'image' && (
                    <div className="flex flex-col gap-1.5 bg-slate-50 p-3 rounded-xl border border-slate-100">
                      <span className="text-[10px] text-slate-400 font-bold uppercase tracking-wider block mb-1">
                        Select Watermark Image
                      </span>
                      {formState.logo_path ? (
                        <p className="text-xs text-slate-600 font-medium">
                          Uses your uploaded header logo image as the background watermark.
                        </p>
                      ) : (
                        <div className="flex flex-col gap-2">
                          <p className="text-xs text-red-500 font-semibold flex items-center gap-1">
                            <AlertTriangle size={12} />
                            Please upload a header logo first.
                          </p>
                          <button
                            type="button"
                            onClick={() => toggleSection('header')}
                            className="text-xs text-left font-bold text-[#1F4E79] hover:underline"
                          >
                            Upload logo inside Header section →
                          </button>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Opacity and Rotation */}
                  {formState.watermark_type !== 'none' && (
                    <>
                      {/* Opacity Slider */}
                      <div className="flex flex-col gap-1.5">
                        <div className="flex justify-between items-center">
                          <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Opacity (Transparency)</label>
                          <span className="text-xs font-bold text-[#1F4E79]">
                            {Math.round((formState.watermark_opacity ?? 0.15) * 100)} %
                          </span>
                        </div>
                        <input
                          type="range"
                          min="0.02"
                          max="0.4"
                          step="0.01"
                          value={formState.watermark_opacity}
                          onChange={(e) => handleFieldChange('watermark_opacity', parseFloat(e.target.value))}
                          className="w-full h-1.5 bg-slate-200 rounded-lg appearance-none cursor-pointer accent-[#1F4E79]"
                        />
                        <span className="text-[10px] text-slate-400">Keep low (5% - 15%) to avoid blocking reading layout.</span>
                      </div>

                      {/* Rotation Angle */}
                      {formState.watermark_type === 'text' && (
                        <div className="flex flex-col gap-1.5">
                          <div className="flex justify-between items-center">
                            <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Diagonal Angle (Degrees)</label>
                            <span className="text-xs font-bold text-[#1F4E79]">{formState.watermark_rotation} °</span>
                          </div>
                          <input
                            type="range"
                            min="0"
                            max="90"
                            value={formState.watermark_rotation}
                            onChange={(e) => handleFieldChange('watermark_rotation', parseInt(e.target.value))}
                            className="w-full h-1.5 bg-slate-200 rounded-lg appearance-none cursor-pointer accent-[#1F4E79]"
                          />
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}
            </div>

            {formState.layout !== 'voucher' && (<>
            {/* Accordion 4: Certification Block */}
            <div className="flex flex-col">
              <button
                onClick={() => toggleSection('certification')}
                className="flex items-center justify-between w-full p-4 font-bold text-slate-700 hover:bg-slate-50 transition-colors text-left"
              >
                <span className="flex items-center gap-2 text-sm">
                  <PenTool size={16} className="text-[#1F4E79]" />
                  4. Certification Block
                </span>
                {activeSections.certification ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
              </button>
              {activeSections.certification && (
                <div className="px-5 pb-5 pt-1 flex flex-col gap-4">
                  {/* Position alignment */}
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Block Placement</label>
                    <div className="flex gap-2">
                      {(['before_table', 'after_table', 'bottom'] as const).map((pos) => (
                        <button
                          key={pos}
                          type="button"
                          onClick={() => handleFieldChange('certification_position', pos)}
                          className={`px-3 py-1.5 rounded-lg border text-xs font-semibold flex-1 transition-all ${
                            formState.certification_position === pos
                              ? 'bg-slate-100 text-[#1F4E79] border-slate-300 font-bold'
                              : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'
                          }`}
                        >
                          {pos === 'before_table' ? 'Before Table' : pos === 'after_table' ? 'After Table' : 'Bottom'}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Certification Text wrapper */}
                  <VariableAutocomplete
                    label="Certification Declaration Text"
                    value={formState.certification_text || ''}
                    onChange={(val) => handleFieldChange('certification_text', val)}
                    placeholder="Enter formal declaration text..."
                    rows={4}
                    description="Official sign-off declaration text included in exports. Supports dynamic tags like {{total_amount}}, {{total_receipts}}."
                  />
                </div>
              )}
            </div>

            {/* Accordion 5: Table Columns picker */}
            <div className="flex flex-col">
              <button
                onClick={() => toggleSection('columns')}
                className="flex items-center justify-between w-full p-4 font-bold text-slate-700 hover:bg-slate-50 transition-colors text-left"
              >
                <span className="flex items-center gap-2 text-sm">
                  <AlignJustify size={16} className="text-[#1F4E79]" />
                  5. Table Columns (Dynamic)
                </span>
                {activeSections.columns ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
              </button>
              {activeSections.columns && (
                <div className="px-5 pb-5 pt-1">
                  <div className="flex flex-col gap-4">
                    {/* Show Row numbers */}
                    <label className="flex items-center gap-2 cursor-pointer mt-1 bg-slate-50 p-2.5 rounded-xl border border-slate-100">
                      <input
                        type="checkbox"
                        checked={formState.show_row_numbers === 1}
                        onChange={(e) => handleFieldChange('show_row_numbers', e.target.checked ? 1 : 0)}
                        className="w-4 h-4 rounded border-slate-300 text-[#1F4E79] focus:ring-[#1F4E79]"
                      />
                      <div className="flex flex-col">
                        <span className="text-xs font-bold text-slate-700">Display Row Numbers Column</span>
                        <span className="text-[10px] text-slate-400">Inserts a serial number column ("#") at index 0.</span>
                      </div>
                    </label>

                    <ColumnPicker
                      columns={columnsList}
                      onChange={handleColumnsChange}
                    />
                  </div>
                </div>
              )}
            </div>

            {/* Accordion 6: Signatures lists */}
            <div className="flex flex-col">
              <button
                onClick={() => toggleSection('signatures')}
                className="flex items-center justify-between w-full p-4 font-bold text-slate-700 hover:bg-slate-50 transition-colors text-left"
              >
                <span className="flex items-center gap-2 text-sm">
                  <PenTool size={16} className="text-[#1F4E79]" />
                  6. Signature Sign-offs
                </span>
                {activeSections.signatures ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
              </button>
              {activeSections.signatures && (
                <div className="px-5 pb-5 pt-1">
                  <SignatureDesigner
                    signatures={signaturesList}
                    onChange={handleSignaturesChange}
                  />
                </div>
              )}
            </div>

            </>)}

            {formState.layout !== 'voucher' && (<>
            {/* Accordion 7: Theme & Typography */}
            <div className="flex flex-col">
              <button
                onClick={() => toggleSection('theme')}
                className="flex items-center justify-between w-full p-4 font-bold text-slate-700 hover:bg-slate-50 transition-colors text-left"
              >
                <span className="flex items-center gap-2 text-sm">
                  <Palette size={16} className="text-[#1F4E79]" />
                  7. Theme & Typography
                </span>
                {activeSections.theme ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
              </button>
              {activeSections.theme && (
                <div className="px-5 pb-5 pt-1 flex flex-col gap-4">
                  {/* Primary Color hex */}
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Primary Color theme</label>
                    <div className="flex items-center gap-3 bg-slate-50 p-2.5 rounded-xl border border-slate-200">
                      <input
                        type="color"
                        value={formState.primary_color}
                        onChange={(e) => handleFieldChange('primary_color', e.target.value)}
                        className="w-10 h-10 border-0 rounded cursor-pointer shrink-0 bg-transparent p-0"
                      />
                      <div className="flex flex-col flex-1">
                        <input
                          type="text"
                          value={formState.primary_color}
                          onChange={(e) => handleFieldChange('primary_color', e.target.value)}
                          className="text-xs font-mono font-bold text-[#1F4E79] focus:outline-none uppercase bg-white border border-slate-200 px-2 py-1 rounded"
                        />
                        <span className="text-[10px] text-slate-400 mt-0.5">Applied to table headers, underlines, and accents.</span>
                      </div>
                    </div>
                  </div>

                  {/* Font Family */}
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Primary Document Font</label>
                    <select
                      value={formState.font_family}
                      onChange={(e) => handleFieldChange('font_family', e.target.value)}
                      className="w-full text-sm p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:border-[#1F4E79] bg-white font-semibold"
                    >
                      <option value="Helvetica">Helvetica (Clean Sans-Serif)</option>
                      <option value="Times-Roman">Times-Roman (Formal Serif)</option>
                      <option value="Courier">Courier (Typewriter Monospace)</option>
                    </select>
                  </div>

                  {/* Font size */}
                  <div className="flex flex-col gap-1.5">
                    <div className="flex justify-between items-center">
                      <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Base Font Size</label>
                      <span className="text-xs font-bold text-[#1F4E79]">{formState.font_size} pt</span>
                    </div>
                    <input
                      type="range"
                      min="9"
                      max="14"
                      value={formState.font_size}
                      onChange={(e) => handleFieldChange('font_size', parseInt(e.target.value))}
                      className="w-full h-1.5 bg-slate-200 rounded-lg appearance-none cursor-pointer accent-[#1F4E79]"
                    />
                  </div>
                </div>
              )}
            </div>

            {/* Accordion 8: Footer Section */}
            <div className="flex flex-col">
              <button
                onClick={() => toggleSection('footer')}
                className="flex items-center justify-between w-full p-4 font-bold text-slate-700 hover:bg-slate-50 transition-colors text-left"
              >
                <span className="flex items-center gap-2 text-sm">
                  <AlignJustify size={16} className="text-[#1F4E79]" />
                  8. Footer Customization
                </span>
                {activeSections.footer ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
              </button>
              {activeSections.footer && (
                <div className="px-5 pb-5 pt-1 flex flex-col gap-4">
                  {/* Footer text alignment */}
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Footer Alignment</label>
                    <div className="flex gap-2">
                      {(['left', 'center', 'right'] as const).map((align) => (
                        <button
                          key={align}
                          type="button"
                          onClick={() => handleFieldChange('footer_alignment', align)}
                          className={`px-3 py-1.5 rounded-lg border text-xs font-semibold flex-1 transition-all ${
                            formState.footer_alignment === align
                              ? 'bg-slate-100 text-[#1F4E79] border-slate-300 font-bold'
                              : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'
                          }`}
                        >
                          {align === 'left' ? 'Left' : align === 'center' ? 'Center' : 'Right'}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Show Page Numbers checkbox */}
                  <label className="flex items-center gap-2 cursor-pointer mt-1 bg-slate-50 p-2.5 rounded-xl border border-slate-100">
                    <input
                      type="checkbox"
                      checked={formState.footer_page_numbers === 1}
                      onChange={(e) => handleFieldChange('footer_page_numbers', e.target.checked ? 1 : 0)}
                      className="w-4 h-4 rounded border-slate-300 text-[#1F4E79] focus:ring-[#1F4E79]"
                    />
                    <div className="flex flex-col">
                      <span className="text-xs font-bold text-slate-700">Include Page Numbers</span>
                      <span className="text-[10px] text-slate-400">Displays "Page X of Y" in the footer right alignment.</span>
                    </div>
                  </label>

                  {/* Footer text height */}
                  <div className="flex flex-col gap-1.5">
                    <div className="flex justify-between items-center">
                      <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Footer Height / Padding</label>
                      <span className="text-xs font-bold text-[#1F4E79]">{formState.footer_height} px</span>
                    </div>
                    <input
                      type="range"
                      min="20"
                      max="80"
                      value={formState.footer_height}
                      onChange={(e) => handleFieldChange('footer_height', parseInt(e.target.value))}
                      className="w-full h-1.5 bg-slate-200 rounded-lg appearance-none cursor-pointer accent-[#1F4E79]"
                    />
                  </div>

                  {/* Footer Text with autocomplete */}
                  <VariableAutocomplete
                    label="Footer Bottom Text"
                    value={formState.footer_text || ''}
                    onChange={(val) => handleFieldChange('footer_text', val)}
                    placeholder="Enter document footer text..."
                    rows={2}
                    description="Formal footer text printed at bottom margin of exports. Supports dynamic tags like {{current_date}}."
                  />
                </div>
              )}
            </div>
            </>)}
            </>)}
          </div>
        </div>

        {/* Right Preview area (Large Screen sticky display) */}
        <div className="flex-1 flex flex-col items-center p-8 overflow-y-auto bg-slate-100">
          {formState.layout === 'voucher'
            ? <VoucherPdfPreview template={formState} />
            : formState.layout === 'excel_file'
              ? <ExcelFilePreview template={formState} />
              : <TemplatePreview template={formState} />}
        </div>
      </div>
    </div>
  );
}
