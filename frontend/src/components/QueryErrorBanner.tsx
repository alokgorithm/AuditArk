import { AlertTriangle, RotateCw } from 'lucide-react';

interface QueryErrorBannerProps {
  title?: string;
  error?: unknown;
  onRetry?: () => void;
}

function extractErrorMessage(error: unknown): string {
  if (!error) return 'Could not connect to the local backend or database.';
  const maybeAxios = error as {
    response?: { status?: number; data?: { detail?: string } };
    message?: string;
  };
  if (maybeAxios.response?.status === 401) {
    return 'Session authentication rejected (401). Another backend process may be using the port — try restarting AuditArk.';
  }
  if (maybeAxios.response?.data?.detail) {
    return maybeAxios.response.data.detail;
  }
  return maybeAxios.message || 'Could not connect to the local backend or database.';
}

export default function QueryErrorBanner({
  title = 'Failed to load data from database',
  error,
  onRetry,
}: QueryErrorBannerProps) {
  return (
    <div
      role="alert"
      className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 rounded-xl border border-red-200 bg-red-50 p-4 text-red-900 shadow-sm"
    >
      <div className="flex items-start gap-3">
        <div className="rounded-lg bg-red-100 p-2 text-red-700 shrink-0">
          <AlertTriangle size={20} />
        </div>
        <div>
          <h3 className="text-sm font-bold text-red-900">{title}</h3>
          <p className="text-xs text-red-700 mt-0.5">{extractErrorMessage(error)}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 self-start sm:self-center rounded-lg border border-red-300 bg-white px-3.5 py-2 text-xs font-semibold text-red-800 hover:bg-red-100 transition-colors shrink-0"
        >
          <RotateCw size={14} />
          Retry
        </button>
      )}
    </div>
  );
}
