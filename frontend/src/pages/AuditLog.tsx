import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ShieldCheck, ShieldAlert, History, ChevronLeft, ChevronRight } from 'lucide-react';
import { useAuditEvents, useVerifyAudit } from '../hooks/useReview';
import type { AuditEvent } from '../hooks/useReview';
import { can, useCurrentUser } from '../hooks/useAuth';
import { describeAuditEvent as describe } from '../utils/auditEvents';

const PAGE = 100;

const ACTION_LABEL: Record<string, string> = {
  create: 'Created', edit: 'Edited', delete: 'Deleted', ocr: 'Re-read by OCR', review: 'Marked reviewed',
  lock: 'Locked', unlock: 'Unlocked', status: 'Status changed', restore: 'Restored backup', merge: 'Merged',
  login: 'Signed in', logout: 'Signed out', login_failed: 'Failed sign-in', password_changed: 'Password changed',
  set_password: 'Backup password set', password_recovered: 'Recovered admin password', remove_image: 'Image removed',
  export: 'Exported', apply_defaults: 'Applied vendor defaults to',
};

function EntityLink({ e }: { e: AuditEvent }) {
  if (e.entity === 'receipt' && e.entity_id && e.action !== 'delete') {
    return <Link to={`/receipts/${e.entity_id}`} className="text-[#1F4E79] hover:underline">receipt #{e.entity_id}</Link>;
  }
  return <span>{e.entity}{e.entity_id ? ` #${e.entity_id}` : ''}</span>;
}

/** The tamper-evident history of every change. */
export default function AuditLog() {
  const { role } = useCurrentUser();
  const [entity, setEntity] = useState('');
  const [page, setPage] = useState(0);
  const { data, isLoading } = useAuditEvents({ entity: entity || undefined, limit: PAGE, offset: page * PAGE });
  const verify = useVerifyAudit();

  return (
    <div className="p-8 space-y-5 overflow-auto">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-primary flex items-center gap-2"><History className="w-6 h-6" />History</h1>
          <p className="text-sm text-slate-500 mt-1 max-w-2xl">
            Every change, who made it and when. Each entry is chained to the one before it and signed,
            so editing or deleting entries afterwards is detected by <b>Verify</b>.
          </p>
        </div>
        {can.verifyAudit(role) && (
          <button onClick={() => verify.mutate()} disabled={verify.isPending}
            className="px-4 py-2 bg-[#1F4E79] text-white text-sm font-medium rounded-lg hover:bg-[#173d5f] disabled:opacity-50 flex items-center gap-2">
            <ShieldCheck className="w-4 h-4" />{verify.isPending ? 'Verifying…' : 'Verify history'}
          </button>
        )}
      </div>

      {verify.data && (
        <div className={`rounded-xl px-4 py-3 text-sm flex items-start gap-2 ${verify.data.ok ? 'bg-green-50 text-green-800 border border-green-200' : 'bg-red-50 text-red-800 border border-red-200'}`}>
          {verify.data.ok ? <ShieldCheck className="w-5 h-5 shrink-0" /> : <ShieldAlert className="w-5 h-5 shrink-0" />}
          <div>
            <b>{verify.data.ok ? 'History is intact.' : 'History has been altered.'}</b> {verify.data.message}
            {verify.data.first_bad_id != null && <> First bad entry: #{verify.data.first_bad_id}.</>}
          </div>
        </div>
      )}

      <div className="flex items-center gap-3">
        <select value={entity} onChange={(e) => { setEntity(e.target.value); setPage(0); }}
          className="border border-slate-200 rounded-lg px-3 py-2 text-sm bg-white">
          <option value="">Everything</option>
          <option value="receipt">Receipts</option>
          <option value="batch">Batches</option>
          <option value="vendor">Vendors</option>
          <option value="user">Users &amp; sign-ins</option>
          <option value="settings">Settings</option>
          <option value="backup">Backups</option>
          <option value="budget">Budgets</option>
        </select>
        <div className="flex-1" />
        <button onClick={() => setPage((p) => Math.max(0, p - 1))} disabled={page === 0}
          className="p-2 border border-slate-200 rounded-lg disabled:opacity-40" title="Newer"><ChevronLeft className="w-4 h-4" /></button>
        <span className="text-xs text-slate-500">Page {page + 1}</span>
        <button onClick={() => setPage((p) => p + 1)} disabled={(data?.length ?? 0) < PAGE}
          className="p-2 border border-slate-200 rounded-lg disabled:opacity-40" title="Older"><ChevronRight className="w-4 h-4" /></button>
      </div>

      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        {isLoading ? <div className="p-6 text-sm text-slate-400">Loading…</div>
          : !data?.length ? <div className="p-6 text-sm text-slate-500">No history yet.</div>
            : (
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-slate-500 text-xs">
                  <tr>
                    <th className="text-left px-4 py-2 font-medium">When</th>
                    <th className="text-left px-4 py-2 font-medium">Who</th>
                    <th className="text-left px-4 py-2 font-medium">What</th>
                    <th className="text-left px-4 py-2 font-medium">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.map((e) => (
                    <tr key={e.id} className="align-top">
                      <td className="px-4 py-2 whitespace-nowrap text-slate-500 tabular-nums">{new Date(e.ts).toLocaleString()}</td>
                      <td className="px-4 py-2 whitespace-nowrap text-slate-700">{e.username || 'local'}</td>
                      <td className="px-4 py-2 whitespace-nowrap text-slate-800">{ACTION_LABEL[e.action] ?? e.action} <EntityLink e={e} /></td>
                      <td className="px-4 py-2 text-slate-500 text-xs break-words max-w-xl">{describe(e)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
      </div>
    </div>
  );
}
