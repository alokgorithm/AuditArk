import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../api/client';

type Bucket = { count: number; inr: number };

export interface FinanceSummary {
  month: string;
  closed: boolean;
  closed_months: string[];
  spent_inr: number;
  prev_spent_inr: number;
  bill_count: number;
  status_counts: { extracted: number; reviewed: number; locked: number };
  by_currency: { currency: string; count: number; total: number; inr: number | null; rate: number | null }[];
  unconverted: string[];
  top_vendors: { vendor: string; inr: number }[];
  other_vendors_inr: number;
  other_vendor_count: number;
  gst_credit: { cgst: number; sgst: number; igst: number; total: number; bills: number; no_gstin: number; no_gstin_tax: number };
  review: { count: number; inr: number; oldest_days: number | null };
  drafts: Bucket;
  payables: { overdue: Bucket; this_week: Bucket; next_week: Bucket; later: Bucket };
  duplicates: Bucket;
  approval_limit: number;
  rates: Record<string, number>;
}

export interface FinanceSettings {
  rates: Record<string, number>;
  approval_limit: number;
  closed_months: string[];
}

export interface CloseResult {
  closed: boolean;
  month: string;
  unreviewed: number[];
  locked: number;
  blocked: { id: number; reason: string }[];
}

const invalidateMoney = (qc: ReturnType<typeof useQueryClient>) => {
  for (const key of ['finance', 'receipts', 'receipt', 'stats', 'budgets', 'review']) {
    qc.invalidateQueries({ queryKey: [key] });
  }
};

export const useFinanceSummary = (month?: string) =>
  useQuery({
    queryKey: ['finance', 'summary', month ?? 'now'],
    queryFn: async () => (await apiClient.get<FinanceSummary>('/api/finance/summary', { params: { month } })).data,
    staleTime: 10_000,
  });

export const useFinanceSettings = () =>
  useQuery({
    queryKey: ['finance', 'settings'],
    queryFn: async () => (await apiClient.get<FinanceSettings>('/api/finance/settings')).data,
  });

export const useSaveFinanceSettings = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { rates?: Record<string, number>; approval_limit?: number }) =>
      (await apiClient.put<FinanceSettings>('/api/finance/settings', body)).data,
    onSuccess: () => invalidateMoney(qc),
  });
};

export const useCloseMonth = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ month, force = false }: { month: string; force?: boolean }) =>
      (await apiClient.post<CloseResult>(`/api/finance/months/${month}/close`, { force })).data,
    onSuccess: () => invalidateMoney(qc),
  });
};

export const useReopenMonth = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (month: string) => (await apiClient.post(`/api/finance/months/${month}/reopen`)).data,
    onSuccess: () => invalidateMoney(qc),
  });
};

export const useMarkPaid = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, paid }: { id: number; paid: boolean }) =>
      (await apiClient.post<{ id: number; paid_at: string | null }>(`/api/finance/receipts/${id}/paid`, { paid })).data,
    onSuccess: () => invalidateMoney(qc),
  });
};
