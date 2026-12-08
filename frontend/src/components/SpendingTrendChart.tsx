import { useEffect, useMemo, useRef, useState } from 'react';
import { BarChart3, Table2 } from 'lucide-react';
import { useSpendingTrend } from '../hooks/useBudgets';

// Categorical slots 1-6, fixed order (validated: adjacent CVD ΔE >= 11.8, normal-vision >= 20.5).
// Four sit below 3:1 on white, so the chart ships with a table view and a legend.
const SERIES = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17'];
const OTHER = '#9c9c9c';
const GRID = '#e7e7e7';
const TEXT_2 = '#666666';

const inr = (n: number) => '₹' + Math.round(n).toLocaleString('en-IN');
const compact = (n: number) =>
  n >= 1e7 ? `₹${(n / 1e7).toFixed(1)}Cr` : n >= 1e5 ? `₹${(n / 1e5).toFixed(1)}L` : n >= 1e3 ? `₹${(n / 1e3).toFixed(0)}K` : `₹${Math.round(n)}`;
const monthLabel = (ym: string) => {
  const [y, m] = ym.split('-').map(Number);
  return new Date(y, m - 1, 1).toLocaleString('en-IN', { month: 'short' }) + (m === 1 ? ` ${String(y).slice(2)}` : '');
};

function niceMax(v: number) {
  if (v <= 0) return 1000;
  const p = 10 ** Math.floor(Math.log10(v));
  return [1, 2, 2.5, 5, 10].map((k) => k * p).find((k) => k >= v)!;
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(600);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

/** Monthly spending, stacked by hostel or category (top 5 + Other). */
export default function SpendingTrendChart() {
  const [group, setGroup] = useState<'hostel' | 'category' | undefined>('hostel');
  const [months, setMonths] = useState(12);
  const [showTable, setShowTable] = useState(false);
  const { data, isLoading } = useSpendingTrend(months, group);
  const [boxRef, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);

  // Color follows the entity name, not its rank, so it holds while switching ranges.
  const colors = useMemo(() => {
    const map: Record<string, string> = {};
    let i = 0;
    for (const s of data?.series ?? []) map[s.name] = s.name === 'Other' ? OTHER : SERIES[i++ % SERIES.length];
    return map;
  }, [data]);

  const totals = useMemo(
    () => (data?.months ?? []).map((_, i) => (data?.series ?? []).reduce((a, s) => a + (s.values[i] || 0), 0)),
    [data],
  );
  const grand = totals.reduce((a, b) => a + b, 0);

  const H = 240, padL = 52, padR = 8, padT = 12, padB = 28;
  const plotW = Math.max(100, width - padL - padR), plotH = H - padT - padB;
  const n = data?.months.length ?? 0;
  const yMax = niceMax(Math.max(0, ...totals));
  const slot = n ? plotW / n : 0;
  const barW = Math.max(4, Math.min(40, slot * 0.62));
  const y = (v: number) => padT + plotH - (v / yMax) * plotH;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => t * yMax);

  return (
    <div className="bg-white border border-slate-200 rounded-xl p-5">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-800">Monthly spending</h2>
          <p className="text-xs text-slate-500">Last {months} months · {inr(grand)} total</p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <select value={group ?? 'none'} onChange={(e) => setGroup(e.target.value === 'none' ? undefined : (e.target.value as 'hostel' | 'category'))}
            className="border border-slate-200 rounded-md px-2 py-1.5 bg-white" aria-label="Split by">
            <option value="hostel">By hostel</option>
            <option value="category">By category</option>
            <option value="none">Total only</option>
          </select>
          <select value={months} onChange={(e) => setMonths(Number(e.target.value))}
            className="border border-slate-200 rounded-md px-2 py-1.5 bg-white" aria-label="Range">
            <option value={6}>6 months</option>
            <option value={12}>12 months</option>
            <option value={24}>24 months</option>
          </select>
          <button onClick={() => setShowTable((v) => !v)} title={showTable ? 'Show chart' : 'Show table'}
            className="p-1.5 border border-slate-200 rounded-md text-slate-500 hover:text-[#1F4E79]">
            {showTable ? <BarChart3 className="w-4 h-4" /> : <Table2 className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {data && data.series.length > 1 && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 mb-2 text-xs text-slate-600">
          {data.series.map((s) => (
            <span key={s.name} className="flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-sm" style={{ background: colors[s.name] }} />
              {s.name}
            </span>
          ))}
        </div>
      )}

      <div ref={boxRef} className="relative">
        {isLoading || !data ? (
          <div className="h-[240px] flex items-center justify-center text-sm text-slate-400">Loading…</div>
        ) : grand === 0 ? (
          <div className="h-[240px] flex items-center justify-center text-sm text-slate-400">No receipts with dates in this range yet.</div>
        ) : showTable ? (
          <div className="max-h-[260px] overflow-auto">
            <table className="w-full text-xs">
              <thead className="text-slate-500 sticky top-0 bg-white">
                <tr>
                  <th className="text-left py-1.5 pr-3 font-medium">Month</th>
                  {data.series.map((s) => <th key={s.name} className="text-right py-1.5 px-2 font-medium">{s.name}</th>)}
                  <th className="text-right py-1.5 pl-2 font-medium">Total</th>
                </tr>
              </thead>
              <tbody className="text-slate-700 tabular-nums">
                {data.months.map((m, i) => (
                  <tr key={m} className="border-t border-slate-100">
                    <td className="py-1.5 pr-3">{m}</td>
                    {data.series.map((s) => <td key={s.name} className="text-right px-2">{inr(s.values[i] || 0)}</td>)}
                    <td className="text-right pl-2 font-semibold">{inr(totals[i])}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <>
            <svg width={width} height={H} role="img" aria-label="Monthly spending bar chart" onMouseLeave={() => setHover(null)}>
              {ticks.map((t) => (
                <g key={t}>
                  <line x1={padL} x2={padL + plotW} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />
                  <text x={padL - 8} y={y(t)} dy="0.32em" textAnchor="end" fontSize={10} fill={TEXT_2}>{compact(t)}</text>
                </g>
              ))}
              {data.months.map((m, i) => {
                const cx = padL + slot * i + slot / 2;
                let acc = 0;
                const segs = data.series.map((s) => {
                  const v = s.values[i] || 0;
                  const y0 = y(acc), y1 = y(acc + v);
                  acc += v;
                  return { name: s.name, v, y0, y1 };
                }).filter((s) => s.v > 0);
                const topIdx = segs.length - 1;
                return (
                  <g key={m}>
                    {segs.map((s, k) => {
                      // A 2px surface gap above every segment but the top one; only the top end is rounded.
                      const isTop = k === topIdx;
                      const gap = isTop ? 0 : 2;
                      const yTop = s.y1 + gap;
                      const hh = Math.max(0, s.y0 - s.y1 - gap);
                      const r = isTop ? Math.min(4, hh / 2, barW / 2) : 0;
                      const x = cx - barW / 2;
                      return r > 0 ? (
                        <path key={s.name} fill={colors[s.name]} opacity={hover === null || hover === i ? 1 : 0.45}
                          d={`M${x},${yTop + hh} V${yTop + r} Q${x},${yTop} ${x + r},${yTop} H${x + barW - r} Q${x + barW},${yTop} ${x + barW},${yTop + r} V${yTop + hh} Z`} />
                      ) : (
                        <rect key={s.name} x={x} y={yTop} width={barW} height={Math.max(0, hh)} fill={colors[s.name]}
                          opacity={hover === null || hover === i ? 1 : 0.45} />
                      );
                    })}
                    {(n <= 12 || i % 2 === 0) && (
                      <text x={cx} y={H - 10} textAnchor="middle" fontSize={10} fill={TEXT_2}>{monthLabel(m)}</text>
                    )}
                    {/* hit target: the whole column */}
                    <rect x={padL + slot * i} y={padT} width={slot} height={plotH} fill="transparent"
                      onMouseEnter={() => setHover(i)} tabIndex={0} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
                      aria-label={`${m}: ${inr(totals[i])}`} />
                  </g>
                );
              })}
              <line x1={padL} x2={padL + plotW} y1={y(0)} y2={y(0)} stroke="#c8c8c8" strokeWidth={1} />
            </svg>
            {hover !== null && (
              <div className="absolute pointer-events-none bg-white border border-slate-200 shadow-lg rounded-lg px-3 py-2 text-xs z-10 min-w-[150px]"
                style={{
                  left: Math.min(Math.max(0, padL + slot * hover + slot / 2 + 12), width - 170),
                  top: 8,
                }}>
                <div className="text-slate-500 mb-1">{data.months[hover]}</div>
                <div className="font-semibold text-slate-800 mb-1 tabular-nums">{inr(totals[hover])}</div>
                {data.series.length > 1 && [...data.series].reverse().filter((s) => (s.values[hover] || 0) > 0).map((s) => (
                  <div key={s.name} className="flex items-center gap-2 text-slate-600">
                    <span className="w-3 h-0.5 rounded" style={{ background: colors[s.name] }} />
                    <span className="flex-1 truncate">{s.name}</span>
                    <span className="tabular-nums font-medium text-slate-800">{inr(s.values[hover])}</span>
                  </div>
                ))}
                <div className="text-slate-400 mt-1">{data.receipt_counts[hover]} receipts</div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
