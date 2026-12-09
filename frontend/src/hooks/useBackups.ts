import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../api/client';

export interface BackupInfo {
  name: string;
  kind: 'manual' | 'auto' | 'pre-restore';
  created_at: string;
  size_bytes: number;
}

export interface BackupList {
  folder: string;
  backups: BackupInfo[];
}

// Backups and restores can take a while with many receipt images.
const LONG_TIMEOUT = 10 * 60 * 1000;

export function useBackups() {
  return useQuery({
    queryKey: ['backups'],
    queryFn: async () => {
      const { data } = await apiClient.get<BackupList>('/api/backups');
      return data;
    },
  });
}

export function useCreateBackup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<BackupInfo>('/api/backups', null, { timeout: LONG_TIMEOUT });
      return data;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['backups'] }),
  });
}

export function useDeleteBackup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) => {
      await apiClient.delete(`/api/backups/${encodeURIComponent(name)}`);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['backups'] }),
  });
}

export function useCopyBackup() {
  return useMutation({
    mutationFn: async ({ name, dest }: { name: string; dest: string }) => {
      const { data } = await apiClient.post<{ path: string }>(
        `/api/backups/${encodeURIComponent(name)}/copy`, { dest }, { timeout: LONG_TIMEOUT },
      );
      return data;
    },
  });
}

/** Restore from a listed backup (`name`) or from a zip anywhere on disk (`path`). */
export function useRestoreBackup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (source: { name: string } | { path: string }) => {
      const { data } = 'name' in source
        ? await apiClient.post(`/api/backups/${encodeURIComponent(source.name)}/restore`, null, { timeout: LONG_TIMEOUT })
        : await apiClient.post('/api/backups/restore-file', { path: source.path }, { timeout: LONG_TIMEOUT });
      return data as { restored_from: string; files_restored: number; safety_backup: string };
    },
    // Every cached list (receipts, batches, vendors...) is now stale.
    onSuccess: () => queryClient.invalidateQueries(),
  });
}
