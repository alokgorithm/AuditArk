import type { BatchCounts } from '../utils/batchCounts';

const SEGMENTS: { key: keyof BatchCounts; label: string; bar: string; pill: string }[] = [
  { key: 'reading', label: 'reading', bar: 'bg-blue-500', pill: 'bg-blue-50 text-blue-700' },
  { key: 'drafts', label: 'drafts to check', bar: 'bg-amber-400', pill: 'bg-amber-50 text-amber-800' },
  { key: 'saved', label: 'saved', bar: 'bg-emerald-600', pill: 'bg-emerald-50 text-emerald-800' },
];

export default function BatchProgress({ counts }: { counts: BatchCounts }) {
  const total = counts.reading + counts.drafts + counts.saved;
  return (
    <div>
      <div className="flex h-2 rounded-full overflow-hidden gap-0.5 bg-slate-100">
        {total > 0 && SEGMENTS.map((s) => counts[s.key] > 0 && (
          <i key={s.key} className={s.bar} style={{ flex: counts[s.key] }} />
        ))}
      </div>
      <div className="flex flex-wrap gap-1.5 mt-2">
        {total === 0
          ? <span className="text-xs text-slate-400">No bills yet</span>
          : SEGMENTS.map((s) => counts[s.key] > 0 && (
            <span key={s.key} className={`text-[11px] font-semibold rounded-full px-2 py-0.5 ${s.pill}`}>
              {counts[s.key]} {s.label}
            </span>
          ))}
      </div>
    </div>
  );
}
