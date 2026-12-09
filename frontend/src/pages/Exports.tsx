import { useState } from 'react';
import { Link } from 'react-router-dom';
import { FilterBar } from '../components/FilterBar';
import type { FilterState } from '../components/FilterBar';
import { useReceipts } from '../hooks/useReceipts';
import type { ReceiptQueryParams } from '../hooks/useReceipts';
import { BarChart3, Download, FileStack } from 'lucide-react';
import { formatCurrency } from '../utils/formatters';
import ExportFlowModal from '../components/ExportFlowModal';
import QueryErrorBanner from '../components/QueryErrorBanner';
import AccountingExportPanel from '../components/AccountingExportPanel';
import OutputTabs from '../components/OutputTabs';

/**
 * Exports = turn the bills you pick into a file (PDF, Excel, CSV, voucher,
 * your own Excel form) using a template. Totals by vendor / month / hostel /
 * year live on the Reports page.
 */
export default function Exports() {
  const [filters, setFilters] = useState<FilterState>({});
  const [isExportModalOpen, setIsExportModalOpen] = useState<boolean>(false);

  const { data, isLoading, isError, error, refetch } = useReceipts(filters as ReceiptQueryParams);
  const grandTotal = data?.receipts?.reduce((sum, r) => sum + (r.total || 0), 0) || 0;

  return (
    <div className="p-8 h-full flex flex-col space-y-6 overflow-auto">
      <OutputTabs />
      <div>
        <h1 className="text-2xl font-bold text-primary">Exports</h1>
        <p className="text-sm text-slate-500 mt-1">
          Pick the bills with the filters, then save them as a file using one of your templates.
        </p>
      </div>

      <FilterBar
        filters={filters}
        onChange={setFilters}
        onClear={() => setFilters({})}
      />

      <div className="flex-1 bg-white p-8 rounded-xl shadow-sm border border-slate-200 space-y-6">
        {isLoading ? (
          <div className="py-12 flex justify-center"><div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div></div>
        ) : isError ? (
          <QueryErrorBanner
            title="Failed to load receipts for export"
            error={error}
            onRetry={() => void refetch()}
          />
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <div className="bg-slate-50 border border-slate-200 p-8 rounded-xl text-center">
              <p className="text-sm font-semibold text-slate-500 uppercase tracking-wide">Bills selected</p>
              <p className="text-4xl font-bold text-primary mt-2">{data?.count ?? 0}</p>
            </div>
            <div className="bg-slate-50 border border-slate-200 p-8 rounded-xl text-center">
              <p className="text-sm font-semibold text-slate-500 uppercase tracking-wide">Grand total</p>
              <p className="text-4xl font-bold text-primary mt-2">{formatCurrency(grandTotal)}</p>
            </div>
          </div>
        )}

        <div className="flex flex-col md:flex-row items-start md:items-center justify-between bg-gradient-to-r from-[#F2F7FB] to-white border-2 border-[#1F4E79]/20 p-6 rounded-2xl shadow-sm">
          <div className="flex-1 pr-4 mb-4 md:mb-0">
            <h3 className="font-bold text-slate-800 text-lg">Export these bills</h3>
            <p className="text-xs text-slate-500 mt-1 max-w-xl">
              Choose a template — ledger, GST register, purchase voucher, petty cash book or your own Excel form —
              then save as PDF, Excel or CSV. Your logo, watermark, columns and signatures come from the template.
            </p>
            <Link to="/templates" className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#1F4E79] hover:underline mt-2">
              <FileStack size={13} /> Manage templates
            </Link>
          </div>
          <button
            onClick={() => setIsExportModalOpen(true)}
            disabled={isLoading || data?.count === 0}
            className="flex items-center space-x-2 bg-[#1F4E79] text-white px-6 py-3.5 rounded-xl font-bold hover:bg-[#163b5c] disabled:opacity-50 transition-all shadow-md hover:shadow-lg shrink-0"
          >
            <Download size={18} />
            <span>Export</span>
          </button>
        </div>

        <AccountingExportPanel filters={filters} />

        <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">
          <BarChart3 size={18} className="text-[#1F4E79] shrink-0 mt-0.5" />
          <span>
            Need totals instead of a bill list — per vendor, per month, per hostel or for the whole year?
            Open <Link to="/reports" className="font-semibold text-[#1F4E79] hover:underline">Reports</Link>; each report can be saved as PDF or Excel there.
          </span>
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
