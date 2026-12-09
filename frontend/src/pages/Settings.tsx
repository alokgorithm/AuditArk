import { useState, useEffect, useCallback, useRef } from 'react';
import type { DragEvent } from 'react';
import {
  Settings as SettingsIcon, GripVertical, Check,
  Layers, Eye, EyeOff, Zap, FileText, Building2, Receipt
} from 'lucide-react';
import { useFieldConfig, useAvailableFields, usePresets, useUpdateFieldConfig, useApplyPreset } from '../hooks/useSettings';
import type { FieldConfig } from '../types';
import { useToast } from '../hooks/useToast';
import { useTemplates, useDefaultTemplate, useSetDefaultTemplate } from '../hooks/useTemplates';
import BackupPanel from '../components/BackupPanel';
import LicensePanel from '../components/LicensePanel';
import UsersPanel from '../components/UsersPanel';
import { SecureBackupPanel, ValidationRulesPanel, WatchFolderPanel } from '../components/AutomationPanels';
import MoneyPanel from '../components/MoneyPanel';
import UpdatesPanel from '../updates/UpdatesPanel';

const PRESET_ICONS: Record<string, typeof Zap> = {
  basic_invoice: FileText,
  full_tax_audit: Layers,
  restaurant_receipt: Receipt,
  hostel_ledger: Building2,
};

const CATEGORY_ORDER = ['Core', 'Financial', 'Tax & Legal', 'Banking', 'Reference', 'Contact', 'Meta'];

// Column label map for preview
const COLUMN_LABELS: Record<string, string> = {
  id: 'ID', batch_id: 'Batch', vendor: 'Vendor', normalized_vendor: 'Normalized Vendor',
  date: 'Date', invoice_no: 'Invoice No', amount: 'Amount', tax: 'Tax', total: 'Total',
  category: 'Category', hostel_no: 'Hostel', account_no: 'Account No', ifsc: 'IFSC',
  remarks: 'Remarks', gstin: 'GSTIN', pan: 'PAN', currency: 'Currency',
  payment_method: 'Payment', due_date: 'Due Date', discount: 'Discount',
  po_number: 'PO No', place_of_supply: 'Place of Supply', status: 'Status',
  amount_paid: 'Amount Paid', amount_remaining: 'Amount Remaining', shipping_amount: 'Shipping Amount',
  order_number: 'Order No', waybill_number: 'Waybill No', phone: 'Phone',
  email: 'Email', customer_name: 'Customer Name', billing_address: 'Billing Address',
  shipping_address: 'Shipping Address', items_count: 'Items Count',
};

const FIELD_TO_COLUMN_MAP: Record<string, string> = {
  vendor_name: 'vendor',
  invoice_number: 'invoice_no',
  date: 'date',
  due_date: 'due_date',
  grand_total: 'total',
  sub_total: 'amount',
  total_tax: 'tax',
  discount: 'discount',
  amount_paid: 'amount_paid',
  amount_remaining: 'amount_remaining',
  shipping_amount: 'shipping_amount',
  gstin: 'gstin',
  pan: 'pan',
  place_of_supply: 'place_of_supply',
  account_number: 'account_no',
  ifsc_code: 'ifsc',
  hostel_number: 'hostel_no',
  po_number: 'po_number',
  order_number: 'order_number',
  waybill_number: 'waybill_number',
  phone: 'phone',
  email: 'email',
  customer_name: 'customer_name',
  billing_address: 'billing_address',
  shipping_address: 'shipping_address',
  currency: 'currency',
  payment_method: 'payment_method',
  items_count: 'items_count',
};

type TabKey = 'active_fields' | 'detail_fields' | 'export_columns';

export default function Settings() {
  const { data: fieldConfig, isLoading: configLoading } = useFieldConfig();
  const { data: availableFields, isLoading: fieldsLoading } = useAvailableFields();
  const { data: presets } = usePresets();
  const updateConfig = useUpdateFieldConfig();
  const applyPreset = useApplyPreset();
  const { addToast } = useToast();
  const { data: templates = [] } = useTemplates();
  const { data: defaultTemplate } = useDefaultTemplate();
  const setDefaultTemplateMutation = useSetDefaultTemplate();

  const [localConfig, setLocalConfig] = useState<FieldConfig | null>(null);
  const [activeTab, setActiveTab] = useState<TabKey>('active_fields');
  const dragItem = useRef<number | null>(null);
  const dragOverItem = useRef<number | null>(null);

  useEffect(() => {
    if (fieldConfig && !localConfig) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setLocalConfig({ ...fieldConfig });
    }
  }, [fieldConfig, localConfig]);

  const toggleField = useCallback((tab: TabKey, fieldName: string) => {
    if (!localConfig) return;
    const list = [...localConfig[tab]];
    const idx = list.indexOf(fieldName);
    if (idx >= 0) {
      list.splice(idx, 1);
    } else {
      list.push(fieldName);
    }
    const updated = { ...localConfig, [tab]: list };
    setLocalConfig(updated);
    void updateConfig.mutateAsync(updated).catch(() => {});
  }, [localConfig, updateConfig]);

  const handleDragStart = (idx: number) => {
    dragItem.current = idx;
  };

  const handleDragEnter = (idx: number) => {
    dragOverItem.current = idx;
  };

  const handleDragEnd = () => {
    if (!localConfig || dragItem.current === null || dragOverItem.current === null) return;
    const list = [...localConfig[activeTab]];
    const draggedItem = list[dragItem.current];
    list.splice(dragItem.current, 1);
    list.splice(dragOverItem.current, 0, draggedItem);
    const updated = { ...localConfig, [activeTab]: list };
    setLocalConfig(updated);
    dragItem.current = null;
    dragOverItem.current = null;
    void updateConfig.mutateAsync(updated).catch(() => {});
  };

  const handleApplyPreset = async (presetName: string) => {
    try {
      const result = await applyPreset.mutateAsync(presetName);
      setLocalConfig(result.config);
      addToast(`Applied "${presets?.[presetName]?.name}" preset`, 'success');
    } catch {
      addToast('Failed to apply preset', 'error');
    }
  };

  if (configLoading || fieldsLoading || !localConfig || !availableFields) {
    return (
      <div className="p-6 flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-[#1F4E79]"></div>
      </div>
    );
  }

  // Group available fields by category
  const fieldsByCategory: Record<string, typeof availableFields> = {};
  for (const field of availableFields) {
    if (!fieldsByCategory[field.category]) fieldsByCategory[field.category] = [];
    fieldsByCategory[field.category].push(field);
  }

  const activeList = localConfig[activeTab];

  const TABS: { key: TabKey; label: string; description: string }[] = [
    { key: 'active_fields', label: 'OCR & Browser Fields', description: 'Fields extracted by OCR and displayed in the Receipt Browser table' },
    { key: 'detail_fields', label: 'Detail Fields', description: 'Fields shown in the Receipt Detail edit form' },
    { key: 'export_columns', label: 'Export Columns', description: 'Columns included in Excel and PDF reports' },
  ];

  return (
    <div className="p-6 space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 bg-[#1F4E79] rounded-lg flex items-center justify-center">
            <SettingsIcon className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-slate-800">Field Settings</h1>
            <p className="text-sm text-slate-500">Customize which fields are extracted, displayed, and exported</p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          {updateConfig.isPending || applyPreset.isPending ? (
            <span className="text-sm text-[#1F4E79] font-medium flex items-center gap-2 bg-[#F2F7FB] px-3 py-1.5 rounded-lg border border-[#1F4E79]/10">
              <div className="animate-spin rounded-full h-3.5 w-3.5 border-b-2 border-[#1F4E79]"></div>
              Saving changes...
            </span>
          ) : (
            <span className="text-sm text-emerald-600 font-medium flex items-center gap-1.5 bg-emerald-50 px-3 py-1.5 rounded-lg border border-emerald-200 shadow-sm transition-all duration-300">
              <Check className="w-4 h-4" />
              Settings auto-saved
            </span>
          )}
        </div>
      </div>

      {/* Presets */}
      {presets && (
        <div>
          <h2 className="text-sm font-semibold text-slate-700 mb-3">Quick Presets</h2>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {Object.entries(presets).map(([key, preset]) => {
              const Icon = PRESET_ICONS[key] || Layers;
              return (
                <button key={key} onClick={() => handleApplyPreset(key)}
                  className="p-4 bg-white border border-slate-200 rounded-xl hover:border-[#1F4E79] hover:shadow-md transition-all text-left group">
                  <div className="flex items-center gap-2 mb-2">
                    <div className="w-8 h-8 bg-[#F2F7FB] rounded-lg flex items-center justify-center group-hover:bg-[#1F4E79] transition-colors">
                      <Icon className="w-4 h-4 text-[#1F4E79] group-hover:text-white transition-colors" />
                    </div>
                    <span className="font-semibold text-sm text-slate-800">{preset.name}</span>
                  </div>
                  <p className="text-xs text-slate-500">{preset.description}</p>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Default Template Configuration */}
      <div className="bg-gradient-to-r from-[#F2F7FB] to-white border border-[#1F4E79]/15 rounded-xl p-5 shadow-sm flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="flex-1">
          <h3 className="font-bold text-slate-800 text-sm flex items-center gap-2">
            <span className="w-1.5 h-1.5 rounded-full bg-[#1F4E79]" />
            Default Document Export Template
          </h3>
          <p className="text-xs text-slate-500 mt-1 max-w-xl">
            Choose which visual template format is used by default when generating quick receipts and financial summary exports across the system.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <select
            value={defaultTemplate?.id || ''}
            onChange={async (e) => {
              const val = e.target.value;
              if (val) {
                try {
                  await setDefaultTemplateMutation.mutateAsync(Number(val));
                  addToast('Default export template updated', 'success');
                } catch {
                  addToast('Failed to update default template', 'error');
                }
              }
            }}
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700 focus:border-[#1F4E79] focus:outline-none shadow-sm min-w-[220px]"
          >
            <option value="" disabled>Select default template...</option>
            {templates.map((tpl) => (
              <option key={tpl.id} value={tpl.id}>
                {tpl.template_name} {tpl.is_system ? '(Built-in)' : ''}
              </option>
            ))}
          </select>
          {setDefaultTemplateMutation.isPending && (
            <div className="animate-spin rounded-full h-4 w-4 border-b border-[#1F4E79] ml-1 shrink-0" />
          )}
        </div>
      </div>

      {/* Main Config Area */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left: Tab selector + Field list */}
        <div className="lg:col-span-2 bg-white border border-slate-200 rounded-xl overflow-hidden">
          {/* Tabs */}
          <div className="flex border-b border-slate-200">
            {TABS.map(tab => (
              <button key={tab.key} onClick={() => setActiveTab(tab.key)}
                className={`flex-1 px-4 py-3 text-sm font-medium transition-colors ${
                  activeTab === tab.key
                    ? 'text-[#1F4E79] border-b-2 border-[#1F4E79] bg-[#F2F7FB]/50'
                    : 'text-slate-500 hover:text-slate-700 hover:bg-slate-50'
                }`}>
                {tab.label}
                <span className="ml-2 text-xs bg-slate-100 text-slate-500 px-1.5 py-0.5 rounded-full">
                  {localConfig[tab.key].length}
                </span>
              </button>
            ))}
          </div>

          {/* Tab description */}
          <div className="px-4 py-2 bg-slate-50 border-b border-slate-100">
            <p className="text-xs text-slate-500">{TABS.find(t => t.key === activeTab)?.description}</p>
          </div>

          {/* Active fields (draggable) */}
          {activeList.length > 0 && (
            <div className="p-3 border-b border-slate-100">
              <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2 px-1">
                Active ({activeList.length}) — drag to reorder
              </p>
              <div className="space-y-1">
                {activeList.map((fieldName, idx) => {
                  const fieldMeta = availableFields.find(f => f.name === fieldName || (fieldName !== 'extra_fields' && f.db_column === fieldName));
                  const label = fieldMeta?.label || COLUMN_LABELS[fieldName] || fieldName.replace(/_/g, ' ');
                  return (
                    <div key={fieldName} draggable onDragStart={() => handleDragStart(idx)}
                      onDragEnter={() => handleDragEnter(idx)} onDragEnd={handleDragEnd}
                      onDragOver={(e: DragEvent) => e.preventDefault()}
                      className="flex items-center gap-2 px-3 py-2 bg-[#F2F7FB] rounded-lg cursor-grab active:cursor-grabbing border border-transparent hover:border-[#1F4E79]/20 group">
                      <GripVertical className="w-4 h-4 text-slate-400 group-hover:text-[#1F4E79]" />
                      <Eye className="w-3.5 h-3.5 text-[#1F4E79]" />
                      <span className="text-sm font-medium text-slate-700 flex-1">{label}</span>
                      <button onClick={() => toggleField(activeTab, fieldName)}
                        className="text-xs text-slate-400 hover:text-red-500 px-1.5 py-0.5 rounded hover:bg-red-50">
                        Remove
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Available fields by category */}
          <div className="p-3 max-h-[400px] overflow-y-auto">
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2 px-1">All Available Fields</p>
            {CATEGORY_ORDER.map(category => {
              const fields = fieldsByCategory[category];
              if (!fields) return null;
              return (
                <div key={category} className="mb-4">
                  <p className="text-xs font-semibold text-[#1F4E79] mb-1.5 px-1">{category}</p>
                  <div className="space-y-1">
                    {fields.map(field => {
                      const isExtraField = field.db_column === 'extra_fields';
                      const targetKey = (activeTab === 'active_fields' || isExtraField) ? field.name : field.db_column;
                      const isActive = activeList.includes(targetKey);
                      return (
                        <div key={field.name}
                          className={`flex items-center gap-3 px-3 py-2 rounded-lg transition-colors cursor-pointer ${
                            isActive ? 'bg-[#F2F7FB] border border-[#1F4E79]/20' : 'hover:bg-slate-50 border border-transparent'
                          }`}
                          onClick={() => {
                            toggleField(activeTab, targetKey);
                          }}>
                          <div className={`w-5 h-5 rounded flex items-center justify-center border ${
                            isActive ? 'bg-[#1F4E79] border-[#1F4E79]' : 'border-slate-300'
                          }`}>
                            {isActive && <Check className="w-3 h-3 text-white" />}
                          </div>
                          <div className="flex-1 min-w-0">
                            <p className="text-sm font-medium text-slate-700">{field.label}</p>
                            <p className="text-xs text-slate-400 truncate">{field.description}</p>
                          </div>
                          {isActive ? (
                            <Eye className="w-4 h-4 text-[#1F4E79] flex-shrink-0" />
                          ) : (
                            <EyeOff className="w-4 h-4 text-slate-300 flex-shrink-0" />
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right: Live Preview */}
        <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
          <div className="px-4 py-3 bg-slate-50 border-b border-slate-200">
            <h3 className="text-sm font-semibold text-slate-700">Live Preview</h3>
            <p className="text-xs text-slate-400 mt-0.5">
              {activeTab === 'active_fields' ? 'Receipt Browser table' :
               activeTab === 'export_columns' ? 'Excel Raw Data sheet' :
               'Receipt Detail form'}
            </p>
          </div>

          {activeTab === 'active_fields' || activeTab === 'export_columns' ? (
            /* Table preview */
            <div className="p-3 overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr>
                    {(activeTab === 'export_columns' 
                      ? ['id', 'batch_id', ...localConfig.export_columns.filter(c => c !== 'id' && c !== 'batch_id' && c !== 'status'), 'status']
                      : ['_select', ...localConfig.active_fields.map(f => FIELD_TO_COLUMN_MAP[f] || f), 'status']
                    ).map(col => (
                      <th key={col} className="px-2 py-1.5 bg-[#1F4E79] text-white font-medium text-left whitespace-nowrap first:rounded-tl last:rounded-tr">
                        {col === '_select' ? '✓' : COLUMN_LABELS[col] || col.replace(/_/g, ' ')}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[1, 2, 3].map(i => (
                    <tr key={i} className={i % 2 === 0 ? 'bg-[#F2F7FB]/50' : ''}>
                      {(activeTab === 'export_columns' 
                        ? ['id', 'batch_id', ...localConfig.export_columns.filter(c => c !== 'id' && c !== 'batch_id' && c !== 'status'), 'status']
                        : ['_select', ...localConfig.active_fields.map(f => FIELD_TO_COLUMN_MAP[f] || f), 'status']
                      ).map(col => (
                        <td key={col} className="px-2 py-1.5 text-slate-400 whitespace-nowrap border-b border-slate-100">
                          {col === '_select' ? (
                            <input type="checkbox" disabled className="w-3 h-3 accent-[#1F4E79]" />
                          ) : col === 'status' ? (
                            <span className="px-1.5 py-0.5 bg-emerald-100 text-emerald-700 rounded text-[10px]">reviewed</span>
                          ) : col.includes('amount') || col === 'tax' || col === 'total' || col === 'discount' ? (
                            '₹ ---'
                          ) : (
                            '---'
                          )}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            /* Form preview */
            <div className="p-4 space-y-3">
              {localConfig.detail_fields.map(field => (
                <div key={field}>
                  <label className="text-xs font-medium text-slate-500 block mb-1">
                    {COLUMN_LABELS[field] || field.replace(/_/g, ' ')}
                  </label>
                  <div className="h-8 bg-slate-100 rounded-lg border border-slate-200"></div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <MoneyPanel />

      <ValidationRulesPanel />

      <WatchFolderPanel />

      <UsersPanel />

      <LicensePanel />

      <UpdatesPanel />

      <BackupPanel />

      <SecureBackupPanel />
    </div>
  );
}
