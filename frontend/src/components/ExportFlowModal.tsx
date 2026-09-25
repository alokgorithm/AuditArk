import { useState, useEffect, useMemo } from 'react';
import Modal from './modal/Modal';
import { 
  useTemplates, 
  useDefaultTemplate 
} from '../hooks/useTemplates';
import { useReceipts } from '../hooks/useReceipts';
import type { TableColumnDef } from '../types';
import { 
  FileText, 
  FileSpreadsheet, 
  CheckCircle2, 
  ArrowRight, 
  ArrowLeft, 
  Download, 
  Check,
  AlertCircle
} from 'lucide-react';
import { apiClient, withToken } from '../api/client';

interface ExportFlowModalProps {
  isOpen: boolean;
  onClose: () => void;
  filters: any; // Standard active filters from the parent component
}

export default function ExportFlowModal({ isOpen, onClose, filters }: ExportFlowModalProps) {
  const [activeStep, setActiveStep] = useState<number>(1);
  const [selectedTemplateId, setSelectedTemplateId] = useState<number | null>(null);
  const [exportFormat, setExportFormat] = useState<'pdf' | 'excel'>('pdf');
  const [columns, setColumns] = useState<(TableColumnDef & { enabled: boolean })[]>([]);

  // Fetch templates lists
  const { data: templates = [], isLoading: isLoadingTemplates } = useTemplates();
  const { data: defaultTemplate } = useDefaultTemplate();

  // Fetch receipt count matching current filters
  const { data: receiptsData, isLoading: isLoadingReceipts } = useReceipts(filters);
  const receiptCount = receiptsData?.count ?? 0;

  // Initialize selected template with the system-wide default
  useEffect(() => {
    if (isOpen) {
      setActiveStep(1);
      if (defaultTemplate) {
        setSelectedTemplateId(defaultTemplate.id);
      } else if (templates.length > 0) {
        setSelectedTemplateId(templates[0].id);
      }
    }
  }, [isOpen, defaultTemplate, templates]);

  // Load and update columns configuration when selected template changes
  const selectedTemplate = useMemo(() => {
    return templates.find(t => t.id === selectedTemplateId) || null;
  }, [selectedTemplateId, templates]);

  useEffect(() => {
    if (selectedTemplate?.table_columns_json) {
      try {
        const parsedCols: TableColumnDef[] = JSON.parse(selectedTemplate.table_columns_json);
        setColumns(parsedCols.map(c => ({ ...c, enabled: true })));
      } catch {
        setColumns([]);
      }
    } else {
      setColumns([]);
    }
  }, [selectedTemplate]);

  // Navigate steps
  const nextStep = () => {
    if (activeStep < 4) {
      setActiveStep(activeStep + 1);
    }
  };

  const prevStep = () => {
    if (activeStep > 1) {
      setActiveStep(activeStep - 1);
    }
  };

  // Trigger export file download
  const handleExport = () => {
    if (!selectedTemplate) return;

    const baseUrl = exportFormat === 'pdf' ? '/api/export/pdf/v2' : '/api/export/excel/v2';

    const queryParams = new URLSearchParams();
    if (selectedTemplateId) {
      queryParams.append('template_id', selectedTemplateId.toString());
    }

    // Filter columns that are toggled "enabled" and pass them as serialized override JSON
    const activeCols = columns
      .filter(c => c.enabled)
      .map(({ enabled, ...rest }) => rest);
    
    queryParams.append('columns', JSON.stringify(activeCols));

    // Append active filters
    if (filters) {
      Object.entries(filters).forEach(([key, val]) => {
        if (val !== undefined && val !== null && val !== '') {
          queryParams.append(key, val.toString());
        }
      });
    }

    const downloadUrl = `${apiClient.defaults.baseURL || ''}${baseUrl}?${queryParams.toString()}`;
    window.open(withToken(downloadUrl), '_blank');
    onClose();
  };

  // Render filter pills for summary page
  const renderFilterSummary = () => {
    if (!filters || Object.keys(filters).length === 0) {
      return <span className="text-slate-400 text-xs font-semibold">No active filters (Exporting complete database receipts)</span>;
    }

    return (
      <div className="flex flex-wrap gap-1.5 mt-2">
        {Object.entries(filters).map(([key, val]) => {
          if (val === undefined || val === null || val === '') return null;
          let label = `${key.replace('_', ' ')}: ${val}`;
          if (key === 'batch_id') label = `Batch: ${val}`;
          if (key === 'hostel_no') label = `Hostel ${val}`;
          if (key === 'date_from') label = `From: ${val}`;
          if (key === 'date_to') label = `To: ${val}`;
          
          return (
            <span key={key} className="px-2 py-0.5 bg-slate-100 border border-slate-200 text-slate-700 text-[10px] font-bold rounded-full uppercase tracking-wider">
              {label}
            </span>
          );
        })}
      </div>
    );
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} size="lg">
      <div className="flex flex-col h-[540px]">
        {/* Step Indicator Header */}
        <div className="border-b border-slate-100 p-4 bg-slate-50/50 shrink-0">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
              <Download size={18} className="text-[#1F4E79]" />
              Template-Driven Export Wizard
            </h2>
            <span className="text-xs font-bold text-slate-500 bg-slate-200/80 px-2 py-0.5 rounded-full">
              Step {activeStep} of 4
            </span>
          </div>

          {/* Visual Step Chips */}
          <div className="flex items-center gap-2 mt-4">
            {[
              { num: 1, label: 'Design Template' },
              { num: 2, label: 'Table Fields' },
              { num: 3, label: 'Record Filters' },
              { num: 4, label: 'Download Document' }
            ].map((step) => (
              <div 
                key={step.num}
                className="flex-1 flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider relative"
              >
                <div 
                  className={`w-5 h-5 rounded-full flex items-center justify-center shrink-0 text-[10px] ${
                    activeStep >= step.num 
                      ? 'bg-[#1F4E79] text-white' 
                      : 'bg-slate-200 text-slate-500'
                  }`}
                >
                  {activeStep > step.num ? <Check size={11} /> : step.num}
                </div>
                <span className={`hidden sm:inline ${activeStep >= step.num ? 'text-slate-800' : 'text-slate-400'}`}>
                  {step.label}
                </span>
                {step.num < 4 && (
                  <div className={`hidden sm:block h-[1.5px] flex-1 ml-2 ${activeStep > step.num ? 'bg-[#1F4E79]' : 'bg-slate-200'}`} />
                )}
              </div>
            ))}
          </div>
        </div>

        {/* Wizard Main Panels */}
        <div className="flex-1 p-6 overflow-y-auto min-h-0 bg-white">
          {/* STEP 1: Select Export Template */}
          {activeStep === 1 && (
            <div className="flex flex-col gap-4 h-full">
              <div>
                <h3 className="text-sm font-bold text-slate-800">Select Document Layout Style</h3>
                <p className="text-xs text-slate-400 mt-0.5">Choose which visual theme, header, and column layout style to apply.</p>
              </div>

              {isLoadingTemplates ? (
                <div className="flex-1 flex items-center justify-center">
                  <div className="animate-spin rounded-full h-8 w-8 border-2 border-slate-300 border-t-[#1F4E79]" />
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 flex-1 overflow-y-auto pr-1">
                  {templates.map((tpl) => {
                    const isSelected = selectedTemplateId === tpl.id;
                    const colsCount = JSON.parse(tpl.table_columns_json || '[]').length;
                    
                    return (
                      <div 
                        key={tpl.id}
                        onClick={() => setSelectedTemplateId(tpl.id)}
                        className={`border rounded-xl p-3.5 cursor-pointer transition-all duration-200 select-none flex flex-col gap-2 relative ${
                          isSelected 
                            ? 'border-[#1F4E79] bg-slate-50/50 shadow-md ring-1 ring-[#1F4E79]/20' 
                            : 'border-slate-200 hover:border-slate-300 hover:bg-slate-50/20'
                        }`}
                      >
                        {isSelected && (
                          <CheckCircle2 size={16} className="text-[#1F4E79] absolute top-3 right-3" />
                        )}
                        
                        <div className="flex flex-col pr-6">
                          <span className="text-xs font-bold text-slate-800">{tpl.template_name}</span>
                          <span className="text-[10px] text-slate-400 uppercase font-semibold tracking-wider mt-0.5">
                            Font: {tpl.font_family} ({tpl.font_size}pt)
                          </span>
                        </div>

                        <div className="flex flex-wrap gap-1 mt-auto">
                          {tpl.is_default === 1 && (
                            <span className="px-1.5 py-0.5 bg-green-50 text-green-700 border border-green-200 text-[9px] font-bold rounded">
                              SYSTEM DEFAULT
                            </span>
                          )}
                          {tpl.is_system === 1 && (
                            <span className="px-1.5 py-0.5 bg-blue-50 text-blue-700 border border-blue-200 text-[9px] font-bold rounded">
                              BUILT-IN
                            </span>
                          )}
                          <span className="px-1.5 py-0.5 bg-slate-100 border border-slate-200 text-slate-600 text-[9px] font-bold rounded">
                            {colsCount} columns
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* STEP 2: Export-Time Dynamic Column Overrides */}
          {activeStep === 2 && (
            <div className="flex flex-col gap-4 h-full">
              <div>
                <h3 className="text-sm font-bold text-slate-800">Customize Table Columns</h3>
                <p className="text-xs text-slate-400 mt-0.5">Toggle checkboxes to include/exclude columns dynamically for this export.</p>
              </div>

              <div className="border border-slate-200 rounded-xl overflow-hidden flex flex-col flex-1">
                <div className="grid grid-cols-12 bg-slate-50 border-b border-slate-200 p-2.5 text-[10px] font-bold text-slate-500 uppercase tracking-wider">
                  <div className="col-span-1 text-center">Include</div>
                  <div className="col-span-4 pl-2">Column Name / Field</div>
                  <div className="col-span-3 text-center">Align</div>
                  <div className="col-span-2 text-center">Width</div>
                  <div className="col-span-2 text-center">Format</div>
                </div>

                <div className="flex-1 overflow-y-auto divide-y divide-slate-100 p-1">
                  {columns.map((col, idx) => (
                    <div 
                      key={col.field}
                      className={`grid grid-cols-12 items-center p-2.5 transition-colors ${
                        col.enabled ? 'bg-white' : 'bg-slate-50/50 opacity-60'
                      }`}
                    >
                      <div className="col-span-1 flex justify-center">
                        <input 
                          type="checkbox"
                          checked={col.enabled}
                          onChange={(e) => {
                            const newCols = [...columns];
                            newCols[idx].enabled = e.target.checked;
                            setColumns(newCols);
                          }}
                          className="h-4 w-4 rounded accent-[#1F4E79]"
                        />
                      </div>
                      
                      <div className="col-span-4 pl-2 flex flex-col">
                        <span className="text-xs font-bold text-slate-800">{col.label}</span>
                        <span className="text-[9px] text-slate-400 font-semibold uppercase">{col.field}</span>
                      </div>

                      <div className="col-span-3 text-center text-[10px] font-bold text-slate-600 uppercase">
                        {col.align}
                      </div>

                      <div className="col-span-2 text-center text-[10px] font-semibold text-slate-500">
                        {col.width_pct}%
                      </div>

                      <div className="col-span-2 text-center text-[10px] font-semibold text-slate-500 uppercase">
                        {col.format}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* STEP 3: Filters & Receipt Count Verification */}
          {activeStep === 3 && (
            <div className="flex flex-col gap-5 h-full justify-center">
              <div>
                <h3 className="text-sm font-bold text-slate-800">Verify Export Filter Constraints</h3>
                <p className="text-xs text-slate-400 mt-0.5">Please confirm the dataset and batch size before starting document generation.</p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
                {/* Count badge */}
                <div className="md:col-span-5 bg-slate-50 border border-slate-200 rounded-2xl p-6 text-center shadow-sm">
                  <span className="text-[10px] font-bold text-slate-400 uppercase tracking-widest block">Matching Receipts</span>
                  {isLoadingReceipts ? (
                    <div className="h-10 w-10 border-2 border-slate-200 border-t-[#1F4E79] animate-spin rounded-full mx-auto mt-4" />
                  ) : (
                    <span className="text-4xl font-extrabold text-slate-900 block mt-2 font-sans">
                      {receiptCount}
                    </span>
                  )}
                  <span className="text-[10px] font-bold text-green-700 bg-green-50 border border-green-200 px-2.5 py-0.5 rounded-full inline-block mt-3">
                    READY FOR COMPILING
                  </span>
                </div>

                {/* Filter info box */}
                <div className="md:col-span-7 flex flex-col gap-3">
                  <div className="border border-slate-200 rounded-xl p-4 bg-slate-50/50">
                    <span className="text-xs font-bold text-slate-500 block uppercase tracking-wider">Applied Export Filters</span>
                    {renderFilterSummary()}
                  </div>

                  {receiptCount === 0 && !isLoadingReceipts && (
                    <div className="flex items-start gap-2 text-red-600 bg-red-50 border border-red-100 rounded-xl p-3 text-xs leading-relaxed font-semibold">
                      <AlertCircle size={16} className="shrink-0 mt-0.5" />
                      <span>Warning: Your current filter criteria yielded 0 matching receipt rows. Document might generate empty table rows.</span>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* STEP 4: Select Format & Generate */}
          {activeStep === 4 && (
            <div className="flex flex-col gap-5 h-full justify-center">
              <div>
                <h3 className="text-sm font-bold text-slate-800">Choose Output File Format</h3>
                <p className="text-xs text-slate-400 mt-0.5">Ready to render! Select your preferred output document type.</p>
              </div>

              <div className="grid grid-cols-2 gap-4">
                {/* PDF Option Card */}
                <div 
                  onClick={() => setExportFormat('pdf')}
                  className={`border rounded-2xl p-5 cursor-pointer transition-all duration-200 flex flex-col items-center text-center gap-3 select-none ${
                    exportFormat === 'pdf'
                      ? 'border-[#1F4E79] bg-slate-50/50 shadow-md ring-1 ring-[#1F4E79]/20'
                      : 'border-slate-200 hover:border-slate-300 hover:bg-slate-50/20'
                  }`}
                >
                  <div className="w-12 h-12 bg-red-50 text-red-600 rounded-full flex items-center justify-center shrink-0 shadow-sm border border-red-100">
                    <FileText size={24} />
                  </div>
                  <div className="flex flex-col">
                    <span className="text-xs font-bold text-slate-800">Printable PDF Document</span>
                    <span className="text-[10px] text-slate-400 font-semibold mt-1">High-fidelity typography, header margins, signatures & text watermark.</span>
                  </div>
                  {exportFormat === 'pdf' && (
                    <CheckCircle2 size={16} className="text-[#1F4E79] mt-2" />
                  )}
                </div>

                {/* Excel Option Card */}
                <div 
                  onClick={() => setExportFormat('excel')}
                  className={`border rounded-2xl p-5 cursor-pointer transition-all duration-200 flex flex-col items-center text-center gap-3 select-none ${
                    exportFormat === 'excel'
                      ? 'border-[#1F4E79] bg-slate-50/50 shadow-md ring-1 ring-[#1F4E79]/20'
                      : 'border-slate-200 hover:border-slate-300 hover:bg-slate-50/20'
                  }`}
                >
                  <div className="w-12 h-12 bg-green-50 text-green-600 rounded-full flex items-center justify-center shrink-0 shadow-sm border border-green-100">
                    <FileSpreadsheet size={24} />
                  </div>
                  <div className="flex flex-col">
                    <span className="text-xs font-bold text-slate-800">Styled Excel Spreadsheet</span>
                    <span className="text-[10px] text-slate-400 font-semibold mt-1">Summation formulas, dynamic header rows, zebra styling & auto-fit columns.</span>
                  </div>
                  {exportFormat === 'excel' && (
                    <CheckCircle2 size={16} className="text-[#1F4E79] mt-2" />
                  )}
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Wizard Navigation Footer */}
        <div className="border-t border-slate-100 p-4 bg-slate-50/50 flex justify-between shrink-0">
          <button
            type="button"
            onClick={activeStep === 1 ? onClose : prevStep}
            className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-bold text-slate-700 hover:bg-slate-100 transition flex items-center gap-1.5"
          >
            {activeStep === 1 ? 'Cancel' : (
              <>
                <ArrowLeft size={14} />
                Back
              </>
            )}
          </button>

          {activeStep === 4 ? (
            <button
              type="button"
              onClick={handleExport}
              disabled={receiptCount === 0}
              className="rounded-xl bg-[#1F4E79] hover:bg-[#163b5c] px-5 py-2 text-xs font-bold text-white shadow-md hover:shadow-lg transition flex items-center gap-1.5 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <Download size={14} />
              Generate & Download
            </button>
          ) : (
            <button
              type="button"
              onClick={nextStep}
              className="rounded-xl bg-[#1F4E79] hover:bg-[#163b5c] px-5 py-2 text-xs font-bold text-white shadow-md hover:shadow-lg transition flex items-center gap-1.5"
            >
              Next
              <ArrowRight size={14} />
            </button>
          )}
        </div>
      </div>
    </Modal>
  );
}
