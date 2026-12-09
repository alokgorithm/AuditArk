import axios from 'axios';

// Default dev backend URL; overridden dynamically in packaged Tauri builds via get_api_config.
export let API_BASE = 'http://127.0.0.1:8741';

export const apiClient = axios.create({
  baseURL: API_BASE,
  timeout: 30000, // 30s timeout — OCR operations can take time
  headers: {
    'Content-Type': 'application/json',
  },
});

// A 401 means the backend answering on our port is not the one this session
// started (stale token). That's never "no data", so tell the connection monitor.
type AuthFailureListener = () => void;
const authFailureListeners = new Set<AuthFailureListener>();

export function onAuthFailure(listener: AuthFailureListener): () => void {
  authFailureListeners.add(listener);
  return () => authFailureListeners.delete(listener);
}

export function isAuthError(error: unknown): boolean {
  return (error as { response?: { status?: number } })?.response?.status === 401;
}

/** 401 because nobody is signed in (logins are on) — not an engine problem. */
export function isLoginRequired(error: unknown): boolean {
  const r = (error as { response?: { status?: number; data?: { code?: string } } })?.response;
  return r?.status === 401 && r?.data?.code === 'login_required';
}

// ── user session (only used once logins are turned on) ──────────────────
// Kept in sessionStorage so a page reload doesn't sign you out, but closing
// the app does.
const SESSION_KEY = 'auditark.session';
let sessionToken: string | null = sessionStorage.getItem(SESSION_KEY);
if (sessionToken) apiClient.defaults.headers.common['X-Session'] = sessionToken;

export function setSession(token: string | null): void {
  sessionToken = token;
  if (token) {
    sessionStorage.setItem(SESSION_KEY, token);
    apiClient.defaults.headers.common['X-Session'] = token;
  } else {
    sessionStorage.removeItem(SESSION_KEY);
    delete apiClient.defaults.headers.common['X-Session'];
  }
}

export function getSession(): string | null {
  return sessionToken;
}

type LoginRequiredListener = () => void;
const loginRequiredListeners = new Set<LoginRequiredListener>();

export function onLoginRequired(listener: LoginRequiredListener): () => void {
  loginRequiredListeners.add(listener);
  return () => loginRequiredListeners.delete(listener);
}

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (isLoginRequired(error)) {
      loginRequiredListeners.forEach((fn) => fn());
    } else if (isAuthError(error)) {
      authFailureListeners.forEach((fn) => fn());
    }
    return Promise.reject(error);
  }
);

/** Message from a failed request, for toasts. */
export function errorMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === 'string' && detail ? detail : fallback;
}

/** Open the folder holding backend.log (desktop app only). */
export async function openLogsDir(): Promise<void> {
  if (!('__TAURI_INTERNALS__' in window)) return;
  try {
    const { invoke } = await import('@tauri-apps/api/core');
    await invoke<string>('open_logs_dir');
  } catch (err) {
    console.error('Could not open logs folder', err);
  }
}

/** Restart the whole desktop app, which also starts a fresh backend. */
export async function restartApp(): Promise<void> {
  if (!('__TAURI_INTERNALS__' in window)) {
    window.location.reload();
    return;
  }
  const { relaunch } = await import('@tauri-apps/plugin-process');
  await relaunch();
}

// Per-session secret from the desktop shell. The backend rejects requests
// without it. Empty in browser-only dev mode, where the backend doesn't check.
let apiToken = '';
let apiInitError: string | null = null;

interface DesktopApiConfig {
  token: string;
  port: number;
  packaged: boolean;
  spawn_error?: string | null;
}

export function getApiInitError(): string | null {
  return apiInitError;
}

export async function initApiToken(): Promise<void> {
  if (!('__TAURI_INTERNALS__' in window)) {
    apiInitError = null;
    return;
  }
  try {
    const { invoke } = await import('@tauri-apps/api/core');
    const cfg = await invoke<DesktopApiConfig>('get_api_config');
    const port = Number(cfg?.port) || 8741;
    API_BASE = `http://127.0.0.1:${port}`;
    apiClient.defaults.baseURL = API_BASE;

    apiToken = cfg?.token || '';
    if (apiToken) {
      apiClient.defaults.headers.common['X-API-Token'] = apiToken;
    } else {
      delete apiClient.defaults.headers.common['X-API-Token'];
    }

    if (cfg?.spawn_error) {
      apiInitError = cfg.spawn_error;
    } else if (!apiToken) {
      apiInitError = 'Desktop shell returned an empty API security token.';
    } else {
      apiInitError = null;
    }
  } catch (err) {
    console.error('Failed to get API config from desktop shell', err);
    apiToken = '';
    delete apiClient.defaults.headers.common['X-API-Token'];
    apiInitError = err instanceof Error ? err.message : 'Failed to initialize desktop backend connection.';
  }
}

/** Headers for requests made outside apiClient (e.g. raw fetch). */
export function authHeaders(): Record<string, string> {
  const h: Record<string, string> = apiToken ? { 'X-API-Token': apiToken } : {};
  if (sessionToken) h['X-Session'] = sessionToken;
  return h;
}

/**
 * Append the token to a URL the webview loads directly (<img src>, downloads),
 * where custom headers can't be sent.
 */
export function withToken(url: string): string {
  if (!url) return url;
  const params = [
    apiToken ? `token=${encodeURIComponent(apiToken)}` : '',
    sessionToken ? `session=${encodeURIComponent(sessionToken)}` : '',
  ].filter(Boolean);
  if (!params.length) return url;
  return `${url}${url.includes('?') ? '&' : '?'}${params.join('&')}`;
}
