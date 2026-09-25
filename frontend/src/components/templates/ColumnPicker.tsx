import { useMemo } from 'react';
import { useAvailableFields } from '../../hooks/useSettings';
import type { TableColumnDef } from '../../types';
import { 
  ArrowUp, 
  ArrowDown, 
  Trash2, 
  AlignLeft,
  AlignCenter,
  AlignRight,
  Eye,
  EyeOff
} from 'lucide-react';

interface ColumnPickerProps {
  columns: TableColumnDef[];
  onChange: (cols: TableColumnDef[]) => void;
}

export default function ColumnPicker({ columns, onChange }: ColumnPickerProps) {
  const { data: availableFields = [], isLoading } = useAvailableFields();

  // Selected field names
  const selectedFieldNames = useMemo(() => new Set(columns.map(c => c.field)), [columns]);

  // Group available fields by category
  const groupedFields = useMemo(() => {
    const groups: Record<string, typeof availableFields> = {};
    availableFields.forEach(f => {
      const cat = f.category || 'General';
      if (!groups[cat]) groups[cat] = [];
      groups[cat].push(f);
    });
    return groups;
  }, [availableFields]);

  const handleToggleColumn = (field: string, label: string) => {
    if (selectedFieldNames.has(field)) {
      onChange(columns.filter(c => c.field !== field));
    } else {
      // Add with sensible defaults
      const isNumeric = field.includes('amount') || field.includes('total') || field.includes('tax') || field.includes('discount');
      const isDate = field.includes('date');
      
      const newCol: TableColumnDef = {
        field,
        label,
        width_pct: 15,
        align: isNumeric ? 'right' : 'left',
        format: isNumeric ? 'currency' : isDate ? 'date' : 'text'
      };
      
      onChange([...columns, newCol]);
    }
  };

  const handleMove = (index: number, direction: 'up' | 'down') => {
    if (direction === 'up' && index === 0) return;
    if (direction === 'down' && index === columns.length - 1) return;

    const newCols = [...columns];
    const swapTarget = direction === 'up' ? index - 1 : index + 1;
    const temp = newCols[index];
    newCols[index] = newCols[swapTarget];
    newCols[swapTarget] = temp;
    onChange(newCols);
  };

  const handleUpdateCol = (index: number, key: keyof TableColumnDef, value: any) => {
    const newCols = [...columns];
    newCols[index] = {
      ...newCols[index],
      [key]: value
    };
    onChange(newCols);
  };

  // Compute total width %
  const totalWidth = useMemo(() => {
    return columns.reduce((sum, col) => sum + (Number(col.width_pct) || 0), 0);
  }, [columns]);

  const handleDistributeWidths = () => {
    if (columns.length === 0) return;
    const equalWidth = Math.floor(100 / columns.length);
    const newCols = columns.map((col, idx) => ({
      ...col,
      // Distribute remainder to first column
      width_pct: equalWidth + (idx === 0 ? 100 - equalWidth * columns.length : 0)
    }));
    onChange(newCols);
  };

  if (isLoading) {
    return (
      <div className="text-center py-6 text-xs text-slate-500 font-medium">
        Loading receipt schema fields...
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      {/* Dynamic Column Selector List */}
      <div className="flex flex-col gap-2">
        <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">
          Available Fields to Export
        </label>
        <p className="text-[11px] text-slate-500 leading-relaxed mb-1">
          Select receipt properties to output. Selected properties will form the columns of the report table.
        </p>

        {Object.entries(groupedFields).map(([category, fields]) => (
          <div key={category} className="border border-slate-100 rounded-xl bg-slate-50/50 p-3 mb-2">
            <h4 className="text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-2">{category}</h4>
            <div className="flex flex-wrap gap-2">
              {fields.map(f => {
                const isSelected = selectedFieldNames.has(f.name);
                return (
                  <button
                    key={f.name}
                    type="button"
                    onClick={() => handleToggleColumn(f.name, f.label)}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all ${
                      isSelected 
                        ? 'bg-[#F2F7FB] text-[#1F4E79] border-[#1f4e79]/30 shadow-sm'
                        : 'bg-white text-slate-600 border-slate-200 hover:border-slate-300'
                    }`}
                  >
                    {isSelected ? <Eye size={12} className="text-[#1F4E79]" /> : <EyeOff size={12} className="text-slate-400" />}
                    {f.label}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {/* Selected Columns Editor & Reorder */}
      <div className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <label className="text-xs font-bold text-slate-700 uppercase tracking-wider">
            Selected Column Configuration
          </label>
          {columns.length > 0 && (
            <button
              type="button"
              onClick={handleDistributeWidths}
              className="text-[10px] font-bold text-[#1F4E79] bg-blue-50 border border-blue-100 hover:bg-blue-100 px-2 py-1 rounded transition-all"
            >
              Distribute Widths (100%)
            </button>
          )}
        </div>

        {columns.length === 0 ? (
          <div className="text-center py-8 border border-dashed border-slate-200 rounded-2xl text-slate-400 text-xs font-medium bg-slate-50/30">
            No columns selected. Please select fields from above.
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {/* Columns list */}
            <div className="flex flex-col gap-2 max-h-[350px] overflow-y-auto pr-1">
              {columns.map((col, index) => (
                <div 
                  key={col.field} 
                  className="flex flex-col gap-3 p-3 bg-white border border-slate-200 rounded-xl hover:border-slate-300 shadow-sm transition-all"
                >
                  {/* Top bar: move buttons & field title */}
                  <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                    <span className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
                      <span className="bg-slate-100 text-slate-500 w-5 h-5 rounded-full flex items-center justify-center text-[10px]">
                        {index + 1}
                      </span>
                      {col.field}
                    </span>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => handleMove(index, 'up')}
                        disabled={index === 0}
                        className="p-1 rounded text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-30 disabled:hover:bg-transparent"
                        title="Move Up"
                      >
                        <ArrowUp size={14} />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleMove(index, 'down')}
                        disabled={index === columns.length - 1}
                        className="p-1 rounded text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-30 disabled:hover:bg-transparent"
                        title="Move Down"
                      >
                        <ArrowDown size={14} />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleColumn(col.field, col.label)}
                        className="p-1 rounded text-red-500 hover:bg-red-50"
                        title="Remove Column"
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </div>

                  {/* Input settings grid */}
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    {/* Header Label */}
                    <div className="flex flex-col gap-1 col-span-2">
                      <label className="text-[10px] font-bold text-slate-400 uppercase">Header Label</label>
                      <input
                        type="text"
                        value={col.label}
                        onChange={(e) => handleUpdateCol(index, 'label', e.target.value)}
                        className="w-full text-xs p-2 rounded-lg border border-slate-200 focus:outline-none focus:border-[#1F4E79] bg-slate-50/30"
                      />
                    </div>

                    {/* Width % */}
                    <div className="flex flex-col gap-1">
                      <label className="text-[10px] font-bold text-slate-400 uppercase">Width (%)</label>
                      <input
                        type="number"
                        min="1"
                        max="100"
                        value={col.width_pct}
                        onChange={(e) => handleUpdateCol(index, 'width_pct', parseInt(e.target.value) || 0)}
                        className="w-full text-xs p-2 rounded-lg border border-slate-200 focus:outline-none focus:border-[#1F4E79] bg-slate-50/30 font-semibold"
                      />
                    </div>

                    {/* Format */}
                    <div className="flex flex-col gap-1">
                      <label className="text-[10px] font-bold text-slate-400 uppercase">Format</label>
                      <select
                        value={col.format}
                        onChange={(e) => handleUpdateCol(index, 'format', e.target.value)}
                        className="w-full text-xs p-2 rounded-lg border border-slate-200 focus:outline-none focus:border-[#1F4E79] bg-slate-50/30"
                      >
                        <option value="text">Text (General)</option>
                        <option value="date">Date</option>
                        <option value="currency">Currency (₹)</option>
                        <option value="number">Number</option>
                      </select>
                    </div>

                    {/* Alignment */}
                    <div className="flex flex-col gap-1 col-span-2 mt-1">
                      <label className="text-[10px] font-bold text-slate-400 uppercase mb-1">Text Alignment</label>
                      <div className="flex gap-2">
                        {(['left', 'center', 'right'] as const).map((align) => (
                          <button
                            key={align}
                            type="button"
                            onClick={() => handleUpdateCol(index, 'align', align)}
                            className={`flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-semibold flex-1 transition-all ${
                              col.align === align
                                ? 'bg-slate-100 text-[#1F4E79] border-slate-300 font-bold'
                                : 'bg-white text-slate-500 border-slate-200 hover:bg-slate-50'
                            }`}
                          >
                            {align === 'left' ? (
                              <>
                                <AlignLeft size={12} />
                                Left
                              </>
                            ) : align === 'center' ? (
                              <>
                                <AlignCenter size={12} />
                                Center
                              </>
                            ) : (
                              <>
                                <AlignRight size={12} />
                                Right
                              </>
                            )}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            {/* Proportional Width Totals Validator Bar */}
            <div className={`mt-3 flex items-center justify-between p-3 rounded-xl border text-xs font-bold transition-all ${
              totalWidth === 100
                ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                : 'bg-red-50 text-red-700 border-red-200 animate-pulse'
            }`}>
              <span>Total Column Width: {totalWidth}%</span>
              <span>
                {totalWidth === 100 
                  ? 'Perfect fit!' 
                  : `Needs adjustment (${totalWidth < 100 ? `+${100 - totalWidth}%` : `-${totalWidth - 100}%`})`}
              </span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
