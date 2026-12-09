import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { save } from '@tauri-apps/plugin-dialog';
import { writeFile } from '@tauri-apps/plugin-fs';
import { BookOpenCheck, Download, Settings2, AlertTriangle } from 'lucide-react';
import { apiClient, errorMessage } from '../api/client';
import { useAccountingSettings, useUpdateAccountingSettings } from '../hooks/useAdmin';
import type { AccountingSettings } from '../hooks/useAdmin';
import type { FilterState } from './FilterBar';
import { useToast } from '../hooks/useToast';
import { useCurrentUser } from '../hooks/useAuth';
import { formatCurrency } from '../utils/formatters';

interface Preview {
  receipts: number;
  exportable: number;
  skipped: { id: number; reason: string }[];
  totals: { taxable: number; cgst: number; sgst: number; igst: number; total: number };
  settings_complete: boolean;
}

const isTauri = '__TAURI_INTERNALS__' in window;

async function download(path: string, params: Record<string, unknown>, fallbackName: string, ext: string, label: string) {
  const res = await apiClient.get(path, { params, responseType: 'arraybuffer', timeout: 120_000 });
  const cd = String(res.headers['content-disposition'] ?? '');
  const name = /filename="?([^";]+)"?/.exec(cd)?.[1] ?? fallbackName;
  const bytes = new Uint8Array(res.data);
  if (isTauri) {
    const dest = await save({ title: `Save ${label}`, defaultPath: name, filters: [{ name: label, extensions: [ext] }] });
    if (!dest) return null;
    await writeFile(dest, bytes);
  } else {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([bytes]));
    a.download = name;
    a.click();
    URL.revokeObjectURL(a.href);
  }
  return { exported: Number(res.headers['x-exported'] ?? 0), skipped: Number(res.headers['x-skipped'] ?? 0) };
}

/** Exports → Tally XML (purchase vouchers) and GST purchase register (CSV). */
export default function AccountingExportPanel({ filters }: { filters: FilterState }) {
  const [approvedOnly, setApprovedOnly] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const { addToast } = useToast();
  const params = { ...filters, report_type: undefined, approved_only: approvedOnly };

  const { data: preview } = useQuery({
    queryKey: ['accounting-preview', params],
    queryFn: async () => (await apiClient.get<Preview>('/api/exports/accounting/preview', { params })).data,
    staleTime: 0,
  });

  const run = async (kind: 'tally' | 'gst') => {
    setBusy(kind);
    try {
      const r = kind === 'tally'
        ? await download('/api/exports/tally', params, 'tally-purchases.xml', 'xml', 'Tally XML')
        : await download('/api/exports/gst-register', params, 'gst-purchase-register.csv', 'csv', 'GST register');
      if (r) addToast(`${r.exported} receipt${r.exported === 1 ? '' : 's'} exported${r.skipped ? `, ${r.skipped} skipped` : ''}`, 'success', 4000);
    } catch (err) {
      addToast(errorMessage(err, 'Export failed'), 'error');
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="border-2 border-[#1F4E79]/20 rounded-2xl overflow-hidden">
      <div className="p-6 bg-gradient-to-r from-[#F2F7FB] to-white flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="max-w-xl">
          <h3 className="font-bold text-slate-800 text-lg flex items-center gap-2"><BookOpenCheck className="w-5 h-5 text-[#1F4E79]" />Accounting export</h3>
          <p className="text-xs text-slate-500 mt-1">
            <b>Tally XML</b>: purchase vouchers with CGST + SGST (same state) or IGST (other state, from the vendor's GSTIN), and party ledgers.
            Import in Tally via Gateway → Import → Vouchers. <b>GST register</b>: one row per bill, for your CA or GSTR-2B matching.
          </p>
          <label className="mt-2 flex items-center gap-2 text-xs text-slate-600">
            <input type="checkbox" checked={approvedOnly} onChange={(e) => setApprovedOnly(e.target.checked)} />
            Only reviewed / locked receipts
          </label>
        </div>
        <div className="flex flex-col gap-2 shrink-0">
          <button onClick={() => void run('tally')} disabled={!!busy || !preview?.exportable}
            className="flex items-center justify-center gap-2 bg-[#1F4E79] text-white px-5 py-2.5 rounded-xl font-semibold hover:bg-[#163b5c] disabled:opacity-50">
            <Download size={16} />{busy === 'tally' ? 'Exporting…' : 'Tally XML'}
          </button>
          <button onClick={() => void run('gst')} disabled={!!busy || !preview?.receipts}
            className="flex items-center justify-center gap-2 border border-[#1F4E79]/30 text-[#1F4E79] px-5 py-2.5 rounded-xl font-semibold hover:bg-[#F2F7FB] disabled:opacity-50">
            <Download size={16} />{busy === 'gst' ? 'Exporting…' : 'GST register (CSV)'}
          </button>
        </div>
      </div>

      {preview && (
        <div className="px-6 py-3 border-t border-slate-100 bg-white text-xs text-slate-600 flex flex-wrap gap-x-6 gap-y-1 tabular-nums">
          <span><b>{preview.exportable}</b> of {preview.receipts} ready for Tally</span>
          <span>Taxable {formatCurrency(preview.totals.taxable)}</span>
          <span>CGST {formatCurrency(preview.totals.cgst)}</span>
          <span>SGST {formatCurrency(preview.totals.sgst)}</span>
          <span>IGST {formatCurrency(preview.totals.igst)}</span>
          <span>Total {formatCurrency(preview.totals.total)}</span>
        </div>
      )}
      {preview && !preview.settings_complete && (
        <div className="px-6 py-2 bg-amber-50 text-amber-800 text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4" />Set your state below so tax is split into CGST/SGST vs IGST correctly.
        </div>
      )}
      {preview && preview.skipped.length > 0 && (
        <details className="px-6 py-2 bg-white border-t border-slate-100 text-xs text-slate-600">
          <summary className="cursor-pointer">{preview.receipts - preview.exportable} receipt(s) will be left out of Tally — why?</summary>
          <ul className="mt-1 space-y-0.5">
            {preview.skipped.map((s) => (
              <li key={s.id}><Link to={`/receipts/${s.id}`} className="text-[#1F4E79] hover:underline">#{s.id}</Link>: {s.reason}</li>
            ))}
          </ul>
        </details>
      )}

      <div className="border-t border-slate-100 bg-white">
        <button onClick={() => setShowSettings((v) => !v)} className="w-full px-6 py-2.5 text-left text-xs font-medium text-slate-600 hover:bg-slate-50 flex items-center gap-2">
          <Settings2 className="w-4 h-4" />Company &amp; ledger names {showSettings ? '▴' : '▾'}
        </button>
        {showSettings && <AccountingSettingsForm />}
      </div>
    </div>
  );
}

const FIELDS: { key: keyof AccountingSettings; label: string }[] = [
  { key: 'company_name', label: 'Company name (as in Tally)' },
  { key: 'purchase_ledger', label: 'Purchase ledger' },
  { key: 'party_group', label: 'Group for vendor ledgers' },
  { key: 'voucher_type', label: 'Voucher type' },
  { key: 'cgst_ledger', label: 'CGST ledger' },
  { key: 'sgst_ledger', label: 'SGST ledger' },
  { key: 'igst_ledger', label: 'IGST ledger' },
  { key: 'round_off_ledger', label: 'Round-off ledger' },
];

function AccountingSettingsForm() {
  const { data } = useAccountingSettings();
  if (!data) return <div className="px-6 py-3 text-xs text-slate-400">Loading…</div>;
  // Keyed on the saved values so the draft starts over whenever they change.
  return <AccountingSettingsEditor key={JSON.stringify(data.settings)} settings={data.settings} stateCodes={data.state_codes} />;
}

function AccountingSettingsEditor({ settings, stateCodes }: { settings: AccountingSettings; stateCodes: Record<string, string> }) {
  const update = useUpdateAccountingSettings();
  const { addToast } = useToast();
  const admin = useCurrentUser().role === 'admin';
  const [draft, setDraft] = useState<AccountingSettings>(settings);
  const cls = 'px-3 py-2 border border-slate-300 rounded-lg text-sm w-full';

  return (
    <form className="px-6 pb-5 pt-2 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3" onSubmit={(e) => {
      e.preventDefault();
      update.mutate(draft, {
        onSuccess: () => addToast('Saved', 'success'),
        onError: (err) => addToast(errorMessage(err, 'Could not save'), 'error'),
      });
    }}>
      <label className="text-xs text-slate-600 flex flex-col gap-1">
        Your state (for GST)
        <select value={draft.company_state_code} disabled={!admin} className={cls}
          onChange={(e) => setDraft({ ...draft, company_state_code: e.target.value })}>
          <option value="">Choose…</option>
          {Object.entries(stateCodes).sort((a, b) => a[1].localeCompare(b[1])).map(([code, name]) => (
            <option key={code} value={code}>{name} ({code})</option>
          ))}
        </select>
      </label>
      {FIELDS.map((f) => (
        <label key={f.key} className="text-xs text-slate-600 flex flex-col gap-1">
          {f.label}
          <input value={String(draft[f.key] ?? '')} disabled={!admin} className={cls}
            onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })} />
        </label>
      ))}
      <label className="text-xs text-slate-600 flex items-center gap-2 md:col-span-2">
        <input type="checkbox" checked={draft.create_party_ledgers} disabled={!admin}
          onChange={(e) => setDraft({ ...draft, create_party_ledgers: e.target.checked })} />
        Create vendor ledgers in Tally if they don't exist
      </label>
      {admin && (
        <div className="md:col-span-2 xl:col-span-1 xl:col-start-4 flex justify-end items-end">
          <button className="px-4 py-2 bg-[#1F4E79] text-white text-sm font-medium rounded-lg disabled:opacity-50" disabled={update.isPending}>Save</button>
        </div>
      )}
    </form>
  );
}
