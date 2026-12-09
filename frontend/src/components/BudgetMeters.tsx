import { Link } from 'react-router-dom';
import { AlertOctagon, AlertTriangle, CheckCircle2, Wallet } from 'lucide-react';
import { useBudgetStatus } from '../hooks/useBudgets';
import type { BudgetStatusItem } from '../hooks/useBudgets';

const inr = (n: number) => '₹' + Math.round(n).toLocaleString('en-IN');

// Meter: the fill carries severity; the track is a light step of the same hue,
// and every state also shows an icon + word, so color never carries it alone.
const LEVEL = {
  ok: { fill: '#257de0', track: '#dbeafb', Icon: CheckCircle2, word: 'On track', text: 'text-slate-600' },
  warn: { fill: '#fbb315', track: '#fdf0cf', Icon: AlertTriangle, word: 'Near limit', text: 'text-amber-700' },
  over: { fill: '#dc3c3d', track: '#f8dcdc', Icon: AlertOctagon, word: 'Over budget', text: 'text-red-700' },
} as const;

export function BudgetMeter({ b }: { b: BudgetStatusItem }) {
  const L = LEVEL[b.level];
  const pct = Math.min(100, b.pct);
  return (
    <div className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-3 text-sm">
      <div className="truncate text-slate-700" title={b.label}>{b.label}</div>
      <div className="h-2 rounded-full" style={{ background: L.track }} title={`${b.pct}% of ${inr(b.monthly_limit)}`}>
        <div className="h-2 rounded-full" style={{ width: `${pct}%`, background: L.fill }} />
      </div>
      <div className={`flex items-center gap-1.5 text-xs tabular-nums whitespace-nowrap ${L.text}`}>
        <L.Icon className="w-3.5 h-3.5" aria-hidden />
        <span className="font-semibold">{inr(b.spent)}</span>
        <span className="text-slate-400">/ {inr(b.monthly_limit)}</span>
        <span className="sr-only">{L.word}</span>
      </div>
    </div>
  );
}

/** Dashboard card: this month's spending against each budget. */
export default function BudgetMeters() {
  const { data, isLoading } = useBudgetStatus();
  const monthName = data ? new Date(data.year, data.month - 1, 1).toLocaleString('en-IN', { month: 'long', year: 'numeric' }) : '';
  return (
    <div className="bg-white border border-slate-200 rounded-xl p-5">
      <div className="flex items-center justify-between mb-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-800 flex items-center gap-2"><Wallet className="w-4 h-4 text-[#1F4E79]" />Budgets</h2>
          <p className="text-xs text-slate-500">{monthName}</p>
        </div>
        <Link to="/budgets" className="text-xs font-medium text-[#1F4E79] hover:underline">Manage</Link>
      </div>
      {isLoading ? (
        <div className="text-sm text-slate-400 py-4">Loading…</div>
      ) : !data?.budgets.length ? (
        <div className="text-sm text-slate-500 py-4">
          No budgets yet. <Link to="/budgets" className="text-[#1F4E79] font-medium hover:underline">Set a monthly limit</Link> per hostel or category to get alerts.
        </div>
      ) : (
        <>
          {data.alerts.length > 0 && (
            <div className="mb-3 space-y-1">
              {data.alerts.map((a) => {
                const L = LEVEL[a.level];
                return (
                  <div key={a.id} className={`flex items-center gap-2 text-xs rounded-lg px-3 py-2 ${a.level === 'over' ? 'bg-red-50 text-red-800' : 'bg-amber-50 text-amber-800'}`}>
                    <L.Icon className="w-4 h-4 shrink-0" />
                    <span><b>{a.label}</b>: {L.word.toLowerCase()} — {a.pct}% used ({inr(a.spent)} of {inr(a.monthly_limit)})</span>
                  </div>
                );
              })}
            </div>
          )}
          <div className="space-y-2.5">
            {data.budgets.map((b) => <BudgetMeter key={b.id} b={b} />)}
          </div>
        </>
      )}
    </div>
  );
}
