import { useEffect, useRef, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { apiClient } from '../../api/client';
import type { TemplatePayload } from '../../hooks/useTemplates';

/**
 * Live preview of a voucher format: the backend renders the real PDF (so the
 * preview is exactly what gets printed), refreshed shortly after edits stop.
 */
export default function VoucherPdfPreview({ template }: { template: TemplatePayload }) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const lastUrl = useRef('');

  const payload = JSON.stringify(template);

  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        const { data } = await apiClient.post('/api/templates/preview', JSON.parse(payload), {
          responseType: 'blob',
        });
        if (cancelled) return;
        const next = URL.createObjectURL(data);
        if (lastUrl.current) URL.revokeObjectURL(lastUrl.current);
        lastUrl.current = next;
        setUrl(next);
        setError('');
      } catch {
        if (!cancelled) setError('Preview could not be generated. Check the voucher settings.');
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 700);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [payload]);

  useEffect(() => () => {
    if (lastUrl.current) URL.revokeObjectURL(lastUrl.current);
  }, []);

  return (
    <div className="relative w-full max-w-3xl flex-1 min-h-[600px] rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
      {url && <iframe title="Voucher preview" src={`${url}#view=FitH`} className="w-full h-full min-h-[600px]" />}
      {(loading || (!url && !error)) && (
        <div className="absolute top-3 right-3 flex items-center gap-1.5 rounded-full bg-white/90 px-3 py-1 text-[11px] font-semibold text-slate-500 shadow">
          <Loader2 size={12} className="animate-spin" /> Updating preview…
        </div>
      )}
      {error && <div className="p-6 text-sm text-red-600">{error}</div>}
    </div>
  );
}
