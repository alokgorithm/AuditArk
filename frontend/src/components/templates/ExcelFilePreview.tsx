import { useEffect, useRef, useState } from 'react';
import { FileSpreadsheet, Loader2 } from 'lucide-react';
import { apiClient } from '../../api/client';
import type { TemplatePayload } from '../../hooks/useTemplates';

/** Picture of the user's Excel form filled with sample bills, rendered by the backend. */
export default function ExcelFilePreview({ template }: { template: TemplatePayload }) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const lastUrl = useRef('');

  const payload = JSON.stringify(template);
  const hasFile = Boolean(template.source_file);

  useEffect(() => {
    if (!hasFile) return;
    let cancelled = false;
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        const { data } = await apiClient.post('/api/templates/preview-image?width=900', JSON.parse(payload), {
          responseType: 'blob',
        });
        if (cancelled) return;
        const next = URL.createObjectURL(data);
        if (lastUrl.current) URL.revokeObjectURL(lastUrl.current);
        lastUrl.current = next;
        setUrl(next);
        setError('');
      } catch {
        if (!cancelled) setError('Preview could not be generated from this Excel file.');
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 400);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [payload, hasFile]);

  useEffect(() => () => {
    if (lastUrl.current) URL.revokeObjectURL(lastUrl.current);
  }, []);

  if (!hasFile) {
    return (
      <div className="flex w-full max-w-3xl flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed border-slate-300 bg-white p-16 text-center text-slate-500">
        <FileSpreadsheet size={40} className="text-emerald-600" />
        <span className="text-sm font-semibold">Upload your Excel form to see it filled with sample bills.</span>
      </div>
    );
  }

  return (
    <div className="relative w-full max-w-3xl rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
      <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
        Preview with sample bills (first sheet)
      </div>
      {url && <img src={url} alt="Excel template preview" className="w-full h-auto" />}
      {loading && (
        <div className="absolute top-3 right-3 flex items-center gap-1.5 rounded-full bg-white/90 px-3 py-1 text-[11px] font-semibold text-slate-500 shadow">
          <Loader2 size={12} className="animate-spin" /> Updating preview…
        </div>
      )}
      {error && <div className="p-6 text-sm text-red-600">{error}</div>}
    </div>
  );
}
