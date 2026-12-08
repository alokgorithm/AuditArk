import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../api/client';
import type { Receipt, ReceiptIssue } from '../types';

export interface ReviewItem extends Receipt {
  issues: ReceiptIssue[];
  low_confidence_fields: string[];
  min_field_confidence: number | null;
}

export interface ReviewQueue {
  counts: { total: number; with_errors: number; with_warnings: number; low_confidence: number };
  receipts: ReviewItem[];
  rules: ValidationRules;
}

export interface ValidationRules {
  large_amount: number;
  vendor_outlier_factor: number;
  vendor_outlier_min_receipts: number;
  total_tolerance: number;
  low_confidence: number;
}

export const useReviewQueue = (batchId?: number) =>
  useQuery({
    queryKey: ['review-queue', batchId ?? 'all'],
    queryFn: async () => {
      const { data } = await apiClient.get<ReviewQueue>('/api/review-queue', {
        params: batchId ? { batch_id: batchId } : {},
      });
      return data;
    },
    staleTime: 5000,
  });

export const useSetStatus = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, status }: { id: number; status: string }) =>
      (await apiClient.patch(`/api/receipts/${id}/status`, { status })).data,
    onSuccess: (_d, v) => {
      qc.invalidateQueries({ queryKey: ['receipt', v.id] });
      qc.invalidateQueries({ queryKey: ['receipts'] });
      qc.invalidateQueries({ queryKey: ['review-queue'] });
      qc.invalidateQueries({ queryKey: ['audit'] });
    },
  });
};

export const useBulkStatus = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ ids, status }: { ids: number[]; status: string }) =>
      (await apiClient.post<{ changed: number; skipped: number[] }>('/api/receipts/bulk-status', { ids, status })).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['receipts'] });
      qc.invalidateQueries({ queryKey: ['review-queue'] });
    },
  });
};

/** Run the validation rules on drafts that aren't saved yet (staging). */
export const validateDrafts = async (receipts: Record<string, unknown>[]) =>
  (await apiClient.post<{ results: ReceiptIssue[][] }>('/api/validate', { receipts })).data.results;

export const useValidationRules = () =>
  useQuery({
    queryKey: ['validation-rules'],
    queryFn: async () => (await apiClient.get<ValidationRules>('/api/settings/validation')).data,
  });

export const useUpdateValidationRules = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (rules: Partial<ValidationRules>) =>
      (await apiClient.put<ValidationRules>('/api/settings/validation', rules)).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['validation-rules'] });
      qc.invalidateQueries({ queryKey: ['review-queue'] });
      qc.invalidateQueries({ queryKey: ['receipts'] });
    },
  });
};

export interface AuditEvent {
  id: number;
  ts: string;
  username: string | null;
  action: string;
  entity: string;
  entity_id: string | null;
  details: Record<string, unknown> | null;
  sealed: boolean;
}

export const useAuditEvents = (params: { entity?: string; entity_id?: string | number; limit?: number; offset?: number },
                               enabled = true) =>
  useQuery({
    queryKey: ['audit', params],
    queryFn: async () => (await apiClient.get<AuditEvent[]>('/api/audit', { params })).data,
    enabled,
    staleTime: 0,
  });

export interface AuditVerifyResult {
  ok: boolean;
  chain_ok: boolean;
  entries: number;
  first_bad_id: number | null;
  message: string;
}

export const useVerifyAudit = () =>
  useMutation({
    mutationFn: async () => (await apiClient.post<AuditVerifyResult>('/api/audit/verify')).data,
  });
