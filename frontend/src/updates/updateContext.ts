import { createContext, useContext } from 'react';

export type UpdateStatus =
  | 'idle' | 'checking' | 'up-to-date' | 'available' | 'downloading' | 'installing' | 'error' | 'unsupported';

export interface UpdateState {
  status: UpdateStatus;
  version?: string;          // the new version, when one is available
  notes?: string;            // release notes of the new version
  progress?: number;         // 0–100 while downloading
  error?: string;
  lastChecked?: Date;
  autoCheck: boolean;
  dismissed: boolean;        // "Later" on the banner, for this session
  check: (opts?: { silent?: boolean }) => Promise<void>;
  install: () => Promise<void>;
  setAutoCheck: (on: boolean) => void;
  dismiss: () => void;
}

export const UpdateContext = createContext<UpdateState | null>(null);

export function useUpdates(): UpdateState {
  const ctx = useContext(UpdateContext);
  if (!ctx) throw new Error('useUpdates must be used inside <UpdateProvider>');
  return ctx;
}
