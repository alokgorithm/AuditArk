import { useState } from 'react';
import { Coins, Plus, Trash2 } from 'lucide-react';
import { useFinanceSettings, useSaveFinanceSettings } from '../hooks/useFinance';
import type { FinanceSettings } from '../hooks/useFinance';
import { useCurrentUser } from '../hooks/useAuth';
import { useToast } from '../hooks/useToast';
import { errorMessage } from '../api/client';

const input = 'px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/30';

/** Settings → Money: rupee rates for other currencies, and the two-person approval limit. */
export default function MoneyPanel() {
  const { data } = useFinanceSettings();
  if (!data) return null;
  return <MoneyEditor key={JSON.stringify(data)} data={data} />;
}

function MoneyEditor({ data }: { data: FinanceSettings }) {
  const save = useSaveFinanceSettings();
  const { addToast } = useToast();
  const admin = useCurrentUser().role === 'admin';
  const [rates, setRates] = useState(() => Object.entries(data.rates)
    .filter(([c]) => c !== 'INR').map(([code, rate]) => ({ code, rate: String(rate) })));
  const [limit, setLimit] = useState(String(data.approval_limit));

  const submit = () => {
    const clean: Record<string, number> = {};
    for (const r of rates) {
      const code = r.code.trim().toUpperCase();
      const v = Number(r.rate);
      if (/^[A-Z]{3}$/.test(code) && v > 0) clean[code] = v;
    }
    save.mutate({ rates: clean, approval_limit: Number(limit) || 0 }, {
      onSuccess: () => addToast('Money settings saved', 'success'),
      onError: (err) => addToast(errorMessage(err, 'Could not save'), 'error'),
    });
  };

  return (
    <div id="money" className="bg-white border border-slate-200 rounded-xl overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-100">
        <h3 className="font-bold text-slate-800 text-sm flex items-center gap-2"><Coins className="w-4 h-4 text-[#1F4E79]" />Money</h3>
        <p className="text-xs text-slate-500 mt-1">
          Rupees per unit of each foreign currency. Used only to add bills up in ₹ (Dashboard, budgets, reports) — the bills
          themselves keep their own currency. Bills in a currency with no rate are left out of ₹ totals and flagged.
        </p>
      </div>
      <div className="px-5 py-4 grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div>
          <div className="text-xs font-semibold text-slate-700 mb-2">Exchange rates (₹ per 1 unit)</div>
          <div className="space-y-2">
            {rates.map((r, i) => (
              <div key={i} className="flex items-center gap-2">
                <input value={r.code} maxLength={3} disabled={!admin} aria-label="Currency code"
                  onChange={(e) => setRates((rs) => rs.map((x, j) => j === i ? { ...x, code: e.target.value.toUpperCase() } : x))}
                  className={`${input} w-20 uppercase`} />
                <span className="text-slate-400 text-sm">= ₹</span>
                <input type="number" min={0} step="0.01" value={r.rate} disabled={!admin} aria-label={`Rate for ${r.code}`}
                  onChange={(e) => setRates((rs) => rs.map((x, j) => j === i ? { ...x, rate: e.target.value } : x))}
                  className={`${input} w-32`} />
                {admin && (
                  <button type="button" onClick={() => setRates((rs) => rs.filter((_, j) => j !== i))} title="Remove"
                    className="p-1.5 text-slate-400 hover:text-red-600 rounded"><Trash2 className="w-4 h-4" /></button>
                )}
              </div>
            ))}
          </div>
          {admin && (
            <button type="button" onClick={() => setRates((rs) => [...rs, { code: '', rate: '' }])}
              className="mt-2 text-xs font-semibold text-[#1F4E79] inline-flex items-center gap-1"><Plus className="w-3.5 h-3.5" />Add currency</button>
          )}
        </div>
        <div>
          <label className="text-xs text-slate-600 flex flex-col gap-1">
            <span className="font-semibold text-slate-700">Two-person approval above (₹)</span>
            <input type="number" min={0} step={1000} value={limit} disabled={!admin} onChange={(e) => setLimit(e.target.value)}
              className={`${input} w-48`} />
            <span className="text-slate-400">
              When people sign in, a bill above this amount can only be locked by someone other than the person who
              reviewed it. 0 turns this off.
            </span>
          </label>
          {data.closed_months.length > 0 && (
            <div className="mt-4 text-xs text-slate-600">
              <span className="font-semibold text-slate-700">Closed months:</span> {data.closed_months.join(', ')}
            </div>
          )}
        </div>
      </div>
      {admin && (
        <div className="px-5 py-3 bg-slate-50 border-t border-slate-100 flex justify-end">
          <button type="button" onClick={submit} disabled={save.isPending}
            className="px-4 py-2 text-sm font-semibold text-white bg-[#1F4E79] rounded-lg hover:bg-[#173d5f] disabled:opacity-50">
            {save.isPending ? 'Saving…' : 'Save'}
          </button>
        </div>
      )}
    </div>
  );
}
