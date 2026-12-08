/** Settings panels: watch folder, encrypted scheduled backups, validation rules. */
import { useState } from 'react';
import { open } from '@tauri-apps/plugin-dialog';
import { FolderInput, FolderOpen, ShieldCheck, RefreshCw, RotateCcw, ListChecks, Lock } from 'lucide-react';
import {
  useRestoreSecureBackup, useRunSecureBackup, useScanNow, useSecureBackups, useSetBackupPassword,
  useUpdateSecureBackups, useUpdateWatch, useWatch,
} from '../hooks/useAdmin';
import { useBatches } from '../hooks/useBatches';
import { useUpdateValidationRules, useValidationRules } from '../hooks/useReview';
import type { ValidationRules } from '../hooks/useReview';
import { errorMessage } from '../api/client';
import { useToast } from '../hooks/useToast';
import { useModal } from './modal/useModal';
import { useCurrentUser } from '../hooks/useAuth';

const input = 'px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/30';
const card = 'bg-white border border-slate-200 rounded-xl overflow-hidden';

async function pickFolder(title: string): Promise<string | null> {
  const p = await open({ directory: true, multiple: false, title });
  return typeof p === 'string' ? p : null;
}

function Header({ icon, title, children }: { icon: React.ReactNode; title: string; children?: React.ReactNode }) {
  return (
    <div className="px-5 py-4 border-b border-slate-100">
      <h3 className="font-bold text-slate-800 text-sm flex items-center gap-2">{icon}{title}</h3>
      {children && <div className="text-xs text-slate-500 mt-1">{children}</div>}
    </div>
  );
}

function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <label className={`flex items-center gap-2 text-sm text-slate-700 ${disabled ? 'opacity-50' : 'cursor-pointer'}`}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} className="w-4 h-4" />
      {label}
    </label>
  );
}

// ── watch folder ───────────────────────────────────────────────────────────

export function WatchFolderPanel() {
  const { data } = useWatch();
  const { data: batches } = useBatches();
  const update = useUpdateWatch();
  const scan = useScanNow();
  const { addToast } = useToast();
  const admin = useCurrentUser().role === 'admin';
  if (!data) return null;
  const cfg = data.config;
  const save = (c: Partial<typeof cfg>) =>
    update.mutate(c, { onError: (err) => addToast(errorMessage(err, 'Could not save'), 'error') });

  return (
    <div className={card}>
      <Header icon={<FolderInput className="w-4 h-4 text-[#1F4E79]" />} title="Watch folder">
        Point this at the folder your scanner or phone saves to. New images and PDFs are picked up automatically and read in the background.
      </Header>
      <div className="px-5 py-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <input readOnly value={cfg.path} placeholder="No folder chosen" className={`${input} flex-1 min-w-[16rem] bg-slate-50`} />
          <button disabled={!admin} onClick={async () => { const p = await pickFolder('Folder to watch'); if (p) save({ path: p }); }}
            className="px-3 py-2 text-sm font-medium border border-slate-200 rounded-lg hover:bg-slate-50 flex items-center gap-1.5 disabled:opacity-50">
            <FolderOpen className="w-4 h-4" />Choose…
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
          <Toggle label="Watch this folder" checked={cfg.enabled} disabled={!admin || !cfg.path} onChange={(v) => save({ enabled: v })} />
          <Toggle label="Move imported files into an “Imported” subfolder" checked={cfg.move_imported} disabled={!admin}
            onChange={(v) => save({ move_imported: v })} />
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm text-slate-700">
          Put new receipts in
          <select value={cfg.batch_mode === 'fixed' && cfg.batch_id ? String(cfg.batch_id) : 'daily'} disabled={!admin}
            onChange={(e) => save(e.target.value === 'daily' ? { batch_mode: 'daily', batch_id: null } : { batch_mode: 'fixed', batch_id: Number(e.target.value) })}
            className="border border-slate-200 rounded-lg px-2 py-1.5 bg-white">
            <option value="daily">a new batch each day (“Watch folder YYYY-MM-DD”)</option>
            {batches?.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500 pt-1">
          <span>
            {data.state.last_scan ? `Last checked ${new Date(data.state.last_scan).toLocaleTimeString()}` : 'Not checked yet'}
            {` · ${data.imported_total} file${data.imported_total === 1 ? '' : 's'} imported so far`}
            {data.state.last_error && <span className="text-red-600"> · {data.state.last_error}</span>}
          </span>
          <button onClick={() => scan.mutate(undefined, { onSuccess: (r) => addToast(r.imported ? `${r.imported} new file(s) queued` : 'No new files ready yet', 'info') })}
            disabled={!cfg.enabled || scan.isPending}
            className="px-3 py-1.5 font-medium border border-slate-200 rounded-lg hover:bg-slate-50 flex items-center gap-1.5 disabled:opacity-50">
            <RefreshCw className={`w-3.5 h-3.5 ${scan.isPending ? 'animate-spin' : ''}`} />Check now
          </button>
        </div>
      </div>
    </div>
  );
}

// ── encrypted backups ──────────────────────────────────────────────────────

const fmtSize = (b: number) => (b < 1048576 ? `${(b / 1024).toFixed(0)} KB` : `${(b / 1048576).toFixed(1)} MB`);

export function SecureBackupPanel() {
  const { data } = useSecureBackups();
  const update = useUpdateSecureBackups();
  const setPassword = useSetBackupPassword();
  const run = useRunSecureBackup();
  const restore = useRestoreSecureBackup();
  const { addToast } = useToast();
  const { openConfirm } = useModal();
  const admin = useCurrentUser().role === 'admin';
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [restoreFor, setRestoreFor] = useState<string | null>(null);
  const [restorePw, setRestorePw] = useState('');
  if (!data) return null;
  const cfg = data.config;
  const onErr = (fallback: string) => (err: unknown) => addToast(errorMessage(err, fallback), 'error');
  const save = (c: Partial<typeof cfg>) => update.mutate(c, { onError: onErr('Could not save') });

  const pickRestoreFile = async () => {
    const p = await open({ multiple: false, title: 'Encrypted backup to restore', filters: [{ name: 'AuditArk encrypted backup', extensions: ['aabak'] }] });
    if (typeof p === 'string') setRestoreFor(p);
  };

  const doRestore = () => {
    if (!restoreFor) return;
    openConfirm({
      title: 'Restore this encrypted backup?',
      message: 'All current receipts, batches, vendors and settings will be replaced by the backup. A safety backup of the current data is made first.',
      confirmText: 'Restore', cancelText: 'Cancel',
      onConfirm: () => restore.mutate({ path: restoreFor, password: restorePw }, {
        onSuccess: () => { addToast('Backup restored', 'success'); setRestoreFor(null); setRestorePw(''); },
        onError: onErr('Restore failed'),
      }),
    });
  };

  return (
    <div className={card}>
      <Header icon={<ShieldCheck className="w-4 h-4 text-[#1F4E79]" />} title="Encrypted backups">
        Password-protected copies on a schedule, to a USB drive, network share or a synced cloud folder.
        Without the password nobody can open them, <b>including you</b>: keep it safe.
      </Header>
      <div className="px-5 py-4 space-y-4">
        {admin && (
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => {
            e.preventDefault();
            if (pw !== pw2) { addToast('The passwords don’t match', 'error'); return; }
            setPassword.mutate(pw, { onSuccess: () => { setPw(''); setPw2(''); addToast('Backup password set', 'success'); }, onError: onErr('Could not set password') });
          }}>
            <span className="text-sm text-slate-700 basis-full flex items-center gap-1.5">
              <Lock className="w-3.5 h-3.5" />{data.password_set ? 'Password is set. Change it (applies to new backups only):' : 'Set a backup password first:'}
            </span>
            <input type="password" placeholder="Password (8+ characters)" value={pw} onChange={(e) => setPw(e.target.value)} minLength={8} required className={`${input} w-52`} autoComplete="new-password" />
            <input type="password" placeholder="Repeat password" value={pw2} onChange={(e) => setPw2(e.target.value)} minLength={8} required className={`${input} w-44`} autoComplete="new-password" />
            <button className="px-3 py-2 text-sm font-medium border border-slate-200 rounded-lg hover:bg-slate-50" disabled={setPassword.isPending}>
              {data.password_set ? 'Change password' : 'Set password'}
            </button>
          </form>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <input readOnly value={cfg.folder} placeholder="No folder chosen" className={`${input} flex-1 min-w-[16rem] bg-slate-50`} />
          <button disabled={!admin} onClick={async () => { const p = await pickFolder('Folder for encrypted backups'); if (p) save({ folder: p }); }}
            className="px-3 py-2 text-sm font-medium border border-slate-200 rounded-lg hover:bg-slate-50 flex items-center gap-1.5 disabled:opacity-50">
            <FolderOpen className="w-4 h-4" />Choose…
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-slate-700">
          <Toggle label="Back up automatically" checked={cfg.enabled} disabled={!admin || !cfg.folder || !data.password_set}
            onChange={(v) => save({ enabled: v })} />
          <label className="flex items-center gap-2">every
            <select value={cfg.interval_hours} disabled={!admin} onChange={(e) => save({ interval_hours: Number(e.target.value) })}
              className="border border-slate-200 rounded-lg px-2 py-1.5 bg-white">
              {[[6, '6 hours'], [12, '12 hours'], [24, 'day'], [168, 'week']].map(([h, l]) => <option key={h} value={h}>{l}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2">keep the last
            <input type="number" min={1} max={100} value={cfg.keep} disabled={!admin}
              onChange={(e) => e.target.value && save({ keep: Number(e.target.value) })} className={`${input} w-20 py-1.5`} />
          </label>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
          <span>
            {data.state.last_run ? `Last backup ${new Date(data.state.last_run).toLocaleString()}` : 'No encrypted backup yet'}
            {data.state.last_error && <span className="text-red-600"> · Last attempt failed: {data.state.last_error}</span>}
          </span>
          <div className="flex items-center gap-2">
            {admin && (
              <button onClick={pickRestoreFile} className="px-3 py-1.5 font-medium border border-slate-200 rounded-lg hover:bg-slate-50 flex items-center gap-1.5">
                <FolderOpen className="w-3.5 h-3.5" />Restore from file…
              </button>
            )}
            {admin && (
              <button onClick={() => run.mutate(undefined, { onSuccess: () => addToast('Encrypted backup written', 'success'), onError: onErr('Backup failed') })}
                disabled={run.isPending || !cfg.folder || !data.password_set}
                className="px-3 py-1.5 font-medium text-white bg-[#1F4E79] rounded-lg hover:bg-[#173d5f] disabled:opacity-50 flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5" />{run.isPending ? 'Backing up…' : 'Back up now'}
              </button>
            )}
          </div>
        </div>

        {restoreFor && (
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 space-y-2 text-sm">
            <div className="text-amber-900 truncate">Restore <b>{restoreFor.split(/[\\/]/).pop()}</b></div>
            <div className="flex flex-wrap items-center gap-2">
              <input type="password" placeholder="Backup password" value={restorePw} onChange={(e) => setRestorePw(e.target.value)} className={`${input} w-52`} autoFocus />
              <button onClick={doRestore} disabled={!restorePw || restore.isPending}
                className="px-3 py-2 text-sm font-medium bg-amber-600 text-white rounded-lg disabled:opacity-50">{restore.isPending ? 'Restoring…' : 'Restore'}</button>
              <button onClick={() => { setRestoreFor(null); setRestorePw(''); }} className="text-sm text-slate-600">Cancel</button>
            </div>
          </div>
        )}

        {data.files.length > 0 && (
          <ul className="divide-y divide-slate-100 border border-slate-100 rounded-lg max-h-56 overflow-y-auto">
            {data.files.map((f) => (
              <li key={f.path} className="px-3 py-2 flex items-center justify-between gap-2 text-sm">
                <span className="text-slate-700">{new Date(f.created_at).toLocaleString()} <span className="text-xs text-slate-400">· {fmtSize(f.size_bytes)}</span></span>
                {admin && (
                  <button onClick={() => setRestoreFor(f.path)} title="Restore this backup"
                    className="p-1.5 text-slate-500 hover:text-amber-700 hover:bg-amber-50 rounded-lg"><RotateCcw className="w-4 h-4" /></button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

// ── validation rules ───────────────────────────────────────────────────────

const RULE_FIELDS: { key: keyof ValidationRules; label: string; help: string; step?: number }[] = [
  { key: 'large_amount', label: 'Large amount (₹)', help: 'Flag receipts with a total above this.' },
  { key: 'vendor_outlier_factor', label: 'Unusual for vendor (× median)', help: 'Flag totals this many times the vendor’s usual amount.', step: 0.5 },
  { key: 'vendor_outlier_min_receipts', label: 'Vendor history needed', help: 'Receipts a vendor needs before the check above applies.' },
  { key: 'total_tolerance', label: 'Total mismatch tolerance (₹)', help: 'Allowed difference between amount + tax and total.', step: 0.5 },
  { key: 'low_confidence', label: 'OCR confidence threshold', help: 'Fields OCR is less sure about than this (0–1) are highlighted.', step: 0.05 },
];

const toDraft = (r: ValidationRules) =>
  Object.fromEntries(Object.entries(r).map(([k, v]) => [k, String(v)])) as Partial<Record<keyof ValidationRules, string>>;

export function ValidationRulesPanel() {
  const { data } = useValidationRules();
  if (!data) return null;
  return <ValidationRulesEditor key={JSON.stringify(data)} data={data} />;
}

function ValidationRulesEditor({ data }: { data: ValidationRules }) {
  const update = useUpdateValidationRules();
  const { addToast } = useToast();
  const admin = useCurrentUser().role === 'admin';
  const [draft, setDraft] = useState(() => toDraft(data));
  const dirty = RULE_FIELDS.some((f) => draft[f.key] !== String(data[f.key]));

  return (
    <div className={card}>
      <Header icon={<ListChecks className="w-4 h-4 text-[#1F4E79]" />} title="Checks on receipts">
        Always on: amount + tax = total, IFSC / GSTIN / PAN format and GSTIN checksum, future dates, due date before bill date,
        and duplicate invoices (same vendor, invoice number and total). Tune the thresholds below.
      </Header>
      <div className="px-5 py-4 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {RULE_FIELDS.map((f) => (
          <label key={f.key} className="text-xs text-slate-600 flex flex-col gap-1">
            <span className="font-medium text-slate-700">{f.label}</span>
            <input type="number" step={f.step ?? 1} min={0} value={draft[f.key] ?? ''} disabled={!admin}
              onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))} className={input} />
            <span className="text-slate-400">{f.help}</span>
          </label>
        ))}
      </div>
      {admin && dirty && (
        <div className="px-5 py-3 bg-slate-50 border-t border-slate-100 flex justify-end gap-2">
          <button onClick={() => setDraft(toDraft(data))} className="px-3 py-1.5 text-sm text-slate-600">Undo</button>
          <button onClick={() => update.mutate(Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, Number(v)])), {
            onSuccess: () => addToast('Checks updated', 'success'),
            onError: (err) => addToast(errorMessage(err, 'Could not save'), 'error'),
          })} className="px-3 py-1.5 text-sm font-medium text-white bg-[#1F4E79] rounded-lg">Save</button>
        </div>
      )}
    </div>
  );
}
