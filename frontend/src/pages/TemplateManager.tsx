import { useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Copy, Download, Edit, FileSpreadsheet, FileStack, FileText, Plus, Search, ShieldCheck,
  Star, Trash2, Upload, X,
} from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import {
  useTemplates,
  useDeleteTemplate,
  useDuplicateTemplate,
  useSetDefaultTemplate,
} from '../hooks/useTemplates';
import { TEMPLATE_CATEGORIES } from '../types';
import type { ExportTemplate, TemplateCategory } from '../types';
import { useModal } from '../components/modal/useModal';
import { useToast } from '../hooks/useToast';
import { API_BASE, apiClient, withToken } from '../api/client';
import { saveBytes } from '../utils/saveFile';
import QueryErrorBanner from '../components/QueryErrorBanner';
import OutputTabs from '../components/OutputTabs';

type CategoryFilter = 'all' | TemplateCategory;

const categoryLabel = (key?: string) =>
  TEMPLATE_CATEGORIES.find(c => c.key === key)?.label ?? 'Statements & Reports';

const thumbnailUrl = (tpl: ExportTemplate, width: number) =>
  withToken(`${API_BASE}/api/templates/${tpl.id}/thumbnail?width=${width}&v=${encodeURIComponent(tpl.updated_at)}`);

export default function TemplateManager() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { data: templates = [], isLoading, isError, error, refetch } = useTemplates();
  const deleteTemplate = useDeleteTemplate();
  const duplicateTemplate = useDuplicateTemplate();
  const setDefaultTemplate = useSetDefaultTemplate();
  const { openConfirm } = useModal();
  const { addToast } = useToast();
  const importInput = useRef<HTMLInputElement>(null);

  const [category, setCategory] = useState<CategoryFilter>('all');
  const [search, setSearch] = useState('');
  const [previewing, setPreviewing] = useState<ExportTemplate | null>(null);

  const matchesSearch = (t: ExportTemplate) =>
    !search.trim() || t.template_name.toLowerCase().includes(search.trim().toLowerCase());

  const counts = useMemo(() => {
    const c: Record<string, number> = { all: templates.length };
    for (const t of templates) c[t.category ?? 'statements'] = (c[t.category ?? 'statements'] ?? 0) + 1;
    return c;
  }, [templates]);

  const visible = templates.filter(t =>
    (category === 'all' || (t.category ?? 'statements') === category) && matchesSearch(t));
  const userTemplates = visible.filter(t => t.is_system === 0);
  const galleryTemplates = visible.filter(t => t.is_system === 1);

  const handleUse = (template: ExportTemplate) => {
    duplicateTemplate.mutate(template.id, {
      onSuccess: (copy) => {
        addToast(`"${copy.template_name}" added to My Templates — customise it here`, 'success');
        navigate(`/templates/${copy.id}/edit`);
      },
      onError: () => addToast('Could not copy the template', 'error'),
    });
  };

  const handleDuplicate = (template: ExportTemplate) => {
    duplicateTemplate.mutate(template.id, {
      onSuccess: (copy) => addToast(`Duplicated as "${copy.template_name}"`, 'success'),
      onError: () => addToast('Failed to duplicate template', 'error'),
    });
  };

  const handleDelete = (template: ExportTemplate) => {
    openConfirm({
      title: 'Delete template?',
      message: `"${template.template_name}" will be deleted. Tip: use Export first to keep a copy as a file.`,
      confirmText: 'Delete',
      cancelText: 'Cancel',
      onConfirm: () => {
        deleteTemplate.mutate(template.id, {
          onSuccess: () => addToast('Template deleted', 'success'),
          onError: () => addToast('Failed to delete template', 'error'),
        });
      },
    });
  };

  const handleSetDefault = (template: ExportTemplate) => {
    setDefaultTemplate.mutate(template.id, {
      onSuccess: () => addToast(`"${template.template_name}" is now the default export template`, 'success'),
      onError: () => addToast('Failed to set default template', 'error'),
    });
  };

  const handleExport = async (template: ExportTemplate) => {
    try {
      const { data } = await apiClient.get(`/api/templates/${template.id}/export`, { responseType: 'arraybuffer' });
      const name = `${template.template_name.replace(/[^\w-]+/g, '_')}.auditark-template`;
      const saved = await saveBytes(new Uint8Array(data as ArrayBuffer), name, 'auditark-template', 'AuditArk template');
      if (saved) addToast(`Template saved to ${saved}`, 'success');
    } catch {
      addToast('Could not export the template', 'error');
    }
  };

  const handleImport = async (file: File | undefined) => {
    if (!file) return;
    const form = new FormData();
    form.append('file', file);
    try {
      const { data } = await apiClient.post<ExportTemplate>('/api/templates/import', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      await queryClient.invalidateQueries({ queryKey: ['templates'] });
      setCategory('all');
      addToast(`Imported "${data.template_name}"`, 'success');
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      addToast(detail || 'Could not import this file', 'error');
    } finally {
      if (importInput.current) importInput.current.value = '';
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col gap-5 p-6 overflow-y-auto">
      <OutputTabs />
      {/* Header */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 border-b border-slate-100 pb-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-800 flex items-center gap-2">
            <FileStack className="text-[#1F4E79] w-7 h-7" />
            Template Library
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Pick a ready-made format from the gallery, then customise your copy — or import one someone shared.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <input ref={importInput} type="file" accept=".auditark-template,.json" className="hidden"
            onChange={e => handleImport(e.target.files?.[0])} />
          <button onClick={() => importInput.current?.click()}
            className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50">
            <Upload size={16} /> Import template
          </button>
          <button onClick={() => navigate('/templates/new')}
            className="flex items-center gap-2 rounded-lg bg-[#1F4E79] px-4 py-2.5 text-sm font-semibold text-white shadow-md hover:bg-[#163a5c]">
            <Plus size={18} /> Create Template
          </button>
        </div>
      </div>

      {/* Category filter + search */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 bg-slate-50 p-1.5 rounded-xl border border-slate-100 shrink-0">
        <div className="flex flex-wrap gap-1.5">
          {([{ key: 'all', label: 'All' }, ...TEMPLATE_CATEGORIES] as { key: CategoryFilter; label: string }[]).map(c => (
            <button key={c.key} onClick={() => setCategory(c.key)}
              className={`px-3.5 py-2 rounded-lg text-xs font-semibold transition-all ${
                category === c.key
                  ? 'bg-white text-[#1F4E79] shadow-sm font-bold border border-slate-200'
                  : 'text-slate-500 hover:text-slate-800 hover:bg-slate-100/60'}`}>
              {c.label}
              <span className="ml-1.5 text-[10px] text-slate-400">{counts[c.key] ?? 0}</span>
            </button>
          ))}
        </div>
        <label className="flex items-center gap-2 bg-white border border-slate-200 rounded-lg px-3 py-1.5 lg:w-64">
          <Search size={14} className="text-slate-400" />
          <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search templates"
            className="w-full text-sm outline-none bg-transparent" />
        </label>
      </div>

      {isLoading ? (
        <div className="flex flex-col items-center justify-center py-20 gap-3 border border-dashed border-slate-200 rounded-2xl bg-slate-50/50">
          <div className="w-10 h-10 border-4 border-t-transparent border-[#1F4E79] rounded-full animate-spin"></div>
          <span className="text-slate-500 text-sm font-medium">Loading templates...</span>
        </div>
      ) : isError ? (
        <QueryErrorBanner
          title="Failed to load templates"
          error={error}
          onRetry={() => void refetch()}
        />
      ) : (
        <div className="flex flex-col gap-8 flex-1">
          {/* My Templates */}
          <section>
            <h2 className="text-lg font-bold text-slate-700 mb-1 flex items-center gap-2">
              <FileStack className="w-5 h-5 text-[#1F4E79]" />
              My Templates
              <span className="text-xs font-normal text-slate-400 bg-slate-100 px-2 py-0.5 rounded-full">{userTemplates.length}</span>
            </h2>
            <p className="text-xs text-slate-400 mb-4">
              Yours to edit. Saved in your data and included in backups — use Export to keep a file copy or share it.
            </p>
            {userTemplates.length === 0 ? (
              <div className="flex flex-col items-center justify-center p-10 text-center border border-dashed border-slate-200 rounded-2xl bg-white gap-2">
                <FileStack className="w-10 h-10 text-slate-300" />
                <h3 className="text-sm font-bold text-slate-700">No templates here yet</h3>
                <p className="text-xs text-slate-400 max-w-sm">
                  Choose "Use this template" on any gallery format below to get your own editable copy.
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
                {userTemplates.map(tpl => (
                  <TemplateCard key={tpl.id} template={tpl} onPreview={setPreviewing}
                    actions={
                      <>
                        <button onClick={() => navigate(`/templates/${tpl.id}/edit`)} className={btn('primary')}><Edit size={13} /> Edit</button>
                        <button onClick={() => handleDuplicate(tpl)} className={btn()} title="Duplicate"><Copy size={13} /></button>
                        <button onClick={() => handleExport(tpl)} className={btn()} title="Export as a file (backup or share)"><Download size={13} /> Export</button>
                        <button onClick={() => handleDelete(tpl)} className={btn('danger')} title="Delete"><Trash2 size={13} /></button>
                      </>
                    }
                    onSetDefault={handleSetDefault} />
                ))}
              </div>
            )}
          </section>

          {/* Gallery */}
          <section>
            <h2 className="text-lg font-bold text-slate-700 mb-1 flex items-center gap-2">
              <ShieldCheck className="w-5 h-5 text-emerald-600" />
              Template Gallery
              <span className="text-xs font-normal text-slate-400 bg-slate-100 px-2 py-0.5 rounded-full">{galleryTemplates.length}</span>
            </h2>
            <p className="text-xs text-slate-400 mb-4">Ready-made formats. "Use this template" makes an editable copy in My Templates.</p>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
              {galleryTemplates.map(tpl => (
                <TemplateCard key={tpl.id} template={tpl} onPreview={setPreviewing}
                  actions={<button onClick={() => handleUse(tpl)} className={`${btn('primary')} flex-1`}><Copy size={13} /> Use this template</button>}
                  onSetDefault={handleSetDefault} />
              ))}
            </div>
          </section>
        </div>
      )}

      {previewing && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-6" onClick={() => setPreviewing(null)}>
          <div className="relative bg-white rounded-xl shadow-2xl max-h-full overflow-auto" onClick={e => e.stopPropagation()}>
            <button onClick={() => setPreviewing(null)} className="absolute top-2 right-2 p-1.5 rounded-full bg-white/90 shadow text-slate-600 hover:text-slate-900" aria-label="Close preview">
              <X size={16} />
            </button>
            <img src={thumbnailUrl(previewing, 760)} alt={`${previewing.template_name} preview`} className="block max-w-[760px] w-full" />
            <div className="px-4 py-2 text-xs text-slate-500 border-t">Preview with sample bills — {previewing.template_name}</div>
          </div>
        </div>
      )}
    </div>
  );
}

const btn = (kind: 'primary' | 'danger' | 'plain' = 'plain') =>
  `flex items-center justify-center gap-1 px-3 py-2 rounded-lg text-xs font-bold transition-all border ${
    kind === 'primary' ? 'text-[#1F4E79] hover:bg-[#F2F7FB] border-[#1f4e79]/15'
      : kind === 'danger' ? 'text-red-600 hover:bg-red-50 border-transparent'
        : 'text-slate-600 hover:bg-slate-100 border-slate-200'}`;

interface TemplateCardProps {
  template: ExportTemplate;
  actions: React.ReactNode;
  onPreview: (tpl: ExportTemplate) => void;
  onSetDefault: (tpl: ExportTemplate) => void;
}

function TemplateCard({ template, actions, onPreview, onSetDefault }: TemplateCardProps) {
  const [thumbFailed, setThumbFailed] = useState(false);
  const isVoucher = template.layout === 'voucher';

  return (
    <div className={`group bg-white rounded-2xl border shadow-sm hover:shadow-md transition-all flex flex-col overflow-hidden ${
      template.is_default ? 'border-[#1F4E79]/40 ring-1 ring-[#1F4E79]/20' : 'border-slate-200 hover:border-slate-300'}`}>
      {/* Thumbnail */}
      <button type="button" onClick={() => onPreview(template)} title="Click to preview"
        className="relative h-44 bg-slate-100 overflow-hidden border-b border-slate-100">
        {thumbFailed ? (
          <div className="h-full flex items-center justify-center text-xs text-slate-400">Preview unavailable</div>
        ) : (
          <img src={thumbnailUrl(template, 360)} alt="" loading="lazy" onError={() => setThumbFailed(true)}
            className="w-full object-cover object-top transition-transform duration-300 group-hover:scale-[1.02]" />
        )}
        <span className="absolute left-2 top-2 text-[10px] font-bold uppercase tracking-wider bg-white/90 text-[#1F4E79] px-2 py-0.5 rounded-full shadow-sm">
          {categoryLabel(template.category)}
        </span>
      </button>

      <div className="p-4 flex-1 flex flex-col gap-3">
        <div className="flex items-start justify-between gap-2">
          <h3 className="font-bold text-slate-800 text-sm leading-snug" title={template.template_name}>{template.template_name}</h3>
          <button onClick={() => onSetDefault(template)}
            className={`p-1 rounded-lg ${template.is_default === 1 ? 'text-amber-500' : 'text-slate-300 hover:text-amber-500 hover:bg-amber-50'}`}
            title={template.is_default === 1 ? 'Default template' : 'Set as default template'}>
            <Star size={16} fill={template.is_default === 1 ? 'currentColor' : 'none'} />
          </button>
        </div>

        <div className="flex flex-wrap gap-1.5">
          <span className="text-[10px] font-semibold text-slate-600 bg-slate-100 border border-slate-200 px-2 py-0.5 rounded-full">
            {isVoucher ? 'Voucher + certificate' : template.layout === 'excel_file' ? 'Your Excel form' : 'Table report'}
          </span>
          {(template.template_type === 'pdf' || template.template_type === 'both') && (
            <span className="flex items-center gap-1 text-[10px] font-bold text-slate-600 bg-white border border-slate-200 px-2 py-0.5 rounded-full">
              <FileText size={10} /> PDF
            </span>
          )}
          {(template.template_type === 'excel' || template.template_type === 'both') && (
            <span className="flex items-center gap-1 text-[10px] font-bold text-slate-600 bg-white border border-slate-200 px-2 py-0.5 rounded-full">
              <FileSpreadsheet size={10} /> Excel
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 border-t border-slate-100 pt-3 mt-auto">{actions}</div>
      </div>
    </div>
  );
}
