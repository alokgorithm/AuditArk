import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Download, FileSpreadsheet, Loader2, Upload } from 'lucide-react';
import { apiClient } from '../../api/client';
import { saveBytes } from '../../utils/saveFile';
import { useToast } from '../../hooks/useToast';

interface Props {
  sourceFile: string | null | undefined;
  optionsJson: string | null | undefined;
  onSourceChange: (path: string) => void;
  onOptionsChange: (json: string) => void;
}

interface Inspection {
  file_name?: string;
  placeholders: string[];
  row_fields: string[];
  sheets: string[];
  warnings: string[];
}

interface FieldLists {
  row_fields: Record<string, string>;
  global_fields: Record<string, string>;
}

function readOptions(json: string | null | undefined): { group_by: 'none' | 'vendor' } {
  try {
    const parsed = JSON.parse(json || '{}');
    return { group_by: parsed.group_by === 'vendor' ? 'vendor' : 'none' };
  } catch {
    return { group_by: 'none' };
  }
}

/**
 * "My Excel file" templates: the user uploads their existing .xlsx form with
 * {{markers}} typed into it; AuditArk fills it in on export.
 */
export default function ExcelFileSettings({ sourceFile, optionsJson, onSourceChange, onOptionsChange }: Props) {
  const { addToast } = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [report, setReport] = useState<Inspection | null>(null);
  const [fields, setFields] = useState<FieldLists | null>(null);
  const [copied, setCopied] = useState('');
  const options = readOptions(optionsJson);

  useEffect(() => {
    apiClient.get<FieldLists>('/api/templates/meta/excel').then(r => setFields(r.data)).catch(() => {});
  }, []);

  const upload = async (file: File) => {
    const form = new FormData();
    form.append('file', file);
    setUploading(true);
    try {
      const { data } = await apiClient.post<Inspection & { path: string }>('/api/templates/excel-file', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      setReport(data);
      onSourceChange(data.path);
      addToast('Excel form uploaded', 'success');
    } catch (e: unknown) {
      const detail = (e as { response?: { data?: { detail?: string } } }).response?.data?.detail;
      addToast(detail || 'Could not read that Excel file', 'error');
    } finally {
      setUploading(false);
    }
  };

  const downloadStarter = async () => {
    try {
      const { data } = await apiClient.get('/api/templates/excel-starter', { responseType: 'arraybuffer' });
      await saveBytes(new Uint8Array(data as ArrayBuffer), 'AuditArk_Excel_Template_Starter.xlsx', 'xlsx', 'Excel workbook');
    } catch {
      addToast('Could not download the starter file', 'error');
    }
  };

  const copyMarker = (marker: string) => {
    navigator.clipboard?.writeText(marker).catch(() => {});
    setCopied(marker);
    setTimeout(() => setCopied(''), 1200);
  };

  const marker = (name: string, label: string) => (
    <button
      key={name}
      type="button"
      onClick={() => copyMarker(`{{${name}}}`)}
      title={`Copy {{${name}}}`}
      className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-2 py-1 text-left hover:bg-slate-50"
    >
      <code className="text-[11px] font-semibold text-[#1F4E79]">{`{{${name}}}`}</code>
      <span className="text-[10px] text-slate-400 truncate">{copied === `{{${name}}}` ? 'Copied' : label}</span>
    </button>
  );

  return (
    <div className="px-5 pb-5 pt-1 flex flex-col gap-4">
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-[11px] leading-relaxed text-slate-600">
        Use the Excel form you already have. Type markers into its cells, for example{' '}
        <code className="font-semibold">{'{{institution_name}}'}</code> in the title and{' '}
        <code className="font-semibold">{'{{row.vendor}}'}</code>, <code className="font-semibold">{'{{row.total}}'}</code>{' '}
        in one table row. On export AuditArk repeats that row once per bill, keeping your fonts, borders and
        formulas, and fills in the other markers. Nothing else in your file changes.
      </div>

      <div className="flex flex-col gap-2">
        <input
          ref={input}
          type="file"
          accept=".xlsx"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) upload(f);
            e.target.value = '';
          }}
        />
        <button
          type="button"
          onClick={() => input.current?.click()}
          disabled={uploading}
          className="flex items-center justify-center gap-2 rounded-xl border-2 border-dashed border-slate-300 bg-white px-4 py-4 text-sm font-semibold text-slate-600 hover:border-[#1F4E79] hover:text-[#1F4E79] disabled:opacity-60"
        >
          {uploading ? <Loader2 size={16} className="animate-spin" /> : <Upload size={16} />}
          {sourceFile ? 'Replace Excel form (.xlsx)' : 'Upload your Excel form (.xlsx)'}
        </button>
        {sourceFile && (
          <div className="flex items-center gap-2 text-xs text-emerald-700">
            <FileSpreadsheet size={14} />
            {report?.file_name ? `${report.file_name} is attached` : 'Excel form attached'}
          </div>
        )}
        <button
          type="button"
          onClick={downloadStarter}
          className="flex items-center gap-1.5 self-start text-xs font-semibold text-[#1F4E79] hover:underline"
        >
          <Download size={13} /> Download a starter file to see how it works
        </button>
      </div>

      {report && (
        <div className="flex flex-col gap-1.5 text-xs">
          <span className="font-bold text-slate-700">
            Found {report.row_fields.length} bill-row marker{report.row_fields.length === 1 ? '' : 's'} and{' '}
            {report.placeholders.length} other marker{report.placeholders.length === 1 ? '' : 's'}
            {report.sheets.length > 1 ? ` across ${report.sheets.length} sheets` : ''}.
          </span>
          {report.warnings.map(w => (
            <span key={w} className="flex items-start gap-1.5 text-amber-700">
              <AlertTriangle size={13} className="mt-0.5 shrink-0" /> {w}
            </span>
          ))}
        </div>
      )}

      <div className="flex flex-col gap-1.5">
        <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Sheets</label>
        <div className="flex gap-2">
          {([['none', 'One sheet', 'All bills in one table'], ['vendor', 'One sheet per vendor', 'A copy of the form for each vendor']] as const).map(([val, title, hint]) => (
            <button
              key={val}
              type="button"
              onClick={() => onOptionsChange(JSON.stringify({ group_by: val }))}
              className={`flex flex-col items-start gap-0.5 px-3 py-2 rounded-xl border text-left flex-1 transition-all ${
                options.group_by === val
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

      {fields && (
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Bill-row markers</label>
            <span className="text-[10px] text-slate-400">Put these in one row; it repeats for every bill. Click to copy.</span>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
              {Object.entries(fields.row_fields).map(([k, label]) => marker(`row.${k}`, label))}
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Other markers</label>
            <span className="text-[10px] text-slate-400">Use anywhere: titles, totals, signature lines.</span>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
              {Object.entries(fields.global_fields).map(([k, label]) => marker(k, label))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
