/** Hooks for admin settings: users, watch folder, encrypted backups, accounting. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../api/client';

// ── users ──────────────────────────────────────────────────────────────────

export type Role = 'admin' | 'reviewer' | 'entry' | 'auditor';

export interface AppUser {
  id: number;
  username: string;
  display_name: string;
  role: Role;
  active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export const ROLE_LABELS: Record<Role, string> = {
  admin: 'Admin',
  reviewer: 'Reviewer',
  entry: 'Data entry',
  auditor: 'Auditor',
};

export const ROLE_HELP: Record<Role, string> = {
  admin: 'Everything, including users, settings and backups.',
  reviewer: 'Enter and correct receipts, mark them reviewed, delete, set budgets.',
  entry: 'Enter and correct receipts. Cannot mark them reviewed or delete.',
  auditor: 'Read and export everything, lock/unlock receipts, verify the audit log. Cannot change data.',
};

export const useUsers = (enabled = true) =>
  useQuery({
    queryKey: ['users'],
    queryFn: async () => (await apiClient.get<AppUser[]>('/api/users')).data,
    enabled,
  });

export const useCreateUser = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (u: { username: string; password: string; role: Role; display_name?: string }) =>
      (await apiClient.post<{ user: AppUser; recovery_code: string | null; session?: string }>('/api/users', u)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['users'] }),
  });
};

export const useUpdateUser = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...u }: { id: number; role?: Role; active?: boolean; password?: string; display_name?: string }) =>
      (await apiClient.patch<AppUser>(`/api/users/${id}`, u)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['users'] }),
  });
};

// ── watch folder ───────────────────────────────────────────────────────────

export interface WatchConfig {
  enabled: boolean;
  path: string;
  batch_mode: 'daily' | 'fixed';
  batch_id: number | null;
  move_imported: boolean;
}

export interface WatchInfo {
  config: WatchConfig;
  state: { last_scan: string | null; last_error: string | null; last_imported: number };
  imported_total: number;
}

export const useWatch = () =>
  useQuery({
    queryKey: ['watch'],
    queryFn: async () => (await apiClient.get<WatchInfo>('/api/watch')).data,
    refetchInterval: 15000,
  });

export const useUpdateWatch = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (c: Partial<WatchConfig>) => (await apiClient.put('/api/watch', c)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['watch'] }),
  });
};

export const useScanNow = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => (await apiClient.post<{ imported: number }>('/api/watch/scan')).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['watch'] });
      qc.invalidateQueries({ queryKey: ['queue'] });
    },
  });
};

// ── encrypted backups ──────────────────────────────────────────────────────

export interface SecureBackupInfo {
  config: { enabled: boolean; folder: string; interval_hours: number; keep: number };
  state: { last_run?: string; last_file?: string; last_error?: string | null; last_error_at?: string };
  password_set: boolean;
  files: { name: string; path: string; size_bytes: number; created_at: string }[];
}

export const useSecureBackups = (enabled = true) =>
  useQuery({
    queryKey: ['secure-backups'],
    queryFn: async () => (await apiClient.get<SecureBackupInfo>('/api/secure-backups')).data,
    enabled,
  });

function useSecureMutation<V>(fn: (v: V) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: ['secure-backups'] }) });
}

export const useUpdateSecureBackups = () =>
  useSecureMutation(async (c: Partial<SecureBackupInfo['config']>) => (await apiClient.put('/api/secure-backups', c)).data);

export const useSetBackupPassword = () =>
  useSecureMutation(async (password: string) => (await apiClient.post('/api/secure-backups/password', { password })).data);

export const useRunSecureBackup = () =>
  useSecureMutation(async () =>
    (await apiClient.post<{ name: string; path: string }>('/api/secure-backups/run', null, { timeout: 600_000 })).data);

export const useRestoreSecureBackup = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { path: string; password: string }) =>
      (await apiClient.post('/api/secure-backups/restore', v, { timeout: 600_000 })).data,
    onSuccess: () => qc.invalidateQueries(),
  });
};

// ── accounting (Tally / GST) ───────────────────────────────────────────────

export interface AccountingSettings {
  company_name: string;
  company_state_code: string;
  purchase_ledger: string;
  party_group: string;
  cgst_ledger: string;
  sgst_ledger: string;
  igst_ledger: string;
  round_off_ledger: string;
  voucher_type: string;
  create_party_ledgers: boolean;
}

export const useAccountingSettings = () =>
  useQuery({
    queryKey: ['accounting-settings'],
    queryFn: async () =>
      (await apiClient.get<{ settings: AccountingSettings; state_codes: Record<string, string> }>('/api/settings/accounting')).data,
  });

export const useUpdateAccountingSettings = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (s: Partial<AccountingSettings>) => (await apiClient.put('/api/settings/accounting', s)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['accounting-settings'] }),
  });
};
