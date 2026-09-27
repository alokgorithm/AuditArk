import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { check as checkForUpdate } from '@tauri-apps/plugin-updater';
import type { Update } from '@tauri-apps/plugin-updater';
import { relaunch } from '@tauri-apps/plugin-process';
import { UpdateContext } from './updateContext';
import type { UpdateState, UpdateStatus } from './updateContext';

const AUTO_KEY = 'auditark.autoUpdateCheck';
const FIRST_CHECK_DELAY_MS = 15_000;       // let the app and backend settle first
const RECHECK_EVERY_MS = 6 * 60 * 60 * 1000;

function readAutoCheck(): boolean {
  try {
    return localStorage.getItem(AUTO_KEY) !== 'off';
  } catch {
    return true;
  }
}

function friendlyError(err: unknown): string {
  const text = String((err as { message?: string })?.message ?? err ?? '');
  if (/network|dns|connect|timed out|offline|error sending request/i.test(text)) {
    return 'No internet connection — AuditArk works offline; updates will be checked later.';
  }
  if (/signature/i.test(text)) return 'The downloaded update failed its security check and was not installed.';
  if (/404|not found|could not fetch a valid release JSON/i.test(text)) return 'No update information published yet.';
  return text || 'Could not check for updates.';
}

/**
 * Checks GitHub Releases for a newer signed installer (only the version is
 * requested; no data about the user or their receipts is sent), and installs
 * it when the user clicks "Install & restart".
 */
export default function UpdateProvider({ children }: { children: ReactNode }) {
  const inTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
  const [status, setStatus] = useState<UpdateStatus>(inTauri ? 'idle' : 'unsupported');
  const [version, setVersion] = useState<string>();
  const [notes, setNotes] = useState<string>();
  const [progress, setProgress] = useState<number>();
  const [error, setError] = useState<string>();
  const [lastChecked, setLastChecked] = useState<Date>();
  const [autoCheck, setAutoCheckState] = useState(readAutoCheck);
  const [dismissed, setDismissed] = useState(false);
  const pending = useRef<Update | null>(null);
  const busy = useRef(false);

  const check = useCallback(async ({ silent = false }: { silent?: boolean } = {}) => {
    if (!inTauri || busy.current) return;
    busy.current = true;
    if (!silent) setStatus('checking');
    try {
      const update = await checkForUpdate({ timeout: 30_000 });
      setLastChecked(new Date());
      setError(undefined);
      if (update) {
        pending.current = update;
        setVersion(update.version);
        setNotes(update.body ?? undefined);
        setStatus('available');
      } else {
        pending.current = null;
        setStatus('up-to-date');
      }
    } catch (err) {
      setLastChecked(new Date());
      // Background checks fail quietly (e.g. no internet); manual ones explain why.
      if (silent) setStatus(s => (s === 'checking' ? 'idle' : s));
      else {
        setError(friendlyError(err));
        setStatus('error');
      }
    } finally {
      busy.current = false;
    }
  }, [inTauri]);

  const install = useCallback(async () => {
    const update = pending.current;
    if (!update) return;
    setStatus('downloading');
    setProgress(0);
    let total = 0;
    let done = 0;
    try {
      await update.downloadAndInstall((event) => {
        if (event.event === 'Started') total = event.data.contentLength ?? 0;
        else if (event.event === 'Progress') {
          done += event.data.chunkLength;
          if (total) setProgress(Math.min(100, Math.round((done / total) * 100)));
        } else if (event.event === 'Finished') setStatus('installing');
      });
      // On Windows the installer closes the app itself; this covers other cases.
      await relaunch();
    } catch (err) {
      setError(friendlyError(err));
      setStatus('error');
    }
  }, []);

  const setAutoCheck = useCallback((on: boolean) => {
    setAutoCheckState(on);
    try {
      localStorage.setItem(AUTO_KEY, on ? 'on' : 'off');
    } catch {
      /* preference just won't be remembered */
    }
  }, []);

  useEffect(() => {
    if (!inTauri || !autoCheck) return;
    const first = setTimeout(() => check({ silent: true }), FIRST_CHECK_DELAY_MS);
    const again = setInterval(() => check({ silent: true }), RECHECK_EVERY_MS);
    return () => {
      clearTimeout(first);
      clearInterval(again);
    };
  }, [inTauri, autoCheck, check]);

  const value = useMemo<UpdateState>(() => ({
    status, version, notes, progress, error, lastChecked, autoCheck, dismissed,
    check, install, setAutoCheck, dismiss: () => setDismissed(true),
  }), [status, version, notes, progress, error, lastChecked, autoCheck, dismissed, check, install, setAutoCheck]);

  return <UpdateContext.Provider value={value}>{children}</UpdateContext.Provider>;
}
