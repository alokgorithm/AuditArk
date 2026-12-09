import { Link } from 'react-router-dom';
import { AlertOctagon, AlertTriangle, Info } from 'lucide-react';
import type { ReceiptIssue } from '../types';

const STYLE = {
  error: { cls: 'bg-red-50 text-red-700 border-red-200', Icon: AlertOctagon },
  warning: { cls: 'bg-amber-50 text-amber-800 border-amber-200', Icon: AlertTriangle },
  info: { cls: 'bg-slate-50 text-slate-600 border-slate-200', Icon: Info },
} as const;

/** Small icon showing the worst issue on a receipt; the tooltip lists all of them. */
export function IssueIcon({ issues }: { issues?: ReceiptIssue[] | null }) {
  if (!issues?.length) return null;
  const worst = issues.some((i) => i.level === 'error') ? 'error' : issues.some((i) => i.level === 'warning') ? 'warning' : 'info';
  const { Icon } = STYLE[worst];
  const color = worst === 'error' ? 'text-red-600' : worst === 'warning' ? 'text-amber-600' : 'text-slate-400';
  return (
    <span title={issues.map((i) => `• ${i.message}`).join('\n')} className={`inline-flex items-center gap-0.5 ${color}`}>
      <Icon className="w-4 h-4" aria-label={`${issues.length} issue(s)`} />
      {issues.length > 1 && <span className="text-[10px] font-semibold">{issues.length}</span>}
    </span>
  );
}

/** Full list of issues, e.g. at the top of a receipt. */
export default function IssueList({ issues, compact = false }: { issues?: ReceiptIssue[] | null; compact?: boolean }) {
  if (!issues?.length) return null;
  return (
    <ul className={compact ? 'flex flex-wrap gap-1.5' : 'space-y-1.5'}>
      {issues.map((i, k) => {
        const { cls, Icon } = STYLE[i.level];
        return (
          <li key={`${i.code}-${k}`} className={`flex items-start gap-1.5 border rounded-lg ${compact ? 'px-2 py-0.5 text-xs' : 'px-3 py-2 text-sm'} ${cls}`}>
            <Icon className={`${compact ? 'w-3.5 h-3.5' : 'w-4 h-4'} shrink-0 mt-0.5`} />
            <span>
              {i.message}
              {i.related_id && (
                <> <Link to={`/receipts/${i.related_id}`} className="underline font-medium">Open #{i.related_id}</Link></>
              )}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export function ConfidenceTag({ conf, threshold = 0.8 }: { conf: number | undefined; threshold?: number }) {
  if (conf === undefined || conf >= threshold) return null;
  const low = conf < threshold * 0.75;
  return (
    <span title="How sure OCR was about this field. Please check it against the image."
      className={`ml-1.5 text-[10px] font-semibold px-1.5 py-0.5 rounded ${low ? 'bg-red-100 text-red-700' : 'bg-amber-100 text-amber-800'}`}>
      {Math.round(conf * 100)}% sure
    </span>
  );
}
