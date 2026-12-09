import { useRef } from 'react';
import { HelpCircle } from 'lucide-react';

interface VariableAutocompleteProps {
  label: string;
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
  rows?: number;
  description?: string;
}

const VARIABLES = [
  { name: '{{batch_name}}', desc: 'Name of the exported batch' },
  { name: '{{total_receipts}}', desc: 'Total number of receipts' },
  { name: '{{total_amount}}', desc: 'Sum of all grand totals' },
  { name: '{{total_tax}}', desc: 'Sum of all tax amounts' },
  { name: '{{current_date}}', desc: 'Today\'s date formatted' },
  { name: '{{institution_name}}', desc: 'Institution name from Settings' },
  { name: '{{hostel_number}}', desc: 'Filtered hostel (if selected)' },
  { name: '{{batch_date_range}}', desc: 'Min and Max date of receipt batch' },
];

export default function VariableAutocomplete({
  label,
  value,
  onChange,
  placeholder = '',
  rows = 3,
  description = '',
}: VariableAutocompleteProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const insertVariable = (varName: string) => {
    const textarea = textareaRef.current;
    if (!textarea) return;

    const startPos = textarea.selectionStart;
    const endPos = textarea.selectionEnd;
    const text = textarea.value;

    const newText = text.substring(0, startPos) + varName + text.substring(endPos);
    onChange(newText);

    // Refocus and place cursor after inserted variable
    setTimeout(() => {
      textarea.focus();
      const cursorOffset = startPos + varName.length;
      textarea.setSelectionRange(cursorOffset, cursorOffset);
    }, 10);
  };

  return (
    <div className="flex flex-col gap-1.5 w-full">
      <div className="flex items-center justify-between">
        <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">{label}</label>
        {description && (
          <div className="group relative cursor-pointer text-slate-400 hover:text-slate-600">
            <HelpCircle size={14} />
            <div className="absolute right-0 bottom-full mb-1.5 w-48 hidden group-hover:block bg-slate-800 text-white text-[10px] p-2 rounded shadow-lg z-50 leading-relaxed font-normal normal-case">
              {description}
            </div>
          </div>
        )}
      </div>

      <textarea
        ref={textareaRef}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        rows={rows}
        className="w-full text-sm p-3 rounded-xl border border-slate-200 focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/20 focus:border-[#1F4E79] bg-white resize-y shadow-sm font-sans"
      />

      {/* Clickable Variable Helper Badges */}
      <div className="mt-1 flex flex-col gap-1 bg-slate-50 p-2 rounded-lg border border-slate-100">
        <div className="text-[10px] text-slate-400 font-semibold uppercase tracking-wider">
          Double-click or click to insert dynamic variables:
        </div>
        <div className="flex flex-wrap gap-1 mt-1">
          {VARIABLES.map((v) => (
            <button
              key={v.name}
              type="button"
              onClick={() => insertVariable(v.name)}
              className="px-2 py-1 text-[10px] font-mono font-semibold text-[#1F4E79] bg-white border border-[#1f4e79]/15 hover:border-[#1f4e79] hover:bg-[#F2F7FB] active:scale-95 transition-all rounded"
              title={v.desc}
            >
              {v.name}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
