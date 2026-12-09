import { useRef } from 'react';
import { Link } from 'react-router-dom';
import {
  Pause, Play, RotateCcw, XCircle, CheckCircle2, Loader2, Clock, AlertCircle, Copy, Ban, Eraser, FolderInput, UploadCloud,
} from 'lucide-react';
import {
  useCancelJobs, useClearFinished, useEnqueueFiles, usePauseQueue, useQueue, useRetryJobs,
} from '../hooks/useQueue';
import type { JobStatus, OcrJob } from '../hooks/useQueue';
import { useToast } from '../hooks/useToast';
import { errorMessage } from '../api/client';

const STATUS: Record<JobStatus, { label: string; cls: string; Icon: typeof Clock }> = {
  queued: { label: 'Waiting', cls: 'text-slate-600 bg-slate-100', Icon: Clock },
  running: { label: 'Reading', cls: 'text-blue-700 bg-blue-50', Icon: Loader2 },
  done: { label: 'Done', cls: 'text-green-700 bg-green-50', Icon: CheckCircle2 },
  failed: { label: 'Failed', cls: 'text-red-700 bg-red-50', Icon: AlertCircle },
  duplicate: { label: 'Duplicate', cls: 'text-amber-700 bg-amber-50', Icon: Copy },
  cancelled: { label: 'Cancelled', cls: 'text-slate-500 bg-slate-100', Icon: Ban },
};

const ACCEPT = '.jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff,.pdf,.zip,.csv';

/** Pick files and add them to the background OCR queue for a batch. */
export function QueueUploadButton({ batchId, className, label = 'Add files to queue', title }: { batchId: number; className?: string; label?: string; title?: string }) {
  const ref = useRef<HTMLInputElement>(null);
  const enqueue = useEnqueueFiles();
  const { addToast } = useToast();
  return (
    <>
      <input ref={ref} type="file" multiple accept={ACCEPT} className="hidden"
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []);
          e.target.value = '';
          if (!files.length) return;
          enqueue.mutate({ batchId, files }, {
            onSuccess: (r) => {
              const parts = [`${r.queued} file${r.queued === 1 ? '' : 's'} queued for OCR`];
              if (r.csv_receipts) parts.push(`${r.csv_receipts} rows imported from CSV`);
              addToast(parts.join(', '), 'success', 4000);
              r.errors?.forEach((m) => addToast(m, 'error', 6000));
            },
            onError: (err) => addToast(errorMessage(err, 'Could not add files'), 'error'),
          });
        }} />
      <button type="button" onClick={() => ref.current?.click()} disabled={enqueue.isPending} title={title}
        className={className ?? 'px-3 py-2 text-sm font-medium text-white bg-[#1F4E79] rounded-lg hover:bg-[#173d5f] disabled:opacity-50 flex items-center gap-1.5'}>
        <UploadCloud className="w-4 h-4" />
        {enqueue.isPending ? 'Uploading…' : label}
      </button>
    </>
  );
}

function eta(waiting: number, avg: number | null) {
  if (!avg || !waiting) return null;
  const s = Math.round(waiting * avg);
  return s < 90 ? `about ${s}s left` : `about ${Math.round(s / 60)} min left`;
}

/** Background OCR: overall progress, per-file status, pause/resume, retry, cancel. */
export default function QueuePanel({ batchId, compact = false }: { batchId?: number; compact?: boolean }) {
  const { data } = useQueue(batchId);
  const pause = usePauseQueue();
  const retry = useRetryJobs();
  const cancel = useCancelJobs();
  const clear = useClearFinished();

  if (!data) return null;
  const c = data.counts;
  const total = Object.values(c).reduce((a, b) => a + b, 0);
  if (compact && total === 0) return null;
  const finished = c.done + c.failed + c.duplicate + c.cancelled;
  const waiting = c.queued + c.running;
  const pct = total ? Math.round((finished / total) * 100) : 0;
  const jobs = compact ? data.jobs.filter((j) => j.status !== 'done' && j.status !== 'cancelled').slice(0, 8) : data.jobs;

  return (
    <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-100 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="font-semibold text-slate-800 text-sm">
              OCR queue {data.paused && <span className="ml-2 text-xs font-medium text-amber-700 bg-amber-50 px-2 py-0.5 rounded-full">Paused</span>}
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              {waiting ? `${waiting} waiting${eta(waiting, data.avg_seconds) ? ` · ${eta(waiting, data.avg_seconds)}` : ''}` : 'Nothing waiting'}
              {' · '}{c.done} done{c.failed ? ` · ${c.failed} failed` : ''}{c.duplicate ? ` · ${c.duplicate} duplicate` : ''}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button onClick={() => pause.mutate(!data.paused)}
              className="px-3 py-1.5 text-xs font-medium border border-slate-200 rounded-lg hover:bg-slate-50 flex items-center gap-1.5">
              {data.paused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
              {data.paused ? 'Resume' : 'Pause'}
            </button>
            {c.failed > 0 && (
              <button onClick={() => retry.mutate(data.jobs.filter((j) => j.status === 'failed').map((j) => j.id))}
                className="px-3 py-1.5 text-xs font-medium border border-slate-200 rounded-lg hover:bg-slate-50 flex items-center gap-1.5">
                <RotateCcw className="w-3.5 h-3.5" />Retry failed
              </button>
            )}
            {c.queued > 0 && (
              <button onClick={() => cancel.mutate(data.jobs.filter((j) => j.status === 'queued').map((j) => j.id))}
                className="px-3 py-1.5 text-xs font-medium border border-slate-200 rounded-lg hover:bg-slate-50 flex items-center gap-1.5">
                <XCircle className="w-3.5 h-3.5" />Cancel waiting
              </button>
            )}
            {!compact && finished > 0 && (
              <button onClick={() => clear.mutate(batchId)} title="Remove finished jobs from this list (receipts are kept)"
                className="px-3 py-1.5 text-xs font-medium border border-slate-200 rounded-lg hover:bg-slate-50 flex items-center gap-1.5">
                <Eraser className="w-3.5 h-3.5" />Clear finished
              </button>
            )}
            {compact && <Link to="/inbox?tab=reading" className="text-xs font-medium text-[#1F4E79] hover:underline">Open in Inbox</Link>}
          </div>
        </div>
        {total > 0 && (
          <div className="h-2 rounded-full bg-[#dbeafb]" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-2 rounded-full bg-[#257de0] transition-all" style={{ width: `${pct}%` }} />
          </div>
        )}
        {!data.worker_alive && (
          <p className="text-xs text-red-700">The OCR worker isn't running. Restart the app if files stay "Waiting".</p>
        )}
      </div>
      {jobs.length > 0 && (
        <ul className={`divide-y divide-slate-100 ${compact ? '' : 'max-h-[60vh]'} overflow-y-auto`}>
          {jobs.map((j) => <JobRow key={j.id} j={j} showBatch={!batchId} onRetry={() => retry.mutate([j.id])} onCancel={() => cancel.mutate([j.id])} />)}
        </ul>
      )}
    </div>
  );
}

function JobRow({ j, showBatch, onRetry, onCancel }: { j: OcrJob; showBatch: boolean; onRetry: () => void; onCancel: () => void }) {
  const s = STATUS[j.status];
  return (
    <li className="px-5 py-2.5 flex items-center gap-3 text-sm">
      <span className={`text-xs font-medium px-2 py-0.5 rounded-full flex items-center gap-1 shrink-0 w-24 justify-center ${s.cls}`}>
        <s.Icon className={`w-3 h-3 ${j.status === 'running' ? 'animate-spin' : ''}`} />{s.label}
      </span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-slate-800 flex items-center gap-1.5">
          {j.source === 'watch' && <span title="From the watch folder"><FolderInput className="w-3.5 h-3.5 text-slate-400" /></span>}
          {j.filename}
        </div>
        {(j.error || showBatch) && (
          <div className="text-xs truncate">
            {showBatch && j.batch_name && <span className="text-slate-400">{j.batch_name}</span>}
            {j.error && <span className="text-red-600">{showBatch && j.batch_name ? ' · ' : ''}{j.error}</span>}
          </div>
        )}
      </div>
      {j.draft_id && j.batch_id && !j.receipt_id && (
        <Link to={`/batches/${j.batch_id}/stage`} title="Check, edit or export it as a draft, then push or discard"
          className="text-xs font-medium text-[#1F4E79] hover:underline shrink-0">
          Open draft
        </Link>
      )}
      {j.receipt_id && (
        <Link to={`/receipts/${j.receipt_id}`} className="text-xs font-medium text-[#1F4E79] hover:underline shrink-0">
          {j.status === 'duplicate' ? 'View original' : 'Open'}
        </Link>
      )}
      {(j.status === 'failed' || j.status === 'cancelled') && (
        <button onClick={onRetry} title="Retry" className="p-1.5 text-slate-500 hover:text-[#1F4E79] hover:bg-slate-100 rounded-lg"><RotateCcw className="w-4 h-4" /></button>
      )}
      {j.status === 'queued' && (
        <button onClick={onCancel} title="Cancel" className="p-1.5 text-slate-500 hover:text-red-600 hover:bg-red-50 rounded-lg"><XCircle className="w-4 h-4" /></button>
      )}
    </li>
  );
}
