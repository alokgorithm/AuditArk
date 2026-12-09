import { useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Inbox as InboxIcon, UploadCloud, FileEdit, ArrowRight, FolderPlus } from 'lucide-react';
import { useBatches } from '../hooks/useBatches';
import { useQueue, useEnqueueFiles } from '../hooks/useQueue';
import { useReviewQueue } from '../hooks/useReview';
import { useWatch } from '../hooks/useAdmin';
import { useToast } from '../hooks/useToast';
import { errorMessage } from '../api/client';
import QueuePanel from '../components/QueuePanel';
import BatchProgress from '../components/BatchProgress';
import { batchCounts } from '../utils/batchCounts';
import ReviewQueue from './ReviewQueue';

type Tab = 'reading' | 'drafts' | 'review';

const ACCEPT = 'image/*,application/pdf,.pdf,.zip,.csv';

/**
 * One place for everything waiting on you: bills being read, drafts to check
 * (not in the database yet), and saved receipts that still need a review.
 */
export default function Inbox() {
  const [params, setParams] = useSearchParams();
  const { data: batches } = useBatches(true);
  const { data: queue } = useQueue();
  const { data: review } = useReviewQueue();
  const { data: watch } = useWatch();
  const enqueue = useEnqueueFiles();
  const { addToast } = useToast();
  const fileRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [pickedBatch, setPickedBatch] = useState<number | ''>('');

  const reading = (queue?.counts.queued ?? 0) + (queue?.counts.running ?? 0);
  const draftBatches = useMemo(() => (batches ?? [])
    .map((b) => ({ batch: b, counts: batchCounts(b, queue?.jobs) }))
    .filter(({ counts }) => counts.drafts > 0 || counts.reading > 0), [batches, queue]);
  const drafts = draftBatches.reduce((n, b) => n + b.counts.drafts, 0);
  const toReview = review?.counts.total ?? 0;

  const defaultTab: Tab = drafts > 0 ? 'drafts' : reading > 0 ? 'reading' : 'review';
  const tab = (params.get('tab') as Tab) || defaultTab;
  const setTab = (t: Tab) => setParams((p) => { const n = new URLSearchParams(p); n.set('tab', t); return n; });

  // Upload goes to the picked batch, or the newest one.
  const target = pickedBatch || batches?.[0]?.id;

  const upload = (files: File[]) => {
    if (!files.length) return;
    if (!target) { addToast('Create a batch first, on the Batches page', 'warning'); return; }
    enqueue.mutate({ batchId: target, files }, {
      onSuccess: (r) => {
        addToast(`${r.queued} file${r.queued === 1 ? '' : 's'} added — they appear under Drafts as they're read`, 'success', 4000);
        r.errors?.forEach((m) => addToast(m, 'error', 6000));
        setTab('reading');
      },
      onError: (err) => addToast(errorMessage(err, 'Could not add files'), 'error'),
    });
  };

  const tabs: { key: Tab; label: string; n: number; hint: string }[] = [
    { key: 'reading', label: 'Reading', n: reading, hint: 'Being read by OCR in the background' },
    { key: 'drafts', label: 'Drafts', n: drafts, hint: 'Read but not saved: check, edit, export, then push or discard' },
    { key: 'review', label: 'Needs review', n: toReview, hint: 'Saved receipts nobody has checked yet' },
  ];

  return (
    <div className="p-8 space-y-5 overflow-auto">
      <div>
        <h1 className="text-2xl font-bold text-primary flex items-center gap-2"><InboxIcon className="w-6 h-6" />Inbox</h1>
        <p className="text-sm text-slate-500 mt-1">
          Everything waiting for you. Bills are read in the background, so you can keep working.
        </p>
      </div>

      {/* Drop zone */}
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); upload(Array.from(e.dataTransfer.files)); }}
        className={`rounded-xl border-2 border-dashed px-5 py-4 flex flex-wrap items-center gap-4 transition-colors ${
          dragging ? 'border-primary bg-blue-50' : 'border-[#9cc3e6] bg-[#F2F7FB]'}`}
      >
        <UploadCloud className="w-7 h-7 text-primary shrink-0" />
        <div className="flex-1 min-w-[16rem] text-sm text-slate-700">
          <b className="text-primary">Drop bills here</b> — photos, PDFs, ZIPs or CSV. They go into{' '}
          {batches?.length ? (
            <select value={target ?? ''} onChange={(e) => setPickedBatch(e.target.value ? Number(e.target.value) : '')}
              className="mx-1 border border-slate-300 rounded-md px-2 py-0.5 bg-white text-sm">
              {batches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          ) : <Link to="/batches" className="font-semibold text-primary underline">a new batch</Link>}
          {' '}as drafts — nothing is saved to the database until you push it.
          {watch?.config.enabled && (
            <span className="block text-xs text-slate-500 mt-0.5">Also watching <code className="bg-white px-1 rounded">{watch.config.path}</code></span>
          )}
        </div>
        <input ref={fileRef} type="file" multiple accept={ACCEPT} className="hidden"
          onChange={(e) => { const f = Array.from(e.target.files ?? []); e.target.value = ''; upload(f); }} />
        <button type="button" onClick={() => fileRef.current?.click()} disabled={enqueue.isPending}
          className="px-4 py-2 text-sm font-semibold text-white bg-primary rounded-lg hover:bg-[#153a5c] disabled:opacity-50">
          {enqueue.isPending ? 'Uploading…' : 'Choose files'}
        </button>
      </div>

      {/* Tabs */}
      <div className="flex gap-1 border-b border-slate-200">
        {tabs.map((t) => (
          <button key={t.key} type="button" onClick={() => setTab(t.key)} title={t.hint}
            className={`px-4 py-2.5 text-sm font-semibold border-b-2 -mb-px transition-colors ${
              tab === t.key ? 'border-primary text-primary' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            {t.label}
            <span className={`ml-2 rounded-full px-2 py-0.5 text-[11px] ${tab === t.key ? 'bg-primary text-white' : 'bg-slate-100 text-slate-600'}`}>{t.n}</span>
          </button>
        ))}
      </div>

      {tab === 'reading' && <QueuePanel />}

      {tab === 'drafts' && (
        draftBatches.length === 0 ? (
          <div className="py-14 text-center rounded-xl border-2 border-dashed border-slate-200 text-slate-500">
            <FolderPlus className="mx-auto h-10 w-10 text-slate-300 mb-3" />
            No drafts waiting. Drop bills above, or open a batch from <Link to="/batches" className="text-primary font-medium underline">Batches</Link>.
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {draftBatches.map(({ batch, counts }) => (
              <div key={batch.id} className="border border-slate-200 rounded-xl p-5 bg-white shadow-sm flex flex-col gap-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="font-bold text-slate-800 truncate" title={batch.name}>{batch.name}</h3>
                    <p className="text-xs text-slate-500 mt-0.5">Drafts are not in the database yet</p>
                  </div>
                  <FileEdit className="w-5 h-5 text-amber-500 shrink-0" />
                </div>
                <BatchProgress counts={counts} />
                <Link to={`/batches/${batch.id}/stage`}
                  className="mt-auto inline-flex items-center justify-center gap-2 rounded-lg bg-primary text-white px-4 py-2 text-sm font-semibold hover:bg-[#153a5c]">
                  Check {counts.drafts} draft{counts.drafts === 1 ? '' : 's'} <ArrowRight className="w-4 h-4" />
                </Link>
                <p className="-mt-2 text-[11px] text-slate-400 text-center">Edit · Export to Excel · Push approved · Discard</p>
              </div>
            ))}
          </div>
        )
      )}

      {tab === 'review' && <ReviewQueue embedded />}
    </div>
  );
}
