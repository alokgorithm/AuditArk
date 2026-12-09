import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../api/client';

export interface LicenseStatus {
  state: 'trial' | 'trial_expired' | 'licensed' | 'license_expired';
  machine_id: string;
  trial_days: number;
  days_left?: number | null;
  trial_ends?: string;
  name?: string;
  email?: string;
  plan?: string;
  expires?: string | null;
  license_id?: string;
  machine_locked?: boolean;
  watermark: boolean;
  message?: string | null;
}

export function useLicense() {
  return useQuery({
    queryKey: ['license'],
    queryFn: async () => (await apiClient.get<LicenseStatus>('/api/license')).data,
    staleTime: 60 * 60 * 1000,
  });
}

export function useActivateLicense() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (key: string) => (await apiClient.post<LicenseStatus>('/api/license', { key })).data,
    onSuccess: (data) => queryClient.setQueryData(['license'], data),
  });
}

export function useRemoveLicense() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => (await apiClient.delete<LicenseStatus>('/api/license')).data,
    onSuccess: (data) => queryClient.setQueryData(['license'], data),
  });
}
