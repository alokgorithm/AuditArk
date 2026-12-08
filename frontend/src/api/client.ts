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

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (isAuthError(error)) {
      authFailureListeners.forEach((fn) => fn());
    }
    return Promise.reject(error);
  }
);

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
  return apiToken ? { 'X-API-Token': apiToken } : {};
}

/**
 * Append the token to a URL the webview loads directly (<img src>, downloads),
 * where custom headers can't be sent.
 */
export function withToken(url: string): string {
  if (!apiToken || !url) return url;
  return `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(apiToken)}`;
}
