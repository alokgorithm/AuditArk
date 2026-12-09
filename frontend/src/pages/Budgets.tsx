import { useState } from 'react';
import { Plus, Trash2, Wallet, Check, X, Pencil } from 'lucide-react';
import { useBudgetStatus, useCreateBudget, useDeleteBudget, useUpdateBudget } from '../hooks/useBudgets';
import type { BudgetScope, BudgetStatusItem } from '../hooks/useBudgets';
import { BudgetMeter } from '../components/BudgetMeters';
import SpendingTrendChart from '../components/SpendingTrendChart';
import { useToast } from '../hooks/useToast';
import { useModal } from '../components/modal/useModal';
import { errorMessage } from '../api/client';
import { can, useCurrentUser } from '../hooks/useAuth';

const SCOPE_LABEL: Record<BudgetScope, string> = { overall: 'All spending', hostel: 'Hostel', category: 'Category' };
const input = 'px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/30';

export default function Budgets() {
  const now = new Date();
  const [ym, setYm] = useState(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`);
  const [year, month] = ym.split('-').map(Number);
  const { data, isLoading } = useBudgetStatus(year, month);
  const createBudget = useCreateBudget();
  const { role } = useCurrentUser();
  const editable = can.budgets(role);
  const { addToast } = useToast();

  const [scope, setScope] = useState<BudgetScope>('hostel');
  const [value, setValue] = useState('');
  const [limit, setLimit] = useState('');
  const [warn, setWarn] = useState('80');

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    createBudget.mutate(
      { scope, scope_value: scope === 'overall' ? null : value.trim(), monthly_limit: Number(limit), warn_pct: Number(warn) },
      {
        onSuccess: () => { setValue(''); setLimit(''); addToast('Budget added', 'success'); },
        onError: (err) => addToast(errorMessage(err, 'Could not add budget'), 'error'),
      },
    );
  };

  return (
    <div className="p-8 space-y-6 overflow-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-primary flex items-center gap-2"><Wallet className="w-6 h-6" />Budgets</h1>
          <p className="text-sm text-slate-500 mt-1">Monthly limits per hostel or category. The Dashboard warns when spending gets close.</p>
        </div>
        <label className="text-sm text-slate-600 flex items-center gap-2">
          Month
          <input type="month" value={ym} onChange={(e) => e.target.value && setYm(e.target.value)} className={input} />
        </label>
      </div>

      {editable && (
        <form onSubmit={submit} className="bg-slate-50 border border-slate-200 rounded-xl p-4 flex flex-wrap items-end gap-3">
          <label className="text-xs text-slate-600 flex flex-col gap-1">
            Applies to
            <select value={scope} onChange={(e) => setScope(e.target.value as BudgetScope)} className={input}>
              <option value="hostel">A hostel</option>
              <option value="category">A category</option>
              <option value="overall">All spending</option>
            </select>
          </label>
          {scope !== 'overall' && (
            <label className="text-xs text-slate-600 flex flex-col gap-1">
              {scope === 'hostel' ? 'Hostel number' : 'Category name'}
              <input value={value} onChange={(e) => setValue(e.target.value)} required className={`${input} w-40`}
                inputMode={scope === 'hostel' ? 'numeric' : 'text'} placeholder={scope === 'hostel' ? 'e.g. 4' : 'e.g. Groceries'} />
            </label>
          )}
          <label className="text-xs text-slate-600 flex flex-col gap-1">
            Monthly limit (₹)
            <input type="number" min={1} step="any" value={limit} onChange={(e) => setLimit(e.target.value)} required className={`${input} w-36`} />
          </label>
          <label className="text-xs text-slate-600 flex flex-col gap-1">
            Warn at (%)
            <input type="number" min={1} max={100} value={warn} onChange={(e) => setWarn(e.target.value)} required className={`${input} w-24`} />
          </label>
          <button type="submit" disabled={createBudget.isPending}
            className="px-4 py-2 bg-[#1F4E79] text-white text-sm font-medium rounded-lg hover:bg-[#173d5f] disabled:opacity-50 flex items-center gap-1.5">
            <Plus className="w-4 h-4" />Add budget
          </button>
        </form>
      )}

      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        {isLoading ? (
          <div className="p-6 text-sm text-slate-400">Loading…</div>
        ) : !data?.budgets.length ? (
          <div className="p-6 text-sm text-slate-500">No budgets yet.</div>
        ) : (
          <ul className="divide-y divide-slate-100">
            {data.budgets.map((b) => <BudgetRow key={b.id} b={b} editable={editable} />)}
          </ul>
        )}
      </div>

      <SpendingTrendChart />
    </div>
  );
}

function BudgetRow({ b, editable }: { b: BudgetStatusItem; editable: boolean }) {
  const update = useUpdateBudget();
  const del = useDeleteBudget();
  const { openConfirm } = useModal();
  const { addToast } = useToast();
  const [editing, setEditing] = useState(false);
  const [limit, setLimit] = useState(String(b.monthly_limit));
  const [warn, setWarn] = useState(String(b.warn_pct));

  const save = () =>
    update.mutate({ id: b.id, monthly_limit: Number(limit), warn_pct: Number(warn) }, {
      onSuccess: () => setEditing(false),
      onError: (err) => addToast(errorMessage(err, 'Could not save'), 'error'),
    });

  return (
    <li className="px-5 py-3 flex items-center gap-4">
      <span className="text-[10px] uppercase tracking-wide font-semibold text-slate-400 w-16 shrink-0">{SCOPE_LABEL[b.scope]}</span>
      <div className="flex-1 min-w-0">
        {editing ? (
          <div className="flex items-center gap-2 text-sm">
            <span className="text-slate-700 w-40 truncate">{b.label}</span>
            ₹<input type="number" value={limit} onChange={(e) => setLimit(e.target.value)} className={`${input} w-32 py-1`} />
            warn at<input type="number" value={warn} onChange={(e) => setWarn(e.target.value)} className={`${input} w-20 py-1`} />%
          </div>
        ) : (
          <BudgetMeter b={b} />
        )}
      </div>
      {editable && (
        <div className="flex items-center gap-1 shrink-0">
          {editing ? (
            <>
              <button onClick={save} title="Save" className="p-2 text-green-700 hover:bg-green-50 rounded-lg"><Check className="w-4 h-4" /></button>
              <button onClick={() => setEditing(false)} title="Cancel" className="p-2 text-slate-500 hover:bg-slate-100 rounded-lg"><X className="w-4 h-4" /></button>
            </>
          ) : (
            <>
              <button onClick={() => setEditing(true)} title="Edit" className="p-2 text-slate-500 hover:text-[#1F4E79] hover:bg-[#F2F7FB] rounded-lg"><Pencil className="w-4 h-4" /></button>
              <button title="Delete" className="p-2 text-slate-500 hover:text-red-600 hover:bg-red-50 rounded-lg"
                onClick={() => openConfirm({
                  title: 'Delete budget?', message: `Remove the budget for ${b.label}?`, confirmText: 'Delete', cancelText: 'Cancel',
                  onConfirm: () => del.mutate(b.id),
                })}>
                <Trash2 className="w-4 h-4" />
              </button>
            </>
          )}
        </div>
      )}
    </li>
  );
}
