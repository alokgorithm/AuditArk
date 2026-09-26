import { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { 
  FileStack, 
  Plus, 
  Star, 
  Copy, 
  Trash2, 
  Edit, 
  FileText, 
  FileSpreadsheet, 
  Sparkles, 
  ShieldCheck, 
  Columns,
  Signature
} from 'lucide-react';
import { 
  useTemplates, 
  useDeleteTemplate, 
  useDuplicateTemplate, 
  useSetDefaultTemplate 
} from '../hooks/useTemplates';
import type { ExportTemplate, TableColumnDef, SignatureBlock } from '../types';
import { useModal } from '../components/modal/useModal';
import { useToast } from '../hooks/useToast';

export default function TemplateManager() {
  const navigate = useNavigate();
  const { data: templates = [], isLoading } = useTemplates();
  const deleteTemplate = useDeleteTemplate();
  const duplicateTemplate = useDuplicateTemplate();
  const setDefaultTemplate = useSetDefaultTemplate();
  const { openConfirm } = useModal();
  const { addToast } = useToast();

  const [filterType, setFilterType] = useState<'all' | 'pdf' | 'excel'>('all');

  // Segregate user and system templates
  const { systemTemplates, userTemplates } = useMemo(() => {
    const filtered = templates.filter(t => {
      if (filterType === 'all') return true;
      if (filterType === 'pdf') return t.template_type === 'pdf' || t.template_type === 'both';
      if (filterType === 'excel') return t.template_type === 'excel' || t.template_type === 'both';
      return true;
    });

    return {
      systemTemplates: filtered.filter(t => t.is_system === 1),
      userTemplates: filtered.filter(t => t.is_system === 0)
    };
  }, [templates, filterType]);

  const handleDelete = (template: ExportTemplate) => {
    openConfirm({
      title: 'Delete Template?',
      message: `Are you sure you want to delete "${template.template_name}"? This action cannot be undone.`,
      confirmText: 'Delete',
      cancelText: 'Cancel',
      onConfirm: () => {
        deleteTemplate.mutate(template.id, {
          onSuccess: () => addToast('Template deleted successfully', 'success'),
          onError: () => addToast('Failed to delete template', 'error')
        });
      }
    });
  };

  const handleDuplicate = (template: ExportTemplate) => {
    duplicateTemplate.mutate(template.id, {
      onSuccess: (data) => {
        addToast(`Cloned template: ${data.template_name}`, 'success');
      },
      onError: () => addToast('Failed to duplicate template', 'error')
    });
  };

  const handleSetDefault = (template: ExportTemplate) => {
    setDefaultTemplate.mutate(template.id, {
      onSuccess: () => {
        addToast(`"${template.template_name}" is now the default export template`, 'success');
      },
      onError: () => addToast('Failed to set default template', 'error')
    });
  };

  const getColumnCount = (jsonStr: string) => {
    try {
      const cols = JSON.parse(jsonStr) as TableColumnDef[];
      return cols.length;
    } catch {
      return 0;
    }
  };

  const getSignatureCount = (jsonStr: string) => {
    try {
      const sigs = JSON.parse(jsonStr) as SignatureBlock[];
      return sigs.length;
    } catch {
      return 0;
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col gap-6 p-6 overflow-y-auto">
      {/* Header Panel */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 border-b border-slate-100 pb-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-800 flex items-center gap-2">
            <FileStack className="text-[#1F4E79] w-7 h-7" />
            Template Library
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Design and manage customizable report formats for PDF and Excel exports.
          </p>
        </div>
        <button
          onClick={() => navigate('/templates/new')}
          className="flex items-center gap-2 rounded-lg bg-[#1F4E79] px-4 py-2.5 text-sm font-semibold text-white shadow-md hover:bg-[#163a5c] active:scale-95 transition-all shrink-0"
        >
          <Plus size={18} />
          Create Template
        </button>
      </div>

      {/* Filter Tabs */}
      <div className="flex items-center justify-between bg-slate-50 p-1.5 rounded-xl border border-slate-100 shrink-0">
        <div className="flex gap-2">
          {(['all', 'pdf', 'excel'] as const).map((type) => (
            <button
              key={type}
              onClick={() => setFilterType(type)}
              className={`px-4 py-2 rounded-lg text-xs font-semibold uppercase tracking-wider transition-all ${
                filterType === type
                  ? 'bg-white text-[#1F4E79] shadow-sm font-bold border border-slate-200'
                  : 'text-slate-500 hover:text-slate-800 hover:bg-slate-100/50'
              }`}
            >
              {type === 'all' ? 'All Formats' : type === 'pdf' ? 'PDF Reports' : 'Excel Spreadsheets'}
            </button>
          ))}
        </div>
        <div className="text-xs text-slate-400 font-medium px-2">
          Total Templates: {templates.length}
        </div>
      </div>

      {isLoading ? (
        <div className="flex flex-col items-center justify-center py-20 gap-3 border border-dashed border-slate-200 rounded-2xl bg-slate-50/50">
          <div className="w-10 h-10 border-4 border-t-transparent border-[#1F4E79] rounded-full animate-spin"></div>
          <span className="text-slate-500 text-sm font-medium">Loading templates...</span>
        </div>
      ) : (
        <div className="flex flex-col gap-8 flex-1">
          {/* User Custom Templates */}
          <div>
            <h2 className="text-lg font-bold text-slate-700 mb-4 flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-amber-500" />
              My Templates
              <span className="text-xs font-normal text-slate-400 bg-slate-100 px-2 py-0.5 rounded-full">
                {userTemplates.length}
              </span>
            </h2>

            {userTemplates.length === 0 ? (
              <div className="flex flex-col items-center justify-center p-12 text-center border border-dashed border-slate-200 rounded-2xl bg-white gap-3">
                <FileStack className="w-12 h-12 text-slate-300" />
                <h3 className="text-sm font-bold text-slate-700">No Custom Templates Yet</h3>
                <p className="text-xs text-slate-400 max-w-sm">
                  Create a custom template to define your own columns, logos, signatures, and backgrounds. Or duplicate a system template to get started quickly.
                </p>
                <button
                  onClick={() => navigate('/templates/new')}
                  className="mt-2 text-xs font-bold text-[#1F4E79] hover:underline"
                >
                  Create your first template
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                {userTemplates.map((tpl) => (
                  <TemplateCard
                    key={tpl.id}
                    template={tpl}
                    onDelete={handleDelete}
                    onDuplicate={handleDuplicate}
                    onSetDefault={handleSetDefault}
                    getColumnCount={getColumnCount}
                    getSignatureCount={getSignatureCount}
                    navigate={navigate}
                  />
                ))}
              </div>
            )}
          </div>

          {/* System Default Templates */}
          <div>
            <h2 className="text-lg font-bold text-slate-700 mb-4 flex items-center gap-2">
              <ShieldCheck className="w-5 h-5 text-emerald-600" />
              Built-In Templates
              <span className="text-xs font-normal text-slate-400 bg-slate-100 px-2 py-0.5 rounded-full">
                {systemTemplates.length}
              </span>
            </h2>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
              {systemTemplates.map((tpl) => (
                <TemplateCard
                  key={tpl.id}
                  template={tpl}
                  onDelete={handleDelete}
                  onDuplicate={handleDuplicate}
                  onSetDefault={handleSetDefault}
                  getColumnCount={getColumnCount}
                  getSignatureCount={getSignatureCount}
                  navigate={navigate}
                />
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

interface TemplateCardProps {
  template: ExportTemplate;
  onDelete: (tpl: ExportTemplate) => void;
  onDuplicate: (tpl: ExportTemplate) => void;
  onSetDefault: (tpl: ExportTemplate) => void;
  getColumnCount: (json: string) => number;
  getSignatureCount: (json: string) => number;
  navigate: (path: string) => void;
}

function TemplateCard({
  template,
  onDelete,
  onDuplicate,
  onSetDefault,
  getColumnCount,
  getSignatureCount,
  navigate
}: TemplateCardProps) {
  const colCount = getColumnCount(template.table_columns_json);
  const sigCount = getSignatureCount(template.signatures_json);

  return (
    <div 
      className={`group bg-white rounded-2xl border shadow-sm hover:shadow-md transition-all duration-300 flex flex-col relative overflow-hidden ${
        template.is_default 
          ? 'border-[#1F4E79]/40 ring-1 ring-[#1F4E79]/20' 
          : 'border-slate-200 hover:border-slate-300'
      }`}
    >
      {/* Default Badge Accent line */}
      {template.is_default === 1 && (
        <div className="absolute top-0 left-0 right-0 h-1 bg-[#1F4E79]"></div>
      )}

      {/* Card Body */}
      <div className="p-5 flex-1 flex flex-col">
        {/* Title & Star Default */}
        <div className="flex items-start justify-between gap-2 mb-2">
          <h3 className="font-bold text-slate-800 text-base leading-snug truncate group-hover:text-[#1F4E79] transition-colors" title={template.template_name}>
            {template.template_name}
          </h3>
          <button
            onClick={() => onSetDefault(template)}
            className={`p-1 rounded-lg transition-all ${
              template.is_default === 1
                ? 'text-amber-500 hover:scale-110'
                : 'text-slate-300 hover:text-amber-500 hover:bg-amber-50'
            }`}
            title={template.is_default === 1 ? "Default Template" : "Set as Default Template"}
          >
            <Star size={18} fill={template.is_default === 1 ? 'currentColor' : 'none'} />
          </button>
        </div>

        {/* Badges row */}
        <div className="flex flex-wrap gap-1.5 mb-4">
          {/* Format Badges */}
          {(template.template_type === 'pdf' || template.template_type === 'both') && (
            <span className="flex items-center gap-1 text-[10px] font-bold text-[#b91c1c] bg-red-50 border border-red-100 px-2 py-0.5 rounded-full uppercase tracking-wider">
              <FileText size={10} />
              PDF
            </span>
          )}
          {(template.template_type === 'excel' || template.template_type === 'both') && (
            <span className="flex items-center gap-1 text-[10px] font-bold text-[#15803d] bg-emerald-50 border border-emerald-100 px-2 py-0.5 rounded-full uppercase tracking-wider">
              <FileSpreadsheet size={10} />
              EXCEL
            </span>
          )}

          {/* System Badge */}
          {template.is_system === 1 ? (
            <span className="flex items-center gap-1 text-[10px] font-semibold text-slate-500 bg-slate-100 border border-slate-200 px-2 py-0.5 rounded-full uppercase tracking-wider">
              <ShieldCheck size={10} />
              Built-In
            </span>
          ) : (
            <span className="flex items-center gap-1 text-[10px] font-semibold text-[#1F4E79] bg-[#F2F7FB] border border-[#1f4e79]/10 px-2 py-0.5 rounded-full uppercase tracking-wider">
              <Sparkles size={10} />
              Custom
            </span>
          )}
        </div>

        {/* Stats and theme details */}
        <div className="grid grid-cols-2 gap-4 bg-slate-50/70 p-3 rounded-xl border border-slate-100 mb-4 mt-auto text-xs text-slate-600 font-medium">
          {template.layout === 'voucher' ? (
            <div className="flex items-center gap-2 col-span-2">
              <Signature size={14} className="text-slate-400 shrink-0" />
              <span>Purchase voucher · bill page + certificate page</span>
            </div>
          ) : (
            <>
              <div className="flex items-center gap-2">
                <Columns size={14} className="text-slate-400 shrink-0" />
                <span>{colCount} {colCount === 1 ? 'Column' : 'Columns'}</span>
              </div>
              <div className="flex items-center gap-2">
                <Signature size={14} className="text-slate-400 shrink-0" />
                <span>{sigCount} {sigCount === 1 ? 'Signature' : 'Signatures'}</span>
              </div>
            </>
          )}
          <div className="flex items-center gap-2 col-span-2 border-t border-slate-100 pt-2 mt-1">
            <span className="text-slate-400 shrink-0">Theme styling:</span>
            <div className="flex items-center gap-1.5">
              <span 
                className="w-3.5 h-3.5 rounded-full border border-slate-300 inline-block shadow-sm"
                style={{ backgroundColor: template.primary_color }}
              ></span>
              <span className="text-[10px] text-slate-500 font-semibold">{template.font_family} ({template.font_size}pt)</span>
            </div>
          </div>
        </div>

        {/* Action Panel */}
        <div className="flex items-center justify-between gap-2 border-t border-slate-100 pt-3 mt-1">
          {template.is_system === 1 ? (
            <>
              <button
                onClick={() => onDuplicate(template)}
                className="flex items-center justify-center gap-1.5 flex-1 px-3 py-2 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg text-xs font-bold transition-all active:scale-95 border border-slate-200"
              >
                <Copy size={13} />
                Clone to Customize
              </button>
            </>
          ) : (
            <>
              <button
                onClick={() => navigate(`/templates/${template.id}/edit`)}
                className="flex items-center justify-center gap-1 px-3 py-2 text-[#1F4E79] hover:bg-[#F2F7FB] rounded-lg text-xs font-bold transition-all border border-[#1f4e79]/10"
              >
                <Edit size={13} />
                Edit
              </button>
              
              <button
                onClick={() => onDuplicate(template)}
                className="flex items-center justify-center gap-1 px-3 py-2 text-slate-600 hover:bg-slate-100 rounded-lg text-xs font-bold transition-all border border-slate-200"
              >
                <Copy size={13} />
                Duplicate
              </button>
              
              <button
                onClick={() => onDelete(template)}
                className="flex items-center justify-center gap-1 px-3 py-2 text-red-600 hover:bg-red-50 hover:border-red-200 rounded-lg text-xs font-bold transition-all border border-transparent"
              >
                <Trash2 size={13} />
                Delete
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
