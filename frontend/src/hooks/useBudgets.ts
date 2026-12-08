import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../api/client';

export type BudgetScope = 'overall' | 'hostel' | 'category';

export interface Budget {
  id: number;
  scope: BudgetScope;
  scope_value: string | null;
  monthly_limit: number;
  warn_pct: number;
}

export interface BudgetStatusItem extends Budget {
  label: string;
  spent: number;
  pct: number;
  remaining: number;
  level: 'ok' | 'warn' | 'over';
}

export interface BudgetStatus {
  year: number;
  month: number;
  budgets: BudgetStatusItem[];
  alerts: BudgetStatusItem[];
}

export interface SpendingTrend {
  months: string[];
  series: { name: string; values: number[] }[];
  receipt_counts: number[];
}

export const useBudgetStatus = (year?: number, month?: number) =>
  useQuery({
    queryKey: ['budgets', 'status', year, month],
    queryFn: async () =>
      (await apiClient.get<BudgetStatus>('/api/budgets/status', { params: { year, month } })).data,
    staleTime: 0,
  });

export const useSpendingTrend = (months = 12, group?: 'hostel' | 'category') =>
  useQuery({
    queryKey: ['budgets', 'trend', months, group ?? 'none'],
    queryFn: async () =>
      (await apiClient.get<SpendingTrend>('/api/budgets/trend', { params: { months, group } })).data,
    staleTime: 0,
  });

function useBudgetMutation<V>(fn: (v: V) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['budgets'] }),
  });
}

export const useCreateBudget = () =>
  useBudgetMutation(async (b: { scope: BudgetScope; scope_value?: string | null; monthly_limit: number; warn_pct: number }) =>
    (await apiClient.post<Budget>('/api/budgets', b)).data);

export const useUpdateBudget = () =>
  useBudgetMutation(async ({ id, ...b }: { id: number; monthly_limit?: number; warn_pct?: number }) =>
    (await apiClient.put<Budget>(`/api/budgets/${id}`, b)).data);

export const useDeleteBudget = () =>
  useBudgetMutation(async (id: number) => apiClient.delete(`/api/budgets/${id}`));
