import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../api/client';

export interface DashboardStats {
  total_receipts: number;
  total_batches: number;
  total_vendors: number;
  grand_total: number;
}

/** Summary counts for the dashboard, computed by the backend in SQL. */
export const useStats = () => {
  return useQuery({
    // Under 'receipts' so every receipt mutation's invalidation refreshes it too.
    queryKey: ['receipts', 'stats'],
    queryFn: async () => {
      const { data } = await apiClient.get<DashboardStats>('/api/stats');
      return data;
    },
    // Cheap query; always refresh when the dashboard opens (vendor/batch
    // changes don't invalidate the 'receipts' key).
    staleTime: 0,
  });
};
