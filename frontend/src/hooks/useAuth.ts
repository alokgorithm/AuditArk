import { createContext, useContext } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient, setSession } from '../api/client';
import type { Role } from './useAdmin';

export interface AuthStatus {
  login_required: boolean;
  user: { username: string; role: Role } | null;
}

export const useAuthStatus = () =>
  useQuery({
    queryKey: ['auth-status'],
    queryFn: async () => (await apiClient.get<AuthStatus>('/api/auth/status')).data,
    staleTime: 60_000,
  });

export const useLogin = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { username: string; password: string }) =>
      (await apiClient.post<{ session: string }>('/api/auth/login', v)).data,
    onSuccess: (data) => {
      setSession(data.session);
      void qc.resetQueries();
    },
  });
};

export const useLogout = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      try {
        await apiClient.post('/api/auth/logout');
      } finally {
        setSession(null);
      }
    },
    onSettled: () => void qc.resetQueries(),
  });
};

export const useRecover = () =>
  useMutation({
    mutationFn: async (v: { code: string; username: string; new_password: string }) =>
      (await apiClient.post<{ new_recovery_code: string }>('/api/auth/recover', v)).data,
  });

export const useChangePassword = () =>
  useMutation({
    mutationFn: async (v: { current_password: string; new_password: string }) =>
      (await apiClient.post('/api/auth/password', v)).data,
  });

/** Who is using the app. Without logins turned on, that's the single local admin. */
export interface CurrentUser {
  username: string | null;
  role: Role;
  loginsEnabled: boolean;
}

export const CurrentUserContext = createContext<CurrentUser>({ username: null, role: 'admin', loginsEnabled: false });

export const useCurrentUser = () => useContext(CurrentUserContext);

/** What each role may do in the UI (the backend enforces the same rules). */
export const can = {
  edit: (r: Role) => r !== 'auditor',
  review: (r: Role) => r === 'admin' || r === 'reviewer',
  lock: (r: Role) => r === 'admin' || r === 'auditor',
  delete: (r: Role) => r === 'admin' || r === 'reviewer',
  budgets: (r: Role) => r === 'admin' || r === 'reviewer',
  admin: (r: Role) => r === 'admin',
  audit: (r: Role) => r !== 'entry',
  verifyAudit: (r: Role) => r === 'admin' || r === 'auditor',
};
