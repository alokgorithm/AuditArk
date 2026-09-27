import { CheckCircle2, Download, Loader2, RefreshCw } from 'lucide-react';
import { useUpdates } from './updateContext';

/** Settings → Updates. */
export default function UpdatesPanel() {
  const u = useUpdates();
  const busy = u.status === 'checking' || u.status === 'downloading' || u.status === 'installing';

  return (
    <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h3 className="font-bold text-slate-800 text-sm flex items-center gap-2">
            <RefreshCw className="w-4 h-4 text-[#1F4E79]" />
            Updates
          </h3>
          <p className="text-xs text-slate-500 mt-1">
            You have version <b>{__APP_VERSION__}</b>. Updates are signed by AuditArk and checked before installing.
            Checking only asks for the latest version number — nothing about you or your receipts is sent.
          </p>
        </div>
        <button onClick={() => u.check()} disabled={busy || u.status === 'unsupported'}
          className="px-3 py-2 text-sm font-medium text-white bg-[#1F4E79] rounded-lg hover:bg-[#173d5f] disabled:opacity-50 flex items-center gap-1.5 shrink-0">
          {u.status === 'checking' ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
          {u.status === 'checking' ? 'Checking…' : 'Check now'}
        </button>
      </div>

      <div className="p-5 flex flex-col gap-3 text-sm">
        {u.status === 'unsupported' && <span className="text-slate-500">Updates are available in the installed desktop app.</span>}
        {u.status === 'up-to-date' && (
          <span className="flex items-center gap-2 text-emerald-700"><CheckCircle2 className="w-4 h-4" /> You have the latest version.</span>
        )}
        {u.status === 'available' && (
          <div className="flex flex-wrap items-center gap-3">
            <span>Version <b>{u.version}</b> is available.</span>
            <button onClick={u.install}
              className="flex items-center gap-1.5 rounded-lg bg-[#1F4E79] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#163b5c]">
              <Download size={14} /> Install &amp; restart
            </button>
          </div>
        )}
        {u.status === 'downloading' && <span>Downloading version {u.version}… {u.progress ?? 0}%</span>}
        {u.status === 'installing' && <span>Installing — AuditArk will restart.</span>}
        {u.status === 'error' && <span className="text-amber-700">{u.error}</span>}
        {u.lastChecked && <span className="text-xs text-slate-400">Last checked {u.lastChecked.toLocaleString()}</span>}

        <label className="flex items-center gap-2.5 mt-1 cursor-pointer">
          <input type="checkbox" checked={u.autoCheck} onChange={(e) => u.setAutoCheck(e.target.checked)}
            className="w-4 h-4 rounded border-slate-300 text-[#1F4E79] focus:ring-[#1F4E79]" />
          <span className="text-sm text-slate-700">Check for updates automatically when AuditArk is open</span>
        </label>
      </div>
    </div>
  );
}
