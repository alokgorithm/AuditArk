import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ClipboardCheck, Lock, CheckCircle2, ImageOff, Eye } from 'lucide-react';
import { useReviewQueue, useSetStatus, useBulkStatus } from '../hooks/useReview';
import type { ReviewItem } from '../hooks/useReview';
import { useBatches } from '../hooks/useBatches';
import IssueList from '../components/IssueBadges';
import { API_BASE, errorMessage, withToken } from '../api/client';
import { can, useCurrentUser } from '../hooks/useAuth';
import { useToast } from '../hooks/useToast';
import { formatCurrency, formatDate } from '../utils/formatters';
import QueryErrorBanner from '../components/QueryErrorBanner';

const FIELD_LABEL: Record<string, string> = {
  vendor: 'Vendor', invoice_no: 'Invoice no', date: 'Date', amount: 'Amount', tax: 'Tax', total: 'Total',
  gstin: 'GSTIN', ifsc: 'IFSC', account_no: 'Account no', pan: 'PAN',
};

type Filter = 'all' | 'errors' | 'low';

/** Receipts waiting for a person: problems and shaky OCR first. */
export default function ReviewQueue({ embedded = false }: { embedded?: boolean }) {
  const [params, setParams] = useSearchParams();
  const batchId = params.get('batch_id') ? Number(params.get('batch_id')) : undefined;
  const { data, isLoading, isError, error, refetch } = useReviewQueue(batchId);
  const { data: batches } = useBatches();
  const { role } = useCurrentUser();
  const bulk = useBulkStatus();
  const { addToast } = useToast();
  const [filter, setFilter] = useState<Filter>('all');
  const [selected, setSelected] = useState<Set<number>>(new Set());

  const rows = useMemo(() => (data?.receipts ?? []).filter((r) =>
    filter === 'all' ? true
      : filter === 'errors' ? r.issues.some((i) => i.level === 'error')
        : r.low_confidence_fields.length > 0), [data, filter]);

  const clean = rows.filter((r) => !r.issues.some((i) => i.level !== 'info') && !r.low_confidence_fields.length);

  const markReviewed = (ids: number[]) =>
    bulk.mutate({ ids, status: 'reviewed' }, {
      onSuccess: (r) => {
        addToast(`${r.changed} marked reviewed${r.skipped.length ? `, ${r.skipped.length} skipped` : ''}`, 'success');
        setSelected(new Set());
      },
      onError: (err) => addToast(errorMessage(err, 'Could not update'), 'error'),
    });

  const toggle = (id: number) => setSelected((s) => {
    const n = new Set(s);
    if (n.has(id)) n.delete(id); else n.add(id);
    return n;
  });

  return (
    <div className={embedded ? 'space-y-5' : 'p-8 space-y-5 overflow-auto'}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className={embedded ? 'hidden' : ''}>
          <h1 className="text-2xl font-bold text-primary flex items-center gap-2"><ClipboardCheck className="w-6 h-6" />Review</h1>
          <p className="text-sm text-slate-500 mt-1">
            Receipts read by OCR but not yet checked. Highlighted fields are the ones OCR was unsure about.
            Receipts go <b>extracted → reviewed → locked</b>; locked receipts can't be edited.
          </p>
        </div>
        <select value={batchId ?? ''} onChange={(e) => setParams((p) => {
          const n = new URLSearchParams(p);
          if (e.target.value) n.set('batch_id', e.target.value); else n.delete('batch_id');
          return n;
        })}
          className="border border-slate-200 rounded-lg px-3 py-2 text-sm bg-white">
          <option value="">All batches</option>
          {batches?.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </select>
      </div>

      {data && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {([['all', `All (${data.counts.total})`], ['errors', `With errors (${data.counts.with_errors})`],
            ['low', `Unsure OCR (${data.counts.low_confidence})`]] as [Filter, string][]).map(([k, label]) => (
            <button key={k} onClick={() => setFilter(k)}
              className={`px-3 py-1.5 rounded-full border ${filter === k ? 'bg-[#1F4E79] text-white border-[#1F4E79]' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}>
              {label}
            </button>
          ))}
          <div className="flex-1" />
          {can.review(role) && selected.size > 0 && (
            <button onClick={() => markReviewed([...selected])} disabled={bulk.isPending}
              className="px-3 py-1.5 rounded-lg bg-[#1F4E79] text-white font-medium flex items-center gap-1.5 disabled:opacity-50">
              <CheckCircle2 className="w-4 h-4" />Mark {selected.size} reviewed
            </button>
          )}
          {can.review(role) && clean.length > 0 && selected.size === 0 && (
            <button onClick={() => markReviewed(clean.map((r) => r.id))} disabled={bulk.isPending}
              title="Receipts with no warnings and confident OCR"
              className="px-3 py-1.5 rounded-lg border border-[#1F4E79]/30 text-[#1F4E79] font-medium flex items-center gap-1.5 hover:bg-[#F2F7FB] disabled:opacity-50">
              <CheckCircle2 className="w-4 h-4" />Mark {clean.length} clean receipt{clean.length === 1 ? '' : 's'} reviewed
            </button>
          )}
        </div>
      )}

      {isError ? (
        <QueryErrorBanner title="Failed to load the review queue" error={error} onRetry={() => void refetch()} />
      ) : isLoading ? (
        <div className="text-sm text-slate-400">Loading…</div>
      ) : !rows.length ? (
        <div className="py-16 text-center text-slate-500 bg-slate-50 rounded-xl border border-dashed border-slate-300">
          <CheckCircle2 className="w-10 h-10 mx-auto text-green-600 mb-3" />
          Nothing waiting for review.
        </div>
      ) : (
        <div className="space-y-3">
          {rows.map((r) => (
            <ReviewCard key={r.id} r={r} threshold={data?.rules.low_confidence ?? 0.8}
              selected={selected.has(r.id)} onToggle={() => toggle(r.id)} />
          ))}
        </div>
      )}
    </div>
  );
}

function ReviewCard({ r, threshold, selected, onToggle }: { r: ReviewItem; threshold: number; selected: boolean; onToggle: () => void }) {
  const { role } = useCurrentUser();
  const setStatus = useSetStatus();
  const { addToast } = useToast();
  const fc = r.field_confidence ?? {};
  const flagged = new Set([...r.low_confidence_fields, ...r.issues.map((i) => i.field).filter(Boolean) as string[]]);

  const fields: [string, string][] = [
    ['vendor', r.vendor || '—'],
    ['invoice_no', r.invoice_no || '—'],
    ['date', r.date ? formatDate(r.date) : '—'],
    ['amount', r.amount != null ? formatCurrency(r.amount) : '—'],
    ['tax', r.tax != null ? formatCurrency(r.tax) : '—'],
    ['total', r.total != null ? formatCurrency(r.total) : '—'],
  ];
  if (r.gstin || fc.gstin !== undefined) fields.push(['gstin', r.gstin || '—']);

  const set = (status: string) =>
    setStatus.mutate({ id: r.id, status }, {
      onError: (err) => addToast(errorMessage(err, 'Could not update'), 'error'),
    });

  return (
    <div className={`bg-white border rounded-xl p-4 flex gap-4 ${selected ? 'border-[#1F4E79] ring-1 ring-[#1F4E79]/30' : 'border-slate-200'}`}>
      {can.review(role) && (
        <input type="checkbox" checked={selected} onChange={onToggle} className="mt-1 w-4 h-4 shrink-0" aria-label={`Select receipt ${r.id}`} />
      )}
      <Link to={`/receipts/${r.id}?from=review`} className="w-24 h-28 shrink-0 rounded-lg bg-slate-100 overflow-hidden flex items-center justify-center">
        {r.image_path
          ? <img src={withToken(`${API_BASE}/data/${r.image_path}`)} alt="" className="w-full h-full object-cover" loading="lazy" />
          : <ImageOff className="w-6 h-6 text-slate-300" />}
      </Link>
      <div className="flex-1 min-w-0 space-y-2">
        <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-2">
          {fields.map(([k, v]) => {
            const conf = fc[k];
            const low = conf !== undefined && conf < threshold;
            const bad = flagged.has(k);
            return (
              <div key={k} className={`rounded-lg px-2.5 py-1.5 ${bad || low ? (conf !== undefined && conf < threshold * 0.75 ? 'bg-red-50 ring-1 ring-red-200' : 'bg-amber-50 ring-1 ring-amber-200') : 'bg-slate-50'}`}>
                <div className="text-[10px] uppercase tracking-wide text-slate-400 flex items-center justify-between">
                  {FIELD_LABEL[k] ?? k}
                  {conf !== undefined && low && <span className="font-semibold text-amber-700 normal-case">{Math.round(conf * 100)}%</span>}
                </div>
                <div className="text-sm text-slate-800 truncate" title={v}>{v}</div>
              </div>
            );
          })}
        </div>
        <IssueList issues={r.issues} compact />
      </div>
      <div className="flex flex-col gap-1.5 shrink-0">
        <Link to={`/receipts/${r.id}?from=review`} className="px-3 py-1.5 text-xs font-medium border border-slate-200 rounded-lg hover:bg-slate-50 flex items-center gap-1.5">
          <Eye className="w-3.5 h-3.5" />Open
        </Link>
        {can.review(role) && (
          <button onClick={() => set('reviewed')} disabled={setStatus.isPending}
            className="px-3 py-1.5 text-xs font-medium bg-[#1F4E79] text-white rounded-lg hover:bg-[#173d5f] flex items-center gap-1.5 disabled:opacity-50">
            <CheckCircle2 className="w-3.5 h-3.5" />Reviewed
          </button>
        )}
        {can.lock(role) && (
          <button onClick={() => set('locked')} disabled={setStatus.isPending}
            className="px-3 py-1.5 text-xs font-medium border border-slate-200 rounded-lg hover:bg-slate-50 flex items-center gap-1.5 disabled:opacity-50">
            <Lock className="w-3.5 h-3.5" />Lock
          </button>
        )}
      </div>
    </div>
  );
}
