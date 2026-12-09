import { useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { BadgeCheck, Copy, KeyRound, ShieldAlert, Timer } from 'lucide-react';
import { useActivateLicense, useLicense, useRemoveLicense } from '../hooks/useLicense';
import { useModal } from './modal/useModal';
import { useToast } from '../hooks/useToast';

function errorMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
  return detail || fallback;
}

function formatDate(iso?: string | null): string {
  if (!iso) return '';
  const [y, m, d] = iso.split('-');
  return `${d}-${m}-${y}`;
}

/** Settings → License: current status, the Machine ID, and entering or removing a key. */
export default function LicensePanel() {
  const { data: lic, isLoading } = useLicense();
  const activate = useActivateLicense();
  const remove = useRemoveLicense();
  const { openConfirm } = useModal();
  const { addToast } = useToast();
  const [key, setKey] = useState('');
  const panel = useRef<HTMLDivElement>(null);
  const location = useLocation();

  // The sidebar's "Trial: N days left" link opens Settings#license.
  useEffect(() => {
    if (location.hash === '#license') panel.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [location.hash]);

  const handleActivate = async () => {
    try {
      const s = await activate.mutateAsync(key);
      setKey('');
      addToast(`Licensed to ${s.name}. Thank you!`, 'success');
    } catch (err) {
      addToast(errorMessage(err, 'Could not activate this key'), 'error');
    }
  };

  const handleRemove = () => {
    openConfirm({
      title: 'Remove license?',
      message: 'This PC goes back to trial mode. Keep a copy of your key if you want to use it again.',
      confirmText: 'Remove',
      cancelText: 'Cancel',
      onConfirm: () => remove.mutate(undefined, {
        onError: (err) => addToast(errorMessage(err, 'Could not remove the license'), 'error'),
      }),
    });
  };

  const copyMachineId = () => {
    if (!lic) return;
    navigator.clipboard?.writeText(lic.machine_id)
      .then(() => addToast('Machine ID copied', 'success'))
      .catch(() => {});
  };

  const licensed = lic?.state === 'licensed';
  const tone = !lic ? 'slate' : licensed ? 'emerald' : lic.watermark ? 'red' : 'amber';
  const toneClasses: Record<string, string> = {
    emerald: 'bg-emerald-50 border-emerald-200 text-emerald-800',
    amber: 'bg-amber-50 border-amber-200 text-amber-800',
    red: 'bg-red-50 border-red-200 text-red-800',
    slate: 'bg-slate-50 border-slate-200 text-slate-700',
  };

  return (
    <div ref={panel} className="bg-white border border-slate-200 rounded-xl overflow-hidden scroll-mt-4">
      <div className="px-5 py-4 border-b border-slate-100">
        <h3 className="font-bold text-slate-800 text-sm flex items-center gap-2">
          <KeyRound className="w-4 h-4 text-[#1F4E79]" />
          License
        </h3>
        <p className="text-xs text-slate-500 mt-1">
          Checked on this PC — no internet needed. During the {lic?.trial_days ?? 30}-day trial everything works;
          after it, exports carry a “trial copy” watermark until a license key is entered.
        </p>
      </div>

      <div className="p-5 flex flex-col gap-4">
        {isLoading || !lic ? (
          <div className="text-sm text-slate-400">Checking license…</div>
        ) : (
          <div className={`rounded-xl border p-4 flex items-start gap-3 ${toneClasses[tone]}`}>
            {licensed ? <BadgeCheck className="w-5 h-5 shrink-0 mt-0.5" />
              : lic.watermark ? <ShieldAlert className="w-5 h-5 shrink-0 mt-0.5" />
                : <Timer className="w-5 h-5 shrink-0 mt-0.5" />}
            <div className="text-sm flex-1">
              {licensed && (
                <>
                  <div className="font-bold">Licensed to {lic.name}</div>
                  <div className="text-xs mt-0.5">
                    {lic.plan} plan
                    {lic.expires ? ` · valid until ${formatDate(lic.expires)} (${lic.days_left} days left)` : ' · no expiry'}
                    {lic.machine_locked ? ' · locked to this PC' : ''}
                    {lic.license_id ? ` · ${lic.license_id}` : ''}
                  </div>
                </>
              )}
              {lic.state === 'trial' && (
                <>
                  <div className="font-bold">Free trial — {lic.days_left} day{lic.days_left === 1 ? '' : 's'} left</div>
                  <div className="text-xs mt-0.5">Ends on {formatDate(lic.trial_ends)}. Everything is enabled until then.</div>
                </>
              )}
              {(lic.state === 'trial_expired' || lic.state === 'license_expired') && (
                <div className="font-bold">{lic.state === 'trial_expired' ? 'Trial ended' : `License expired (${lic.name})`}</div>
              )}
              {lic.message && <div className="text-xs mt-1">{lic.message}</div>}
            </div>
            {licensed && (
              <button onClick={handleRemove} disabled={remove.isPending}
                className="text-xs font-semibold text-slate-500 hover:text-red-600 shrink-0">
                Remove
              </button>
            )}
          </div>
        )}

        {lic && (
          <div className="flex flex-col gap-1.5">
            <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Machine ID</label>
            <div className="flex items-center gap-2">
              <code className="px-3 py-2 rounded-lg bg-slate-50 border border-slate-200 text-sm font-semibold text-slate-700 tracking-wider">
                {lic.machine_id}
              </code>
              <button onClick={copyMachineId} title="Copy Machine ID"
                className="p-2 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-50">
                <Copy className="w-4 h-4" />
              </button>
            </div>
            <span className="text-[11px] text-slate-400">Send this with your order if your key should be tied to this PC.</span>
          </div>
        )}

        {!licensed && (
          <div className="flex flex-col gap-2">
            <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">Enter license key</label>
            <textarea
              value={key}
              onChange={(e) => setKey(e.target.value)}
              rows={3}
              spellCheck={false}
              placeholder="AK1.…"
              className="w-full text-xs font-mono p-3 rounded-lg border border-slate-200 focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/20 focus:border-[#1F4E79]"
            />
            <button onClick={handleActivate} disabled={!key.trim() || activate.isPending}
              className="self-start px-4 py-2 text-sm font-medium text-white bg-[#1F4E79] rounded-lg hover:bg-[#173d5f] disabled:opacity-50 flex items-center gap-1.5">
              <BadgeCheck className="w-4 h-4" />
              {activate.isPending ? 'Checking…' : 'Activate'}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
