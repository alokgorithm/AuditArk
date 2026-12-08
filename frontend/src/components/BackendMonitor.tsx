import { useCallback, useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, FolderOpen, Power, RotateCw } from 'lucide-react';
import {
  API_BASE,
  authHeaders,
  initApiToken,
  onAuthFailure,
  openLogsDir,
  restartApp,
} from '../api/client';

const POLL_MS = 12_000;
// One missed check can just be a busy moment; two in a row means trouble.
const FAILS_BEFORE_BANNER = 2;

type Problem = null | 'unreachable' | 'token' | 'database';

const MESSAGES: Record<Exclude<Problem, null>, string> = {
  unreachable:
    'The AuditArk engine stopped responding, so pages may look empty. Data on disk is safe.',
  token:
    'Another AuditArk engine is answering instead of this session’s one (security token mismatch), so pages may look empty.',
  database: 'The engine is running but cannot open the database.',
};

/**
 * Watches the backend after startup. BackendGate only checks once, at launch;
 * without this, a backend that crashed or was replaced mid-session just made
 * every page look like it had no data.
 */
export default function BackendMonitor() {
  const queryClient = useQueryClient();
  const [problem, setProblem] = useState<Problem>(null);
  const [busy, setBusy] = useState(false);
  const fails = useRef(0);
  const hadProblem = useRef(false);

  const check = useCallback(async () => {
    let next: Problem = null;
    try {
      const res = await axios.get(`${API_BASE}/api/health`, {
        headers: authHeaders(),
        timeout: 5000,
      });
      if (res.data?.token_valid === false) next = 'token';
      else if (res.data?.db_ready === false) next = 'database';
      fails.current = 0;
    } catch {
      fails.current += 1;
      if (fails.current >= FAILS_BEFORE_BANNER) next = 'unreachable';
      else return; // wait for a second miss before alarming anyone
    }

    if (next) {
      hadProblem.current = true;
    } else if (hadProblem.current) {
      // Recovered: reload whatever the pages failed to load meanwhile.
      hadProblem.current = false;
      void queryClient.invalidateQueries();
    }
    setProblem(next);
  }, [queryClient]);

  useEffect(() => {
    const id = setInterval(() => void check(), POLL_MS);
    // Any 401 from a data request: re-check now instead of waiting.
    const off = onAuthFailure(() => void check());
    return () => {
      clearInterval(id);
      off();
    };
  }, [check]);

  const reconnect = async () => {
    setBusy(true);
    try {
      await initApiToken();
      fails.current = FAILS_BEFORE_BANNER - 1;
      await check();
    } finally {
      setBusy(false);
    }
  };

  if (!problem) return null;

  return (
    <div
      role="alert"
      className="mx-4 mt-4 flex flex-col gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-900 shadow-sm md:flex-row md:items-center md:justify-between"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle size={20} className="mt-0.5 shrink-0 text-amber-600" />
        <div>
          <p className="text-sm font-bold">Connection to the engine lost</p>
          <p className="text-xs text-amber-800">{MESSAGES[problem]}</p>
        </div>
      </div>
      <div className="flex shrink-0 flex-wrap gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={() => void reconnect()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold hover:bg-amber-100 disabled:opacity-50"
        >
          <RotateCw size={14} className={busy ? 'animate-spin' : ''} />
          Reconnect
        </button>
        <button
          type="button"
          onClick={() => void restartApp()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
        >
          <Power size={14} />
          Restart AuditArk
        </button>
        <button
          type="button"
          onClick={() => void openLogsDir()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold hover:bg-amber-100"
        >
          <FolderOpen size={14} />
          Open logs
        </button>
      </div>
    </div>
  );
}
