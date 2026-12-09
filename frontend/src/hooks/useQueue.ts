import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../api/client';

export type JobStatus = 'queued' | 'running' | 'done' | 'failed' | 'duplicate' | 'cancelled';

export interface OcrJob {
  id: number;
  batch_id: number | null;
  batch_name: string | null;
  filename: string;
  source: 'upload' | 'watch';
  status: JobStatus;
  error: string | null;
  receipt_id: number | null;
  draft_id?: number | null;
  attempts: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface QueueStatus {
  paused: boolean;
  counts: Record<JobStatus, number>;
  jobs: OcrJob[];
  avg_seconds: number | null;
  worker_alive: boolean;
}

/** Polls quickly while anything is queued or running, slowly otherwise. */
export const useQueue = (batchId?: number) =>
  useQuery({
    queryKey: ['queue', batchId ?? 'all'],
    queryFn: async () => {
      const { data } = await apiClient.get<QueueStatus>('/api/queue', {
        params: batchId ? { batch_id: batchId } : {},
      });
      return data;
    },
    staleTime: 0,
    refetchInterval: (q) => {
      const c = q.state.data?.counts;
      return c && (c.queued || c.running) ? 1500 : 10000;
    },
  });

function useQueueAction<TVars, TData = unknown>(fn: (v: TVars) => Promise<TData>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['queue'] });
      qc.invalidateQueries({ queryKey: ['receipts'] });
      qc.invalidateQueries({ queryKey: ['review-queue'] });
    },
  });
}

export const useEnqueueFiles = () =>
  useQueueAction(async ({ batchId, files }: { batchId: number; files: File[] }) => {
    const form = new FormData();
    files.forEach((f) => form.append('files', f));
    const { data } = await apiClient.post<{ queued: number; csv_receipts: number; errors: string[] }>(
      `/api/queue/batches/${batchId}`, form,
      { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 300_000 },
    );
    return data;
  });

export const usePauseQueue = () =>
  useQueueAction(async (paused: boolean) => apiClient.post(paused ? '/api/queue/pause' : '/api/queue/resume'));

export const useRetryJobs = () =>
  useQueueAction(async (ids?: number[]) => apiClient.post('/api/queue/retry', { ids: ids ?? null }));

export const useCancelJobs = () =>
  useQueueAction(async (ids: number[]) => apiClient.post('/api/queue/cancel', { ids }));

export const useClearFinished = () =>
  useQueueAction(async (batchId?: number) =>
    apiClient.post('/api/queue/clear', null, { params: batchId ? { batch_id: batchId } : {} }));
