import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertOctagon, AlertTriangle, ArrowDownRight, ArrowUpRight, CalendarCheck, CopyX, FileEdit, Landmark, Lock,
  LockOpen, Receipt, Wallet,
} from 'lucide-react';
import { useFinanceSummary, useCloseMonth, useReopenMonth } from '../hooks/useFinance';
import type { FinanceSummary } from '../hooks/useFinance';
import { can, useCurrentUser } from '../hooks/useAuth';
import { useModal } from '../components/modal/useModal';
import { useToast } from '../hooks/useToast';
import { errorMessage } from '../api/client';
import { formatInr, formatMoney } from '../utils/formatters';
import QueryErrorBanner from '../components/QueryErrorBanner';
import SpendingTrendChart from '../components/SpendingTrendChart';
import BudgetMeters from '../components/BudgetMeters';

const thisMonth = () => new Date().toISOString().slice(0, 7);
const monthName = (m: string) =>
  new Date(`${m}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });

function Kpi({ title, value, sub, tone = 'text-slate-800', icon, to }: {
  title: string; value: string; sub?: React.ReactNode; tone?: string; icon: React.ReactNode; to?: string;
}) {
  const body = (
    <div className="h-full bg-white rounded-xl border border-slate-200 p-4 hover:shadow-sm transition-shadow">
      <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
        <span>{title}</span><span className="text-slate-400">{icon}</span>
      </div>
      <div className={`mt-1.5 text-2xl font-extrabold tabular-nums ${tone}`}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-slate-500">{sub}</div>}
    </div>
  );
  return to ? <Link to={to} className="block">{body}</Link> : body;
}

function Card({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5 min-w-0">
      <div className="mb-3">
        <h2 className="text-sm font-bold text-slate-800">{title}</h2>
        {sub && <p className="text-xs text-slate-500">{sub}</p>}
      </div>
      {children}
    </div>
  );
}

function TopVendors({ s }: { s: FinanceSummary }) {
  const rows = s.top_vendors.map((v) => ({ name: v.vendor, inr: v.inr, other: false }));
  if (s.other_vendor_count > 0) rows.push({ name: `Others (${s.other_vendor_count})`, inr: s.other_vendors_inr, other: true });
  const max = Math.max(1, ...rows.map((r) => r.inr));
  return (
    <Card title="Top vendors" sub={`${monthName(s.month)}, in ₹`}>
      {rows.length === 0 ? <p className="text-sm text-slate-400">No bills this month.</p> : (
        <div className="space-y-2">
          {rows.map((r) => (
            <div key={r.name} className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3 text-sm">
              <span className="truncate text-slate-700" title={r.name}>{r.name}</span>
              <div className="h-3" title={formatInr(r.inr)}>
                <div className="h-3 rounded-r" style={{ width: `${(r.inr / max) * 100}%`, background: r.other ? '#9c9c9c' : '#257de0' }} />
              </div>
              <span className="tabular-nums text-slate-700 text-xs font-semibold">{formatInr(r.inr)}</span>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function Payables({ s }: { s: FinanceSummary }) {
  const p = s.payables;
  const boxes = [
    { label: 'Overdue', b: p.overdue, cls: 'bg-red-50 text-red-800', icon: <AlertOctagon className="w-3.5 h-3.5" /> },
    { label: 'Due in 7 days', b: p.this_week, cls: 'bg-amber-50 text-amber-800', icon: <AlertTriangle className="w-3.5 h-3.5" /> },
    { label: 'Next week', b: p.next_week, cls: 'bg-slate-50 text-slate-700', icon: null },
    { label: 'Later', b: p.later, cls: 'bg-slate-50 text-slate-700', icon: null },
  ];
  return (
    <Card title="Payables" sub="Unpaid bills by due date (all months)">
      <div className="grid grid-cols-2 gap-2">
        {boxes.map((x) => (
          <div key={x.label} className={`rounded-lg px-3 py-2 ${x.cls}`}>
            <div className="flex items-center gap-1 text-xs font-medium">{x.icon}{x.label}</div>
            <div className="text-lg font-extrabold tabular-nums">{formatInr(x.b.inr)}</div>
            <div className="text-[11px] opacity-80">{x.b.count} bill{x.b.count === 1 ? '' : 's'}</div>
          </div>
        ))}
      </div>
      <p className="mt-2 text-[11px] text-slate-400">Open a bill and press <b>Mark paid</b> to take it off this list.</p>
    </Card>
  );
}

function Currencies({ s }: { s: FinanceSummary }) {
  return (
    <Card title="Spend by currency" sub="Each currency kept apart; ₹ value at your saved rates">
      {s.by_currency.length === 0 ? <p className="text-sm text-slate-400">No bills this month.</p> : (
        <table className="w-full text-sm">
          <tbody className="divide-y divide-slate-100">
            {s.by_currency.map((c) => (
              <tr key={c.currency}>
                <td className="py-1.5 text-slate-700">{c.currency} <span className="text-xs text-slate-400">· {c.count} bill{c.count === 1 ? '' : 's'}</span></td>
                <td className="py-1.5 text-right font-semibold tabular-nums">{formatMoney(c.total, c.currency)}</td>
                <td className="py-1.5 pl-2 text-right text-xs text-slate-500 tabular-nums w-24">
                  {c.currency === 'INR' ? '' : c.inr == null ? <span className="text-amber-700">no rate</span> : `≈ ${formatInr(c.inr)}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {s.unconverted.length > 0 && (
        <p className="mt-2 text-xs text-amber-800 bg-amber-50 rounded-md px-2 py-1.5 flex items-start gap-1">
          <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
          <span>No rate for {s.unconverted.join(', ')} — left out of ₹ totals. Add it in{' '}
            <Link to="/settings#money" className="underline font-medium">Settings → Money</Link>.</span>
        </p>
      )}
    </Card>
  );
}

function MonthClose({ s }: { s: FinanceSummary }) {
  const { role } = useCurrentUser();
  const close = useCloseMonth();
  const reopen = useReopenMonth();
  const { openConfirm } = useModal();
  const { addToast } = useToast();

  if (s.closed) {
    return (
      <div className="flex items-center gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-bold rounded-full px-3 py-1.5 bg-violet-100 text-violet-800">
          <Lock className="w-3.5 h-3.5" /> {monthName(s.month)} closed
        </span>
        {can.admin(role) && (
          <button type="button" className="text-xs font-medium text-slate-600 hover:text-slate-900 inline-flex items-center gap-1"
            onClick={() => openConfirm({
              title: `Reopen ${monthName(s.month)}?`,
              message: 'Bills stay locked, but they can be unlocked and edited again. The reopening is recorded in History.',
              confirmText: 'Reopen', cancelText: 'Cancel',
              onConfirm: () => reopen.mutate(s.month, { onSuccess: () => addToast('Month reopened', 'success') }),
            })}>
            <LockOpen className="w-3.5 h-3.5" /> Reopen
          </button>
        )}
      </div>
    );
  }
  if (!can.lock(role)) return null;

  const run = (force: boolean) => close.mutate({ month: s.month, force }, {
    onSuccess: (r) => {
      if (!r.closed) {
        openConfirm({
          title: `${r.unreviewed.length} bill${r.unreviewed.length === 1 ? '' : 's'} not reviewed yet`,
          message: `Review them first (Inbox → Needs review), or close anyway: reviewed bills get locked and these ${r.unreviewed.length} stay open.`,
          confirmText: 'Close anyway', cancelText: 'Cancel',
          onConfirm: () => run(true),
        });
        return;
      }
      addToast(`${monthName(r.month)} closed: ${r.locked} bill${r.locked === 1 ? '' : 's'} locked`, 'success', 5000);
      if (r.blocked.length) addToast(`${r.blocked.length} large bill(s) need a second person to lock`, 'warning', 7000);
    },
    onError: (err) => addToast(errorMessage(err, 'Could not close the month'), 'error'),
  });

  return (
    <button type="button" disabled={close.isPending}
      onClick={() => openConfirm({
        title: `Close ${monthName(s.month)}?`,
        message: 'Every reviewed bill dated in this month is locked, so the books for the month can\'t change. Bills added later for this month are flagged.',
        confirmText: 'Close month', cancelText: 'Cancel',
        onConfirm: () => run(false),
      })}
      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50">
      <CalendarCheck className="w-4 h-4" /> Close month
    </button>
  );
}

/** The money view: what was spent, what's waiting, what can be claimed, what's due. */
export default function Dashboard() {
  const [month, setMonth] = useState(thisMonth());
  const { data: s, isLoading, isError, error, refetch } = useFinanceSummary(month);

  const change = s && s.prev_spent_inr > 0 ? ((s.spent_inr - s.prev_spent_inr) / s.prev_spent_inr) * 100 : null;
  const p = s?.payables;

  return (
    <div className="p-8 space-y-6 overflow-auto">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-primary">Dashboard</h1>
          <p className="text-sm text-slate-500 mt-1">
            {monthName(month)} · all amounts in ₹ (other currencies converted at the rates in Settings → Money)
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input type="month" value={month} max={thisMonth()} onChange={(e) => e.target.value && setMonth(e.target.value)}
            className="border border-slate-300 rounded-lg px-3 py-2 text-sm bg-white" aria-label="Month" />
          {s && <MonthClose s={s} />}
        </div>
      </div>

      {isError && <QueryErrorBanner title="Could not load the dashboard" error={error} onRetry={() => void refetch()} />}
      {isLoading && <div className="py-16 flex justify-center"><div className="animate-spin rounded-full h-10 w-10 border-b-2 border-primary" /></div>}

      {s && p && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
            <Kpi title="Spent this month" icon={<Wallet className="w-4 h-4" />} value={formatInr(s.spent_inr)} to="/receipts"
              sub={change == null ? `${s.bill_count} bills` : (
                <span className={`inline-flex items-center gap-0.5 ${change > 0 ? 'text-amber-700' : 'text-emerald-700'}`}>
                  {change > 0 ? <ArrowUpRight className="w-3.5 h-3.5" /> : <ArrowDownRight className="w-3.5 h-3.5" />}
                  {Math.abs(change).toFixed(0)}% vs last month · {s.bill_count} bills
                </span>
              )} />
            <Kpi title="Waiting for review" icon={<Receipt className="w-4 h-4" />} tone={s.review.count ? 'text-amber-700' : 'text-slate-800'}
              value={formatInr(s.review.inr)} to="/inbox?tab=review"
              sub={`${s.review.count} bill${s.review.count === 1 ? '' : 's'}${s.review.oldest_days != null ? ` · oldest ${s.review.oldest_days} day${s.review.oldest_days === 1 ? '' : 's'}` : ''}${s.drafts.count ? ` · ${s.drafts.count} drafts` : ''}`} />
            <Kpi title="GST input credit" icon={<Landmark className="w-4 h-4" />} tone="text-emerald-700" value={formatInr(s.gst_credit.total)}
              sub={<span title={s.gst_credit.no_gstin ? `${s.gst_credit.no_gstin} taxed bill(s) have no valid GSTIN, so their ₹${Math.round(s.gst_credit.no_gstin_tax)} tax can't be claimed` : undefined}>
                CGST {formatInr(s.gst_credit.cgst)} · SGST {formatInr(s.gst_credit.sgst)} · IGST {formatInr(s.gst_credit.igst)}
                {s.gst_credit.no_gstin > 0 && <span className="text-amber-700"> · {s.gst_credit.no_gstin} without GSTIN</span>}
              </span>} />
            <Kpi title="Payables due in 7 days" icon={<FileEdit className="w-4 h-4" />} value={formatInr(p.this_week.inr)}
              sub={p.overdue.count
                ? <span className="text-red-700 inline-flex items-center gap-1"><AlertOctagon className="w-3.5 h-3.5" />{formatInr(p.overdue.inr)} overdue</span>
                : 'Nothing overdue'} />
            <Kpi title="Duplicates caught" icon={<CopyX className="w-4 h-4" />} value={formatInr(s.duplicates.inr)}
              sub={`${s.duplicates.count} bill${s.duplicates.count === 1 ? '' : 's'} not counted twice`} />
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
            <div className="xl:col-span-2 min-w-0"><SpendingTrendChart /></div>
            <div className="min-w-0"><BudgetMeters /></div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <TopVendors s={s} />
            <Payables s={s} />
            <Currencies s={s} />
          </div>

          <p className="text-xs text-slate-400">
            Status this month: {s.status_counts.extracted} to review · {s.status_counts.reviewed} reviewed · {s.status_counts.locked} locked
            {s.approval_limit > 0 && <> · bills over {formatInr(s.approval_limit)} need a second person to lock</>}
          </p>
        </>
      )}
    </div>
  );
}
