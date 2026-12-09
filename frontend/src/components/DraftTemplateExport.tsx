import { useState } from 'react';
import { save } from '@tauri-apps/plugin-dialog';
import { writeFile } from '@tauri-apps/plugin-fs';
import { FileStack, X } from 'lucide-react';
import { apiClient, errorMessage } from '../api/client';
import { useTemplates } from '../hooks/useTemplates';
import { useToast } from '../hooks/useToast';
import type { ReceiptFile } from '../hooks/useFileUpload';
import type { ReceiptData } from './PushBatchButton';

type Fmt = 'pdf' | 'excel' | 'csv';
const EXT: Record<Fmt, string> = { pdf: 'pdf', excel: 'xlsx', csv: 'csv' };

async function saveBytes(bytes: Uint8Array, name: string, fmt: Fmt) {
  if ('__TAURI_INTERNALS__' in window) {
    const path = await save({ title: 'Save export', defaultPath: name, filters: [{ name: fmt.toUpperCase(), extensions: [EXT[fmt]] }] });
    if (!path) return false;
    await writeFile(path, bytes);
    return true;
  }
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([bytes.slice()]));
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
  return true;
}

/**
 * Drafts through one of your templates (ledger, GST register, voucher, your own
 * Excel form) before anything is saved to the database.
 */
export default function DraftTemplateExport({ batchId, files, receiptDataMap }: {
  batchId: number; files: ReceiptFile[]; receiptDataMap: Record<string, ReceiptData>;
}) {
  const [open, setOpen] = useState(false);
  const [templateId, setTemplateId] = useState<number | ''>('');
  const [fmt, setFmt] = useState<Fmt>('pdf');
  const [onlyApproved, setOnlyApproved] = useState(false);
  const [busy, setBusy] = useState(false);
  const { data: templates } = useTemplates();
  const { addToast } = useToast();

  const chosen = templates?.find((t) => t.id === templateId);
  const excelOnly = chosen?.layout === 'excel_file';

  const run = async () => {
    const source = onlyApproved ? files.filter((f) => f.status === 'approved') : files;
    const rows = source.map((f) => receiptDataMap[f.id]).filter(Boolean);
    if (!rows.length) { addToast(onlyApproved ? 'No approved drafts' : 'No drafts to export', 'warning'); return; }
    const format: Fmt = excelOnly ? 'excel' : fmt;
    setBusy(true);
    try {
      const res = await apiClient.post(`/api/export/drafts/template/${format}`,
        { batch_id: batchId, rows, template_id: templateId || null },
        { responseType: 'arraybuffer', timeout: 60000 });
      const name = `${(chosen?.template_name ?? 'drafts').replace(/\s+/g, '_').toLowerCase()}_batch${batchId}.${EXT[format]}`;
      if (await saveBytes(new Uint8Array(res.data), name, format)) {
        addToast(`${rows.length} draft${rows.length === 1 ? '' : 's'} exported — nothing was saved to the database`, 'success', 4000);
        setOpen(false);
      }
    } catch (err) {
      // Error bodies arrive as bytes with responseType arraybuffer.
      const data = (err as { response?: { data?: ArrayBuffer } })?.response?.data;
      let msg = errorMessage(err, 'Export failed');
      if (data instanceof ArrayBuffer) {
        try { msg = JSON.parse(new TextDecoder().decode(data)).detail ?? msg; } catch { /* keep msg */ }
      }
      addToast(msg, 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button type="button" onClick={() => setOpen(true)} disabled={files.length === 0}
        title="Export the drafts with one of your templates — ledger, GST register, voucher or your own Excel form"
        className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50">
        <FileStack className="w-4 h-4" /> Template…
      </button>
      {open && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4" onClick={() => setOpen(false)}>
          <div className="bg-white rounded-2xl shadow-xl w-full max-w-md" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-100">
              <h2 className="font-bold text-slate-800">Export drafts with a template</h2>
              <button type="button" onClick={() => setOpen(false)} className="p-1 text-slate-400 hover:text-slate-700"><X className="w-5 h-5" /></button>
            </div>
            <div className="px-5 py-4 space-y-4 text-sm">
              <label className="flex flex-col gap-1">
                <span className="font-semibold text-slate-700">Template</span>
                <select value={templateId} onChange={(e) => setTemplateId(e.target.value ? Number(e.target.value) : '')}
                  className="border border-slate-300 rounded-lg px-3 py-2 bg-white">
                  <option value="">Default template</option>
                  {templates?.map((t) => <option key={t.id} value={t.id}>{t.template_name}</option>)}
                </select>
              </label>
              <div className="flex flex-col gap-1">
                <span className="font-semibold text-slate-700">Format</span>
                <div className="flex gap-2">
                  {(['pdf', 'excel', 'csv'] as Fmt[]).map((f) => (
                    <button key={f} type="button" disabled={excelOnly && f !== 'excel'} onClick={() => setFmt(f)}
                      className={`px-3 py-1.5 rounded-lg border text-sm font-medium disabled:opacity-40 ${
                        (excelOnly ? f === 'excel' : fmt === f) ? 'bg-[#1F4E79] text-white border-[#1F4E79]' : 'border-slate-300 text-slate-700'}`}>
                      {f === 'excel' ? 'Excel' : f.toUpperCase()}
                    </button>
                  ))}
                </div>
                {excelOnly && <span className="text-xs text-slate-500">This template is your own Excel file, so it exports as Excel.</span>}
              </div>
              <label className="flex items-center gap-2 text-slate-700">
                <input type="checkbox" checked={onlyApproved} onChange={(e) => setOnlyApproved(e.target.checked)} />
                Only drafts I've approved
              </label>
              <p className="text-xs text-slate-500 bg-slate-50 rounded-lg px-3 py-2">
                The drafts are exported as they are on screen. Nothing is saved to the database, and voucher numbers
                are not used up.
              </p>
            </div>
            <div className="px-5 py-3 border-t border-slate-100 flex justify-end gap-2">
              <button type="button" onClick={() => setOpen(false)} className="px-4 py-2 rounded-lg text-slate-600 hover:bg-slate-100">Cancel</button>
              <button type="button" onClick={() => void run()} disabled={busy}
                className="px-4 py-2 rounded-lg bg-[#1F4E79] text-white font-semibold hover:bg-[#173d5f] disabled:opacity-50">
                {busy ? 'Exporting…' : 'Export'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
