import { useState, useEffect, useMemo } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useReceipts, useBulkDelete } from '../hooks/useReceipts';
import type { ReceiptQueryParams } from '../hooks/useReceipts';
import { FilterBar } from '../components/FilterBar';
import type { FilterState } from '../components/FilterBar';
import { ImageStrip } from '../components/ImageStrip';
import { DataTable } from '../components/DataTable';
import { formatCurrency, formatDate } from '../utils/formatters';
import type { Receipt } from '../types';
import { FileSpreadsheet, FileText, Trash2, ArrowLeft, Download } from 'lucide-react';
import { apiClient } from '../api/client';
import { useModal } from '../components/modal/useModal';
import { useFieldConfig } from '../hooks/useSettings';
import AccuracyPill from '../components/AccuracyPill';
import ExportFlowModal from '../components/ExportFlowModal';


const COLUMN_META: Record<string, { header: string; sortable?: boolean; render?: (r: Receipt) => React.ReactNode }> = {
  date: { header: 'Date', sortable: true, render: (r) => formatDate(r.date) },
  vendor: { 
    header: 'Vendor', 
    sortable: true, 
    render: (r) => (
      <div className="flex items-center gap-2">
        <span className="font-medium text-slate-800">{r.vendor || 'Unknown'}</span>
      </div>
    )
  },
  invoice_no: { header: 'Invoice No', sortable: true },
  hostel_no: { header: 'Hostel No.', sortable: true },
  amount: { header: 'Amount', sortable: true, render: (r) => formatCurrency(r.amount) },
  tax: { header: 'Tax', sortable: true, render: (r) => formatCurrency(r.tax) },
  total: { header: 'Total', sortable: true, render: (r) => <span className="font-semibold text-slate-900">{formatCurrency(r.total)}</span> },
  category: { header: 'Category', sortable: true },
  status: { header: 'Status', sortable: true, render: (r) => (
    <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
      r.status === 'reviewed' ? 'bg-emerald-100 text-emerald-700' :
      r.status === 'locked' ? 'bg-purple-100 text-purple-700' :
      r.status === 'processing' ? 'bg-blue-100 text-blue-700' :
      r.status === 'pending' ? 'bg-slate-100 text-slate-600' :
      'bg-amber-100 text-amber-700'
    }`}>{r.status}</span>
  )},
  confidence: { header: 'Accuracy', sortable: true, render: (r) => <AccuracyPill confidence={r.confidence} /> },
  account_no: { header: 'Account No', sortable: true },
  ifsc: { header: 'IFSC', sortable: true },
  remarks: { header: 'Remarks', sortable: false },
  gstin: { header: 'GSTIN', sortable: true },
  pan: { header: 'PAN', sortable: true },
  currency: { header: 'Currency', sortable: true },
  payment_method: { header: 'Payment', sortable: true },
  due_date: { header: 'Due Date', sortable: true, render: (r) => formatDate(r.due_date ?? null) },
  discount: { header: 'Discount', sortable: true, render: (r) => formatCurrency(r.discount ?? null) },
  po_number: { header: 'PO No', sortable: true },
  place_of_supply: { header: 'Place of Supply', sortable: true },
  amount_paid: { header: 'Amount Paid', sortable: true, render: (r) => formatCurrency(r.amount_paid ? Number(r.amount_paid) : null) },
  amount_remaining: { header: 'Amount Remaining', sortable: true, render: (r) => formatCurrency(r.amount_remaining ? Number(r.amount_remaining) : null) },
  shipping_amount: { header: 'Shipping Amount', sortable: true, render: (r) => formatCurrency(r.shipping_amount ? Number(r.shipping_amount) : null) },
  order_number: { header: 'Order No', sortable: true },
  waybill_number: { header: 'Waybill No', sortable: true },
  phone: { header: 'Phone', sortable: true },
  email: { header: 'Email', sortable: true },
  customer_name: { header: 'Customer Name', sortable: true },
  billing_address: { header: 'Billing Address', sortable: true },
  shipping_address: { header: 'Shipping Address', sortable: true },
  items_count: { header: 'Items Count', sortable: true },
};

const DEFAULT_TABLE_COLUMNS = ['date', 'vendor', 'invoice_no', 'hostel_no', 'amount', 'tax', 'total', 'category', 'status', 'confidence'];

export default function ReceiptBrowser() {
  const [searchParams] = useSearchParams();
  const batchIdParam = searchParams.get('batch_id');
  const [filters, setFilters] = useState<FilterState>(() =>
    batchIdParam ? { batch_id: Number(batchIdParam) } : {}
  );
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [isExportModalOpen, setIsExportModalOpen] = useState(false);
  const { data, isLoading } = useReceipts(filters as ReceiptQueryParams);
  const bulkDelete = useBulkDelete();
  const navigate = useNavigate();
  const { openConfirm } = useModal();
  const { data: fieldConfig } = useFieldConfig();

  // Sync filters when URL batch_id changes
  useEffect(() => {
    if (batchIdParam) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setFilters(prev => ({ ...prev, batch_id: Number(batchIdParam) }));
    }
  }, [batchIdParam]);

  const toggleSelect = (id: number) => {
    setSelected(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const toggleAll = () => {
    if (!data?.receipts) return;
    if (selected.size === data.receipts.length) {
      setSelected(new Set());
    } else {
      setSelected(new Set(data.receipts.map(r => r.id)));
    }
  };

  const handleBulkDelete = () => {
    if (selected.size === 0) return;
    openConfirm({
      title: 'Delete receipts',
      message: `Delete ${selected.size} receipt(s)? This cannot be undone.`,
      confirmText: 'Delete',
      cancelText: 'Cancel',
      onConfirm: () => {
        bulkDelete.mutate([...selected], {
          onSuccess: () => setSelected(new Set()),
        });
      },
    });
  };

  const handleExport = async (type: 'excel' | 'pdf') => {
    try {
      const endpoint = type === 'excel' ? '/api/export/excel' : '/api/export/pdf';
      const params: Record<string, unknown> = { ...filters };
      if (type === 'pdf') {
        params.report_type = filters.vendor ? 'vendor' : 'monthly';
      }
      
      const response = await apiClient.get(endpoint, { 
        params, 
        responseType: 'blob' 
      });
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `receipts_export.${type === 'excel' ? 'xlsx' : 'pdf'}`);
      document.body.appendChild(link);
      link.click();
      link.parentNode?.removeChild(link);
    } catch {
      openConfirm({
        title: 'Export failed',
        message: `Failed to export ${type}.`,
        confirmText: 'Close',
        cancelText: 'Close',
        onConfirm: () => {},
      });
    }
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

  const tableColumns = useMemo(() => {
    if (!fieldConfig?.active_fields) return DEFAULT_TABLE_COLUMNS;
    
    // Dynamically derive visible table columns from OCR active fields (system settings credentials)
    const cols = fieldConfig.active_fields.map(f => FIELD_TO_COLUMN_MAP[f] || f);
    
    // Always append 'status' at the end of the table if not present
    if (!cols.includes('status')) {
      cols.push('status');
    }
    
    return cols;
  }, [fieldConfig?.active_fields]);


  const columns = useMemo(() => {
    const checkboxCol = {
      key: '_select',
      header: '✓',
      render: (r: Receipt) => (
        <input
          type="checkbox"
          checked={selected.has(r.id)}
          onChange={(e) => { e.stopPropagation(); toggleSelect(r.id); }}
          onClick={(e) => e.stopPropagation()}
          className="w-4 h-4 accent-primary cursor-pointer"
        />
      ),
    };

    const dynamicCols = tableColumns.map(colKey => {
      const meta = COLUMN_META[colKey];
      if (meta) {
        return { key: colKey, header: meta.header, sortable: meta.sortable, render: meta.render };
      }
      // Fallback for unknown columns
      return { key: colKey, header: colKey.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()), sortable: true };
    });

    return [checkboxCol, ...dynamicCols];
  }, [tableColumns, selected]);

  const isBatchView = !!filters.batch_id;
  const receipts = data?.receipts || [];

  return (
    <div className="h-full flex flex-col overflow-hidden">
      {/* Image strip at top when viewing a batch */}
      {isBatchView && receipts.length > 0 && (
        <ImageStrip
          receipts={receipts}
          activeId={undefined}
          onSelect={(id) => navigate(`/receipts/${id}`)}
        />
      )}

      <div className="p-8 flex-1 flex flex-col space-y-6 overflow-auto">
      <div className="flex justify-between items-center">
        <div className="flex items-center gap-3">
          {isBatchView && (
            <button
              onClick={() => navigate('/batches')}
              className="flex items-center gap-1 text-sm text-slate-500 hover:text-primary font-medium transition-colors"
            >
              <ArrowLeft size={16} /> Batches
            </button>
          )}
          <h1 className="text-2xl font-bold text-primary">
            {isBatchView ? `Batch #${filters.batch_id} — Receipts` : 'Receipt Context Engine'}
          </h1>
        </div>
      </div>

      <FilterBar 
        filters={filters} 
        onChange={setFilters} 
        onClear={() => setFilters(batchIdParam ? { batch_id: Number(batchIdParam) } : {})}
      >
        <button 
          onClick={() => setIsExportModalOpen(true)}
          className="flex items-center space-x-2 text-sm bg-[#1F4E79] text-white hover:bg-[#163b5c] px-4 py-2 rounded-lg font-bold transition-all shadow-sm hover:shadow-md hover:scale-[1.02] active:scale-[0.98] border border-transparent"
        >
          <Download size={16} />
          <span>Customized Export</span>
        </button>
        <button 
          onClick={() => handleExport('excel')}
          className="flex items-center space-x-2 text-sm bg-emerald-50 text-emerald-700 hover:bg-emerald-100 px-4 py-2 rounded-lg font-medium transition-colors border border-emerald-200"
        >
          <FileSpreadsheet size={16} />
          <span>Legacy Excel</span>
        </button>
        <button 
          onClick={() => handleExport('pdf')}
          className="flex items-center space-x-2 text-sm bg-red-50 text-red-700 hover:bg-red-100 px-4 py-2 rounded-lg font-medium transition-colors border border-red-200"
        >
          <FileText size={16} />
          <span>Legacy PDF</span>
        </button>
      </FilterBar>

      <div className="flex-1 min-h-0 flex flex-col">
        <div className="flex justify-between items-center mb-4 px-1">
          <div className="flex items-center gap-4">
            <h2 className="font-semibold text-slate-700">
              Showing <span className="text-primary">{data?.count ?? 0}</span> receipts
            </h2>
            {data && data.receipts.length > 0 && (
              <button onClick={toggleAll} className="text-xs text-primary hover:underline font-medium">
                {selected.size === data.receipts.length ? 'Deselect all' : 'Select all'}
              </button>
            )}
          </div>
          {selected.size > 0 && (
            <button
              onClick={handleBulkDelete}
              disabled={bulkDelete.isPending}
              className="flex items-center gap-1.5 text-sm bg-red-50 text-red-700 hover:bg-red-100 px-3 py-1.5 rounded-lg font-medium border border-red-200 transition-colors disabled:opacity-50"
            >
              <Trash2 size={14} />
              Delete {selected.size} selected
            </button>
          )}
        </div>
        <div className="flex-1 overflow-auto rounded-xl">
          <DataTable 
            data={data?.receipts || []} 
            columns={columns} 
            onRowClick={(row) => navigate(`/receipts/${row.id}`)}
            isLoading={isLoading}
          />
        </div>
      </div>
      </div>
      <ExportFlowModal
        isOpen={isExportModalOpen}
        onClose={() => setIsExportModalOpen(false)}
        filters={filters}
      />
    </div>
  );
}
