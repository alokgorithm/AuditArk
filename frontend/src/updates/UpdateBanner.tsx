import { useState } from 'react';
import { Download, Loader2, Sparkles, X } from 'lucide-react';
import { useUpdates } from './updateContext';

/** Thin bar at the top of the app when a new version is ready to install. */
export default function UpdateBanner() {
  const u = useUpdates();
  const [showNotes, setShowNotes] = useState(false);

  const active = u.status === 'downloading' || u.status === 'installing';
  if (!active && (u.status !== 'available' || u.dismissed)) return null;

  return (
    <div className="mx-4 mt-4 -mb-2 rounded-xl border border-[#1F4E79]/20 bg-[#F2F7FB] px-4 py-3 text-sm text-slate-700 shadow-sm">
      <div className="flex flex-wrap items-center gap-3">
        <Sparkles size={16} className="text-[#1F4E79] shrink-0" />
        <span className="flex-1 min-w-[200px]">
          {u.status === 'downloading' && <>Downloading AuditArk {u.version}… {u.progress ?? 0}%</>}
          {u.status === 'installing' && <>Installing AuditArk {u.version} — the app will restart in a moment.</>}
          {u.status === 'available' && (
            <>
              <b>AuditArk {u.version}</b> is available. Your data is not touched by the update.
              {u.notes && (
                <button onClick={() => setShowNotes(s => !s)} className="ml-2 font-semibold text-[#1F4E79] hover:underline">
                  {showNotes ? 'Hide' : "What's new"}
                </button>
              )}
            </>
          )}
        </span>
        {u.status === 'available' && (
          <>
            <button onClick={u.install}
              className="flex items-center gap-1.5 rounded-lg bg-[#1F4E79] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#163b5c]">
              <Download size={14} /> Install &amp; restart
            </button>
            <button onClick={u.dismiss} title="Later" className="p-1 text-slate-400 hover:text-slate-700">
              <X size={16} />
            </button>
          </>
        )}
        {active && <Loader2 size={16} className="animate-spin text-[#1F4E79]" />}
      </div>
      {u.status === 'downloading' && (
        <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-white">
          <div className="h-full bg-[#1F4E79] transition-all" style={{ width: `${u.progress ?? 0}%` }} />
        </div>
      )}
      {showNotes && u.notes && (
        <pre className="mt-2 whitespace-pre-wrap font-sans text-xs text-slate-600">{u.notes}</pre>
      )}
    </div>
  );
}
