import { ArrowDown, ArrowUp, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { useVoucherMeta } from '../../hooks/useTemplates';
import type { VoucherCertificateBlock, VoucherConfig } from '../../types';
import { fillPattern, formatVoucherNo, mergeVoucherConfig } from './voucherUtils';

const SAMPLE_BILLS = [
  { invoice_no: 'PB-B-11699', remarks: 'Mess groceries', category: 'Grocery / Provisions',
    vendor: 'Parkash Brothers', date: '07-02-2026', amount: '3,900', hostel_no: '2', gstin: '06AAWFP0117B1ZJ' },
  { invoice_no: '', remarks: 'Wall Fan for Mess Supervisor Room', category: '',
    vendor: 'Gupta Electricals', date: '04-06-2019', amount: '1,600', hostel_no: '2', gstin: '' },
];

const DATE_FORMATS = [
  { value: '%d-%m-%Y', label: 'DD-MM-YYYY (07-02-2026)' },
  { value: '%d/%m/%Y', label: 'DD/MM/YYYY (07/02/2026)' },
  { value: '%d.%m.%Y', label: 'DD.MM.YYYY (07.02.2026)' },
  { value: '%d-%b-%Y', label: 'DD-Mon-YYYY (07-Feb-2026)' },
];

const inputCls = 'w-full text-sm p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/20 focus:border-[#1F4E79] bg-white';
const labelCls = 'text-xs font-bold text-slate-700 uppercase tracking-wider';
const hintCls = 'text-[10px] text-slate-400';

interface Props {
  value?: string | null;
  onChange: (json: string) => void;
}

export default function VoucherSettings({ value, onChange }: Props) {
  const { data: meta, isLoading } = useVoucherMeta();
  if (isLoading || !meta) {
    return <div className="px-5 pb-5 text-xs text-slate-400">Loading voucher options…</div>;
  }

  const cfg = mergeVoucherConfig(meta.defaults, value);
  const update = (patch: Partial<VoucherConfig>) => onChange(JSON.stringify({ ...cfg, ...patch }));
  const updateNumbering = (patch: Partial<VoucherConfig['numbering']>) =>
    update({ numbering: { ...cfg.numbering, ...patch } });
  const setBlocks = (certificate: VoucherCertificateBlock[]) => update({ certificate });
  const setBlock = (i: number, patch: Partial<VoucherCertificateBlock>) =>
    setBlocks(cfg.certificate.map((b, j) => (j === i ? { ...b, ...patch } : b)));
  const moveBlock = (i: number, dir: -1 | 1) => {
    const next = [...cfg.certificate];
    const j = i + dir;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    setBlocks(next);
  };

  const placeholderChips = (onPick: (tag: string) => void, tags: string[]) => (
    <div className="flex flex-wrap gap-1">
      {tags.map(tag => (
        <button key={tag} type="button" onClick={() => onPick(`{${tag}}`)}
          className="px-2 py-0.5 rounded-md bg-slate-100 text-[10px] font-mono text-slate-600 hover:bg-[#1F4E79] hover:text-white">
          {`{${tag}}`}
        </button>
      ))}
    </div>
  );

  return (
    <div className="px-5 pb-5 pt-1 flex flex-col gap-5">
      {/* Grouping */}
      <div className="flex flex-col gap-1.5">
        <label className={labelCls}>Bills per voucher</label>
        <div className="flex gap-2">
          {([['vendor', 'One voucher per vendor'], ['bill', 'One voucher per bill']] as const).map(([val, text]) => (
            <button key={val} type="button" onClick={() => update({ group_by: val })}
              className={`flex-1 px-3 py-2 rounded-xl border text-xs font-bold transition-all ${
                cfg.group_by === val ? 'bg-slate-100 text-[#1F4E79] border-slate-300' : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'}`}>
              {text}
            </button>
          ))}
        </div>
        <span className={hintCls}>Per vendor: every selected bill from one supplier is a row on one voucher, with one total. You can change this again at export time.</span>
      </div>

      {/* Subtitle */}
      <div className="flex flex-col gap-1.5">
        <label className={labelCls}>Form subtitle</label>
        <input className={inputCls} value={cfg.subtitle} onChange={e => update({ subtitle: e.target.value })} />
      </div>

      {/* Particulars */}
      <div className="flex flex-col gap-1.5">
        <label className={labelCls}>Particulars column</label>
        <div className="flex flex-wrap gap-1.5">
          {meta.particulars_suggestions.map(s => (
            <button key={s.pattern} type="button" onClick={() => update({ particulars: s.pattern })}
              className={`px-2.5 py-1 rounded-full border text-[11px] font-semibold ${
                cfg.particulars === s.pattern ? 'border-[#1F4E79] bg-[#1F4E79] text-white' : 'border-slate-200 text-slate-600 hover:border-[#1F4E79]'}`}>
              {s.label}
            </button>
          ))}
        </div>
        <input className={`${inputCls} font-mono text-xs`} value={cfg.particulars}
          onChange={e => update({ particulars: e.target.value })} />
        {placeholderChips(tag => update({ particulars: `${cfg.particulars}${tag}` }), meta.placeholders)}
        <div className="rounded-lg bg-slate-50 border border-slate-100 p-2 text-[11px] text-slate-600">
          {SAMPLE_BILLS.map(b => (
            <div key={b.vendor}>e.g. <span className="font-semibold">{fillPattern(cfg.particulars, b) || '(empty)'}</span></div>
          ))}
        </div>
        <span className={hintCls}>Wrap optional parts in [ ] — they are left out when a value is missing, e.g. [Bill No. {'{invoice_no}'}]. Tip: type a description in a bill's Remarks during review and use {'{remarks}'}.</span>
      </div>

      {/* Remarks */}
      <div className="flex flex-col gap-1.5">
        <label className={labelCls}>Remarks column</label>
        <input className={`${inputCls} font-mono text-xs`} value={cfg.remarks} placeholder="Leave empty to keep it blank for handwritten notes"
          onChange={e => update({ remarks: e.target.value })} />
        {placeholderChips(tag => update({ remarks: `${cfg.remarks}${tag}` }), meta.placeholders)}
      </div>

      <label className="flex items-center gap-2.5 bg-slate-50 p-3 rounded-xl border border-slate-100 cursor-pointer">
        <input type="checkbox" checked={cfg.show_qty_rate} onChange={e => update({ show_qty_rate: e.target.checked })}
          className="w-4 h-4 rounded border-slate-300 text-[#1F4E79]" />
        <span className="text-xs font-bold text-slate-700">Show Qty. and Rate columns</span>
      </label>

      {/* Dates */}
      <div className="grid grid-cols-2 gap-3">
        <div className="flex flex-col gap-1.5">
          <label className={labelCls}>Date format</label>
          <select className={inputCls} value={cfg.date_format} onChange={e => update({ date_format: e.target.value })}>
            {DATE_FORMATS.map(f => <option key={f.value} value={f.value}>{f.label}</option>)}
          </select>
        </div>
        <div className="flex flex-col gap-1.5">
          <label className={labelCls}>"Dated" field</label>
          <select className={inputCls} value={cfg.dated} onChange={e => update({ dated: e.target.value as VoucherConfig['dated'] })}>
            <option value="export_date">Export date</option>
            <option value="last_bill_date">Last bill's date</option>
            <option value="blank">Leave blank</option>
          </select>
        </div>
      </div>

      {/* Numbering */}
      <div className="flex flex-col gap-2 rounded-xl border border-slate-100 bg-slate-50 p-3">
        <label className="flex items-center gap-2.5 cursor-pointer">
          <input type="checkbox" checked={cfg.numbering.enabled} onChange={e => updateNumbering({ enabled: e.target.checked })}
            className="w-4 h-4 rounded border-slate-300 text-[#1F4E79]" />
          <span className="text-xs font-bold text-slate-700">Auto-number vouchers (Vr. No.)</span>
        </label>
        {cfg.numbering.enabled && (
          <>
            <div className="grid grid-cols-3 gap-2">
              <div className="flex flex-col gap-1">
                <span className={hintCls}>Prefix</span>
                <input className={inputCls} value={cfg.numbering.prefix} placeholder="BB2/2026-27/"
                  onChange={e => updateNumbering({ prefix: e.target.value })} />
              </div>
              <div className="flex flex-col gap-1">
                <span className={hintCls}>Next number</span>
                <input type="number" min={1} className={inputCls} value={cfg.numbering.next}
                  onChange={e => updateNumbering({ next: Math.max(1, parseInt(e.target.value) || 1) })} />
              </div>
              <div className="flex flex-col gap-1">
                <span className={hintCls}>Digits</span>
                <input type="number" min={1} max={8} className={inputCls} value={cfg.numbering.pad}
                  onChange={e => updateNumbering({ pad: Math.min(8, Math.max(1, parseInt(e.target.value) || 1)) })} />
              </div>
            </div>
            <span className="text-[11px] text-slate-600">Next voucher: <span className="font-mono font-bold">{formatVoucherNo(cfg.numbering)}</span></span>
          </>
        )}
      </div>

      {/* Certificate page */}
      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between">
          <label className={labelCls}>Certificate page</label>
          <button type="button" onClick={() => update({ certificate: meta.defaults.certificate, certificate_title: meta.defaults.certificate_title })}
            className="flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-[#1F4E79]">
            <RotateCcw size={12} /> Reset to default
          </button>
        </div>
        <input className={inputCls} value={cfg.certificate_title} onChange={e => update({ certificate_title: e.target.value })} />
        <span className={hintCls}>
          Text can use {meta.text_placeholders.map(t => `{${t}}`).join(', ')} — e.g. "Rs. {'{amount}'}/-" and "{'{amount_words}'}".
        </span>

        {cfg.certificate.map((block, i) => (
          <div key={i} className="rounded-xl border border-slate-200 p-3 flex flex-col gap-2 bg-white">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-bold uppercase text-slate-500">
                {i + 1}. {block.type === 'text' ? 'Text' : 'Signatures'}
              </span>
              <div className="flex items-center gap-1">
                <button type="button" onClick={() => moveBlock(i, -1)} className="p-1 text-slate-400 hover:text-slate-700" title="Move up"><ArrowUp size={13} /></button>
                <button type="button" onClick={() => moveBlock(i, 1)} className="p-1 text-slate-400 hover:text-slate-700" title="Move down"><ArrowDown size={13} /></button>
                <button type="button" onClick={() => setBlocks(cfg.certificate.filter((_, j) => j !== i))}
                  className="p-1 text-slate-400 hover:text-red-600" title="Remove"><Trash2 size={13} /></button>
              </div>
            </div>
            {block.type === 'text' ? (
              <textarea rows={3} className={`${inputCls} text-xs`} value={block.text || ''}
                onChange={e => setBlock(i, { text: e.target.value })} />
            ) : (
              <>
                <div className="grid gap-2" style={{ gridTemplateColumns: `repeat(${Math.max(1, (block.labels || []).length)}, minmax(0, 1fr))` }}>
                  {(block.labels || []).map((label, k) => (
                    <div key={k} className="flex flex-col gap-1">
                      <textarea rows={Math.max(2, label.split('\n').length)} className={`${inputCls} text-xs font-semibold`} value={label}
                        onChange={e => setBlock(i, { labels: (block.labels || []).map((l, m) => (m === k ? e.target.value : l)) })} />
                      <button type="button" className="text-[10px] text-slate-400 hover:text-red-600 self-start"
                        onClick={() => setBlock(i, { labels: (block.labels || []).filter((_, m) => m !== k) })}>remove</button>
                    </div>
                  ))}
                </div>
                <div className="flex items-center gap-3">
                  <button type="button" onClick={() => setBlock(i, { labels: [...(block.labels || []), 'Signature'] })}
                    className="text-[11px] font-semibold text-[#1F4E79]">+ add signature</button>
                  {(block.labels || []).length === 1 && (
                    <select className="text-[11px] border border-slate-200 rounded-md px-1 py-0.5" value={block.align || 'center'}
                      onChange={e => setBlock(i, { align: e.target.value as VoucherCertificateBlock['align'] })}>
                      <option value="left">Left</option>
                      <option value="center">Centre</option>
                      <option value="right">Right</option>
                    </select>
                  )}
                </div>
              </>
            )}
          </div>
        ))}

        <div className="flex gap-2">
          <button type="button" onClick={() => setBlocks([...cfg.certificate, { type: 'text', text: '' }])}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 text-[11px] font-semibold text-slate-600 hover:bg-slate-50">
            <Plus size={12} /> Text
          </button>
          <button type="button" onClick={() => setBlocks([...cfg.certificate, { type: 'signatures', labels: ['Signature'] }])}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 text-[11px] font-semibold text-slate-600 hover:bg-slate-50">
            <Plus size={12} /> Signatures
          </button>
        </div>
      </div>
    </div>
  );
}
