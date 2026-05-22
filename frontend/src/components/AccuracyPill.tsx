
interface AccuracyPillProps {
  confidence: number | null | undefined;
  className?: string;
}

export default function AccuracyPill({ confidence, className = '' }: AccuracyPillProps) {
  if (confidence === null || confidence === undefined) {
    return (
      <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-slate-50 text-slate-500 border border-slate-200 ${className}`}>
        OCR: N/A
      </span>
    );
  }

  // Convert confidence to percentage
  const pct = Math.round(confidence * 100);

  let badgeClasses = '';
  if (confidence >= 0.85) {
    // High
    badgeClasses = 'bg-emerald-50 text-emerald-700 border-emerald-200';
  } else if (confidence >= 0.60) {
    // Medium
    badgeClasses = 'bg-amber-50 text-amber-700 border-amber-200';
  } else {
    // Low
    badgeClasses = 'bg-rose-50 text-rose-700 border-rose-200';
  }

  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${badgeClasses} ${className}`} title={`OCR Confidence: ${pct}%`}>
      {pct}%
    </span>
  );
}
