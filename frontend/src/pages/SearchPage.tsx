import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Search } from 'lucide-react';
import { apiClient } from '../api/client';
import { formatCurrency, formatDate } from '../utils/formatters';

interface SearchHit {
  id: number;
  batch_id: number;
  vendor: string | null;
  date: string | null;
  invoice_no: string | null;
  total: number | null;
  category: string | null;
  hostel_no: number | null;
  status: string;
  snippet: string | null;
}

/** Render the backend's [[match]] markers as highlights, without injecting HTML. */
function Snippet({ text }: { text: string }) {
  const parts = text.split(/(\[\[.*?\]\])/g);
  return (
    <>
      {parts.map((p, i) => p.startsWith('[[') && p.endsWith(']]')
        ? <mark key={i} className="bg-yellow-200 text-slate-900 rounded px-0.5">{p.slice(2, -2)}</mark>
        : <span key={i}>{p}</span>)}
    </>
  );
}

/** Search every receipt, including the full text OCR read from the image. */
export default function SearchPage() {
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const [text, setText] = useState(q);
  // When the URL changes from outside (sidebar search box), show that query.
  const [shownQ, setShownQ] = useState(q);
  if (q !== shownQ) {
    setShownQ(q);
    // Only when it differs from what's typed; otherwise "mango " would lose its space mid-typing.
    if (text.trim() !== q) setText(q);
  }

  // Search as you type, a moment after typing stops.
  useEffect(() => {
    const t = setTimeout(() => {
      if (text.trim() !== q) setParams(text.trim() ? { q: text.trim() } : {}, { replace: true });
    }, 250);
    return () => clearTimeout(t);
  }, [text, q, setParams]);

  const { data, isFetching } = useQuery({
    queryKey: ['search', q],
    queryFn: async () => (await apiClient.get<{ count: number; results: SearchHit[] }>('/api/search', { params: { q, limit: 200 } })).data,
    enabled: q.length > 0,
    placeholderData: (prev) => prev,
  });

  return (
    <div className="p-8 space-y-5 overflow-auto">
      <h1 className="text-2xl font-bold text-primary flex items-center gap-2"><Search className="w-6 h-6" />Search</h1>
      <div className="relative max-w-2xl">
        <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
        <input autoFocus value={text} onChange={(e) => setText(e.target.value)}
          placeholder="Vendor, invoice number, GSTIN, remarks, or any word printed on the bill…"
          className="w-full pl-9 pr-3 py-3 border border-slate-300 rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/30 focus:border-[#1F4E79]" />
      </div>
      {!q ? (
        <p className="text-sm text-slate-500">
          Words match from their start, so <i>shar</i> finds <i>Sharma</i>. Every word must appear.
          Text read from receipt images is searched too, e.g. an item name.
        </p>
      ) : data && (
        <>
          <p className="text-sm text-slate-500">{data.count} result{data.count === 1 ? '' : 's'}{isFetching ? '…' : ''}</p>
          <ul className="divide-y divide-slate-100 border border-slate-200 rounded-xl bg-white">
            {data.results.map((h) => (
              <li key={h.id}>
                <Link to={`/receipts/${h.id}`} className="block px-5 py-3 hover:bg-[#F2F7FB]">
                  <div className="flex items-center justify-between gap-4">
                    <div className="font-medium text-slate-800 truncate">
                      {h.vendor || 'Unknown vendor'}
                      {h.invoice_no && <span className="text-slate-400 font-normal"> · #{h.invoice_no}</span>}
                    </div>
                    <div className="text-sm text-slate-600 tabular-nums shrink-0">
                      {h.date ? formatDate(h.date) : ''}{h.total != null ? ` · ${formatCurrency(h.total)}` : ''}
                    </div>
                  </div>
                  {h.snippet && <div className="text-xs text-slate-500 mt-1 line-clamp-2"><Snippet text={h.snippet} /></div>}
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
