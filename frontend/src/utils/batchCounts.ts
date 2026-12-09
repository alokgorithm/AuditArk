import type { OcrJob } from '../hooks/useQueue';

export type BatchCounts = { reading: number; drafts: number; saved: number };

/** How many of a batch's bills are being read, waiting as drafts, and saved in the database. */
export function batchCounts(batch: { id: number; staging_count?: number; receipt_count?: number },
  jobs: OcrJob[] | undefined): BatchCounts {
  const reading = (jobs ?? []).filter((j) => j.batch_id === batch.id && (j.status === 'queued' || j.status === 'running')).length;
  return { reading, drafts: batch.staging_count ?? 0, saved: batch.receipt_count ?? 0 };
}

