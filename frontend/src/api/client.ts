import axios from 'axios';

// Backend always runs on localhost:8741 (both dev and packaged)
const BASE_URL = 'http://127.0.0.1:8741';

export const API_BASE = BASE_URL;

export const apiClient = axios.create({
  baseURL: BASE_URL,
  timeout: 30000, // 30s timeout — OCR operations can take time
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    return Promise.reject(error);
  }
);

// Per-session secret from the desktop shell. The backend rejects requests
// without it. Empty in browser-only dev mode, where the backend doesn't check.
let apiToken = '';

export async function initApiToken(): Promise<void> {
  if (!('__TAURI_INTERNALS__' in window)) return;
  try {
    const { invoke } = await import('@tauri-apps/api/core');
    apiToken = await invoke<string>('get_api_token');
    apiClient.defaults.headers.common['X-API-Token'] = apiToken;
  } catch (err) {
    console.error('Failed to get API token from desktop shell', err);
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
