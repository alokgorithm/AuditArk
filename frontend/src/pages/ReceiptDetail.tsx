import { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { useParams, useNavigate, useSearchParams } from 'react-router-dom';
import {
  useReceipt, useReceiptEdits, useUpdateReceipt, useUpdateStatus,
  useReceipts, useDeleteReceipt, useDeleteReceiptImage,
} from '../hooks/useReceipts';
import { ImageStrip } from '../components/ImageStrip';
import {
  ChevronLeft, ChevronRight, Save, ZoomIn, ZoomOut, RotateCcw,
  Clock, Trash2, ImageOff, AlertTriangle, Lock, Unlock, CheckCircle2, BadgeCheck,
} from 'lucide-react';

import { API_BASE, withToken } from '../api/client';
import { useModal } from '../components/modal/useModal';
import { useFieldConfig } from '../hooks/useSettings';
import AccuracyPill from '../components/AccuracyPill';
import IssueList, { ConfidenceTag } from '../components/IssueBadges';
import { confidenceClass } from '../utils/confidence';
import { can, useCurrentUser } from '../hooks/useAuth';
import { useAuditEvents, useReviewQueue, useValidationRules } from '../hooks/useReview';
import { describeAuditEvent as describeEvent } from '../utils/auditEvents';
import { useToast } from '../hooks/useToast';
import { errorMessage } from '../api/client';
import QueryErrorBanner from '../components/QueryErrorBanner';
import { useMarkPaid } from '../hooks/useFinance';
import { formatDate } from '../utils/formatters';

// ───── Inline Editable Field (click-to-edit, no icon) ─────

interface FieldDef {
  key: string;
  label: string;
  type?: string;
  required?: boolean;
}

function InlineField({
  field, value, onChange, isMissing, confidence, threshold, issue, readOnly,
}: {
  field: FieldDef;
  value: string;
  onChange: (val: string) => void;
  isMissing: boolean;
  confidence?: number;
  threshold: number;
  issue?: string;
  readOnly?: boolean;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const highlight = isMissing ? 'bg-amber-50 border border-amber-200' : confidenceClass(confidence, threshold) || (issue ? 'bg-amber-50/60 ring-1 ring-amber-200' : 'hover:bg-slate-50');

  return (
    <div className={`flex items-center gap-2 py-1.5 px-2 rounded my-0.5 ${highlight}`} title={issue}>
      <label className="w-24 shrink-0 text-[11px] font-semibold text-slate-500 uppercase tracking-wider flex items-center gap-1">
        {(isMissing || issue) && <AlertTriangle size={10} className="text-amber-500" />}
        {field.label}
      </label>
      <input
        ref={inputRef}
        type={field.type || 'text'}
        value={value}
        readOnly={readOnly}
        onChange={e => onChange(e.target.value)}
        placeholder={`Enter ${field.label.toLowerCase()}`}
        className={`flex-1 min-w-0 text-sm font-medium bg-transparent border-b border-transparent focus:border-primary outline-none py-0.5 px-1 transition-colors ${
          value ? 'text-slate-800' : 'text-slate-400 italic'
        }`}
      />
      <ConfidenceTag conf={confidence} threshold={threshold} />
    </div>
  );
}

// ───── Zoom/Pan Image Viewer ─────

function ImageViewer({ src }: { src: string | null }) {
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const lastPos = useRef({ x: 0, y: 0 });
  const containerRef = useRef<HTMLDivElement>(null);

  const resetView = () => { setZoom(1); setPan({ x: 0, y: 0 }); };

  const onWheel = useCallback((e: React.WheelEvent) => {
    e.preventDefault();
    // Trackpad pinch sends ctrlKey + small deltaY; mouse wheel sends larger deltaY
    const isPinch = e.ctrlKey;
    const delta = isPinch ? -e.deltaY * 0.01 : (e.deltaY > 0 ? -0.08 : 0.08);
    setZoom(z => Math.max(0.5, Math.min(5, z + delta)));
  }, []);

  const onMouseDown = (e: React.MouseEvent) => {
    if (zoom <= 1) return;
    setDragging(true);
    lastPos.current = { x: e.clientX, y: e.clientY };
  };

  const onMouseMove = (e: React.MouseEvent) => {
    if (!dragging) return;
    setPan(p => ({
      x: p.x + (e.clientX - lastPos.current.x),
      y: p.y + (e.clientY - lastPos.current.y),
    }));
    lastPos.current = { x: e.clientX, y: e.clientY };
  };

  const onMouseUp = () => setDragging(false);

  if (!src) {
    return (
      <div className="w-full h-full flex items-center justify-center bg-slate-100 text-slate-400">
        <div className="text-center">
          <ImageOff size={40} className="mx-auto mb-2 opacity-50" />
          <p className="text-sm font-medium">No image</p>
        </div>
      </div>
    );
  }

  return (
    <div className="relative w-full h-full flex flex-col">
      {/* Zoom controls */}
      <div className="absolute top-2 right-2 z-20 flex gap-1">
        <button onClick={() => setZoom(z => Math.min(5, z + 0.3))} className="bg-white/90 border border-slate-200 p-1.5 rounded shadow-sm hover:bg-slate-50" title="Zoom in">
          <ZoomIn size={14} />
        </button>
        <button onClick={() => setZoom(z => Math.max(0.5, z - 0.3))} className="bg-white/90 border border-slate-200 p-1.5 rounded shadow-sm hover:bg-slate-50" title="Zoom out">
          <ZoomOut size={14} />
        </button>
        <button onClick={resetView} className="bg-white/90 border border-slate-200 p-1.5 rounded shadow-sm hover:bg-slate-50" title="Reset">
          <RotateCcw size={14} />
        </button>
        <span className="bg-white/90 border border-slate-200 px-2 py-1.5 rounded shadow-sm text-[10px] font-bold text-slate-500">
          {Math.round(zoom * 100)}%
        </span>
      </div>

      {/* Image viewport */}
      <div
        ref={containerRef}
        className="flex-1 overflow-hidden bg-slate-100"
        style={{ cursor: zoom > 1 ? (dragging ? 'grabbing' : 'grab') : 'default' }}
        onWheel={onWheel}
        onMouseDown={onMouseDown}
        onMouseMove={onMouseMove}
        onMouseUp={onMouseUp}
        onMouseLeave={onMouseUp}
      >
        <div
          className="w-full h-full flex items-center justify-center"
          style={{
            transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
            transformOrigin: 'center',
            transition: dragging ? 'none' : 'transform 0.1s',
          }}
        >
          <img
            src={withToken(`${API_BASE}/data/${src}`)}
            alt="Receipt"
            className="max-w-full max-h-full object-contain select-none"
            draggable={false}
            onError={e => { (e.target as HTMLImageElement).style.display = 'none'; }}
          />
        </div>
      </div>
    </div>
  );
}

// ───── Main ReceiptDetail Page ─────

const DEFAULT_FIELDS: FieldDef[] = [
  { key: 'vendor', label: 'Vendor', required: true },
  { key: 'date', label: 'Date', type: 'date' },
  { key: 'invoice_no', label: 'Invoice No' },
  { key: 'hostel_no', label: 'Hostel', type: 'number' },
  { key: 'amount', label: 'Amount', type: 'number', required: true },
  { key: 'tax', label: 'Tax', type: 'number' },
  { key: 'total', label: 'Total', type: 'number', required: true },
  { key: 'category', label: 'Category' },
  { key: 'account_no', label: 'Account No' },
  { key: 'ifsc', label: 'IFSC' },
  { key: 'remarks', label: 'Remarks' },
];

const FIELD_META: Record<string, { label: string; type?: string; required?: boolean }> = {
  vendor: { label: 'Vendor', required: true },
  date: { label: 'Date', type: 'date' },
  invoice_no: { label: 'Invoice No' },
  hostel_no: { label: 'Hostel', type: 'number' },
  amount: { label: 'Amount', type: 'number', required: true },
  tax: { label: 'Tax', type: 'number' },
  total: { label: 'Total', type: 'number', required: true },
  category: { label: 'Category' },
  account_no: { label: 'Account No' },
  ifsc: { label: 'IFSC' },
  remarks: { label: 'Remarks' },
  gstin: { label: 'GSTIN' },
  pan: { label: 'PAN' },
  currency: { label: 'Currency' },
  payment_method: { label: 'Payment Method' },
  due_date: { label: 'Due Date', type: 'date' },
  discount: { label: 'Discount', type: 'number' },
  po_number: { label: 'PO Number' },
  place_of_supply: { label: 'Place of Supply' },
  amount_paid: { label: 'Amount Paid', type: 'number' },
  amount_remaining: { label: 'Amount Remaining', type: 'number' },
  shipping_amount: { label: 'Shipping Amount', type: 'number' },
  order_number: { label: 'Order Number' },
  waybill_number: { label: 'Waybill Number' },
  phone: { label: 'Phone' },
  email: { label: 'Email' },
  customer_name: { label: 'Customer Name' },
  billing_address: { label: 'Billing Address' },
  shipping_address: { label: 'Shipping Address' },
  items_count: { label: 'Items Count', type: 'number' },
};

export default function ReceiptDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const receiptId = id ? parseInt(id) : undefined;

  const { data: receipt, isLoading, isError, error, refetch } = useReceipt(receiptId);
  const { data: edits } = useReceiptEdits(receiptId);
  const updateReceipt = useUpdateReceipt();
  const updateStatus = useUpdateStatus();
  const deleteReceipt = useDeleteReceipt();
  const deleteImage = useDeleteReceiptImage();
  const { openConfirm } = useModal();
  const { role } = useCurrentUser();
  const { addToast } = useToast();
  const markPaid = useMarkPaid();
  const { data: rules } = useValidationRules();
  const threshold = rules?.low_confidence ?? 0.8;
  const { data: history } = useAuditEvents({ entity: 'receipt', entity_id: receiptId, limit: 100 }, !!receiptId && can.audit(role));

  // Dynamic fields from settings
  const { data: fieldConfig } = useFieldConfig();
  const FIELDS: FieldDef[] = useMemo(() => {
    return fieldConfig?.detail_fields
      ? fieldConfig.detail_fields.map(key => {
          const meta = FIELD_META[key];
          return meta
            ? { key, label: meta.label, type: meta.type, required: meta.required }
            : { key, label: key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()) };
        })
      : DEFAULT_FIELDS;
  }, [fieldConfig]);

  // Fetch batch receipts for image strip + navigation
  const batchId = receipt?.batch_id;
  const { data: batchData } = useReceipts(batchId ? { batch_id: batchId } : {});
  const batchReceipts = batchData?.receipts || [];

  // Local form state
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [showAudit, setShowAudit] = useState(false);
  const [dirty, setDirty] = useState(false);

  // Sync form from receipt data
  useEffect(() => {
    if (!receipt) return;
    const vals: Record<string, string> = {};
    FIELDS.forEach(f => {
      const v = (receipt as unknown as Record<string, unknown>)[f.key];
      vals[f.key] = v != null ? String(v) : '';
    });
    setFormValues(vals);
    setDirty(false);
  }, [receipt, FIELDS]);

  // Navigation: through the batch, or — opened from Inbox → Needs review —
  // through the review list in its priority order.
  const [searchParams] = useSearchParams();
  const fromReview = searchParams.get('from') === 'review';
  const { data: reviewData } = useReviewQueue();
  const navIds = fromReview ? (reviewData?.receipts ?? []).map(r => r.id) : batchReceipts.map(r => r.id);
  const currentIdx = navIds.indexOf(receiptId ?? -1);
  const prevId = currentIdx > 0 ? navIds[currentIdx - 1] : null;
  // A reviewed bill leaves the review list; carry on from its first entry.
  const nextId = currentIdx >= 0
    ? (currentIdx < navIds.length - 1 ? navIds[currentIdx + 1] : null)
    : (fromReview ? navIds.find(i => i !== receiptId) ?? null : null);

  const goTo = useCallback((rid: number) => navigate(`/receipts/${rid}${fromReview ? '?from=review' : ''}`, { replace: true }),
    [navigate, fromReview]);

  const handleFieldChange = useCallback((key: string, val: string) => {
    setFormValues(prev => ({ ...prev, [key]: val }));
    setDirty(true);
  }, []);

  const buildUpdates = useCallback(() => {
    if (!receipt) return {};
    const updates: Record<string, unknown> = {};
    FIELDS.forEach(f => {
      const newVal = formValues[f.key] ?? '';
      const oldVal = (receipt as unknown as Record<string, unknown>)[f.key];
      const oldStr = oldVal != null ? String(oldVal) : '';
      if (newVal !== oldStr) {
        if (f.type === 'number') {
          updates[f.key] = newVal ? parseFloat(newVal) : null;
        } else {
          updates[f.key] = newVal || null;
        }
      }
    });
    return updates;
  }, [receipt, FIELDS, formValues]);

  const handleSave = useCallback(() => {
    if (!receiptId) return;
    const updates = buildUpdates();
    if (Object.keys(updates).length === 0 && receipt?.status === 'reviewed') return;

    const doStatusUpdate = () => {
      // Saving counts as reviewing, for roles allowed to review.
      if (receipt?.status !== 'reviewed' && receipt?.status !== 'locked' && can.review(role)) {
        updateStatus.mutate({ id: receiptId, status: 'reviewed' });
      }
    };

    if (Object.keys(updates).length > 0) {
      updateReceipt.mutate(
        { id: receiptId, updates: updates as Partial<import('../types').Receipt> },
        {
          onSuccess: doStatusUpdate,
          onError: (err) => addToast(errorMessage(err, 'Could not save'), 'error'),
        },
      );
    } else {
      doStatusUpdate();
    }
    setDirty(false);
  }, [receiptId, buildUpdates, receipt?.status, updateStatus, updateReceipt, role, addToast]);

  const handleSaveAndNext = useCallback(() => {
    handleSave();
    if (nextId) setTimeout(() => goTo(nextId), 150);
    else if (fromReview) setTimeout(() => navigate('/inbox?tab=review'), 150);
  }, [handleSave, nextId, goTo, fromReview, navigate]);

  // Keyboard nav
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      // Work from inside a field too: same keys as the drafts screen.
      if (e.ctrlKey && e.key === 'Enter') { e.preventDefault(); handleSaveAndNext(); return; }
      if (e.ctrlKey && e.key === 's') { e.preventDefault(); handleSave(); return; }
      if ((e.target as HTMLElement).tagName === 'INPUT') return;
      if (e.key === 'ArrowLeft' && prevId) goTo(prevId);
      if (e.key === 'ArrowRight' && nextId) goTo(nextId);
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [prevId, nextId, goTo, handleSave, handleSaveAndNext]);

  const handleDelete = () => {
    if (!receiptId) return;
    openConfirm({
      title: 'Delete receipt',
      message: 'Delete this receipt and all its data? This cannot be undone.',
      confirmText: 'Delete',
      cancelText: 'Cancel',
      onConfirm: () => {
        deleteReceipt.mutate(receiptId, {
          onSuccess: () => {
            if (nextId) goTo(nextId);
            else if (prevId) goTo(prevId);
            else navigate('/receipts');
          },
        });
      },
    });
  };

  const handleDeleteImage = () => {
    if (!receiptId) return;
    openConfirm({
      title: 'Remove image',
      message: 'Remove image from this receipt? Data will be kept.',
      confirmText: 'Remove',
      cancelText: 'Cancel',
      onConfirm: () => deleteImage.mutate(receiptId),
    });
  };

  if (isLoading) return (
    <div className="flex-1 flex justify-center items-center">
      <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-primary"></div>
    </div>
  );
  if (isError) return (
    <div className="p-8">
      <QueryErrorBanner
        title="Failed to load receipt"
        error={error}
        onRetry={() => void refetch()}
      />
    </div>
  );
  if (!receipt) return <div className="p-8 text-center text-red-500">Receipt not found</div>;

  const missingFields = FIELDS.filter(f => f.required && !formValues[f.key]);
  const locked = receipt.status === 'locked';
  const readOnly = locked || !can.edit(role);
  const issueByField: Record<string, string> = {};
  for (const i of receipt.issues ?? []) {
    if (i.field && i.level !== 'info') issueByField[i.field] = i.message;
  }
  const setStatusTo = (status: string) => {
    if (!receiptId) return;
    if (dirty && status === 'locked') {
      addToast('Save your changes before locking', 'warning');
      return;
    }
    updateStatus.mutate({ id: receiptId, status }, {
      onError: (err) => addToast(errorMessage(err, 'Could not change status'), 'error'),
    });
  };

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* Image strip */}
      <ImageStrip
        receipts={batchReceipts}
        activeId={receiptId}
        onSelect={goTo}
      />

      {/* Top nav bar */}
      <div className="flex items-center justify-between px-4 py-2 bg-white border-b border-slate-200 shrink-0">
        <div className="flex items-center gap-2">
          <button onClick={() => prevId && goTo(prevId)} disabled={!prevId}
            className="flex items-center gap-1 px-3 py-1.5 text-sm font-medium rounded-lg border border-slate-200 hover:bg-slate-50 disabled:opacity-30 disabled:cursor-not-allowed">
            <ChevronLeft size={16} /> Prev
          </button>
          <button onClick={() => nextId && goTo(nextId)} disabled={!nextId}
            className="flex items-center gap-1 px-3 py-1.5 text-sm font-medium rounded-lg border border-slate-200 hover:bg-slate-50 disabled:opacity-30 disabled:cursor-not-allowed">
            Next <ChevronRight size={16} />
          </button>
          <span className="text-sm text-slate-500 ml-2">
            Receipt <strong>#{receipt.id}</strong>
            {fromReview
              ? <> · <span className="text-amber-700 font-medium">{navIds.length} left to review</span></>
              : batchReceipts.length > 0 && <> ({currentIdx + 1}/{batchReceipts.length})</>}
          </span>
          {receipt.status && (
            <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ml-2 ${
              receipt.status === 'reviewed' ? 'bg-emerald-100 text-emerald-700' :
              receipt.status === 'locked' ? 'bg-purple-100 text-purple-700' :
              receipt.status === 'extracted' ? 'bg-amber-100 text-amber-700' :
              'bg-slate-100 text-slate-600'
            }`}>
              {receipt.status}
            </span>
          )}
          <AccuracyPill confidence={receipt.confidence} className="ml-2" />
          {receipt.currency && receipt.currency.toUpperCase() !== 'INR' && (
            <span title="Amounts on this bill are in this currency, not rupees"
              className="text-[10px] font-bold px-2 py-0.5 rounded-full ml-1 bg-sky-100 text-sky-800">
              {receipt.currency.toUpperCase()}
            </span>
          )}

          {missingFields.length > 0 && (
            <span className="text-[10px] font-bold text-amber-600 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-full ml-1">
              {missingFields.length} missing
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {(receipt.due_date || receipt.paid_at) && (
            receipt.paid_at ? (
              <button onClick={() => markPaid.mutate({ id: receipt.id, paid: false })} disabled={!can.edit(role)}
                title="Paid — click to mark unpaid again"
                className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold rounded-lg bg-emerald-50 text-emerald-800 border border-emerald-200 hover:bg-emerald-100 disabled:cursor-default">
                <BadgeCheck size={12} />Paid {formatDate(receipt.paid_at)}
              </button>
            ) : can.edit(role) && (
              <button onClick={() => markPaid.mutate({ id: receipt.id, paid: true }, {
                onSuccess: () => addToast('Marked paid', 'success'),
              })} title={`Due ${formatDate(receipt.due_date)} — mark it paid to take it off Payables`}
                className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50">
                <BadgeCheck size={12} />Mark paid
              </button>
            )
          )}
          {receipt.status !== 'locked' && receipt.status !== 'reviewed' && can.review(role) && (
            <button onClick={() => setStatusTo('reviewed')}
              className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50">
              <CheckCircle2 size={12} />Mark reviewed
            </button>
          )}
          {can.lock(role) && (
            receipt.status === 'locked' ? (
              <button onClick={() => setStatusTo('reviewed')} title="Unlock so it can be edited again"
                className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-purple-200 text-purple-700 hover:bg-purple-50">
                <Unlock size={12} />Unlock
              </button>
            ) : (
              <button onClick={() => setStatusTo('locked')} title="Lock: no further edits or deletion"
                className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50">
                <Lock size={12} />Lock
              </button>
            )
          )}
          {!locked && can.edit(role) && (
            <button onClick={handleDeleteImage} className="p-1.5 text-slate-400 hover:text-red-500 rounded" title="Remove image">
              <ImageOff size={16} />
            </button>
          )}
          {!locked && can.delete(role) && (
            <button onClick={handleDelete} className="p-1.5 text-slate-400 hover:text-red-500 rounded" title="Delete receipt">
              <Trash2 size={16} />
            </button>
          )}
          <button
            onClick={() => setShowAudit(!showAudit)}
            className={`flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-lg border transition-colors ${
              showAudit ? 'bg-primary text-white border-primary' : 'border-slate-200 text-slate-600 hover:bg-slate-50'
            }`}
          >
            <Clock size={12} />
            History ({history ? history.length : edits?.length || 0})
          </button>
        </div>
      </div>

      {/* Main content: image + form */}
      <div className="flex-1 flex overflow-hidden">
        {/* Image viewer (60%) */}
        <div className="w-3/5 border-r border-slate-200">
          <ImageViewer src={receipt.image_path} />
        </div>

        {/* Fields panel (40%) */}
        <div className="w-2/5 flex flex-col overflow-hidden bg-white">
          {/* Fields */}
          <div className="flex-1 overflow-y-auto px-4 py-3">
            {locked && (
              <div className="mb-3 flex items-center gap-2 rounded-lg border border-purple-200 bg-purple-50 px-3 py-2 text-xs text-purple-800">
                <Lock size={14} />Locked. It can't be edited or deleted{can.lock(role) ? ' until it is unlocked' : ''}.
              </div>
            )}
            {receipt.issues && receipt.issues.length > 0 && (
              <div className="mb-3"><IssueList issues={receipt.issues} /></div>
            )}
            {FIELDS.map(f => (
              <InlineField
                key={f.key}
                field={f}
                value={formValues[f.key] ?? ''}
                onChange={val => handleFieldChange(f.key, val)}
                isMissing={!!f.required && !formValues[f.key]}
                confidence={receipt.field_confidence?.[f.key]}
                threshold={threshold}
                issue={issueByField[f.key]}
                readOnly={readOnly}
              />
            ))}
          </div>

          {/* Audit log (collapsible) */}
          {showAudit && history && (
            <div className="border-t border-slate-200 max-h-48 overflow-y-auto px-4 py-2 bg-slate-50 text-xs">
              {history.length === 0 && <div className="text-slate-400 py-1">No recorded changes yet.</div>}
              {history.map((e) => (
                <div key={e.id} className="flex items-start gap-2 py-1 border-b border-slate-100 last:border-0">
                  <span className="font-semibold text-primary w-16 shrink-0">{e.action}</span>
                  <span className="text-slate-600 flex-1 break-words">{describeEvent(e)}</span>
                  <span className="text-slate-400 shrink-0">{e.username || 'local'}</span>
                  <span className="text-slate-400 shrink-0">{new Date(e.ts).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}</span>
                </div>
              ))}
            </div>
          )}
          {showAudit && !history && edits && edits.length > 0 && (
            <div className="border-t border-slate-200 max-h-40 overflow-y-auto px-4 py-2 bg-slate-50 text-xs">
              {edits.map((e, i) => (
                <div key={i} className="flex items-center gap-2 py-1 border-b border-slate-100 last:border-0">
                  <span className="font-semibold text-primary w-20 shrink-0">{e.field_name}</span>
                  <span className="text-red-500 line-through">{e.old_value || '(empty)'}</span>
                  <span className="text-slate-400">→</span>
                  <span className="text-emerald-600 font-medium">{e.new_value || '(empty)'}</span>
                  <span className="text-slate-400 ml-auto shrink-0">{new Date(e.edited_at).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}</span>
                </div>
              ))}
            </div>
          )}

          {/* Bottom action bar */}
          <div className="border-t border-slate-200 px-4 py-2.5 flex items-center justify-between bg-white shrink-0">
            <div className="flex gap-2">
              <button
                onClick={handleSave}
                disabled={updateReceipt.isPending || readOnly}
                className="flex items-center gap-1.5 px-4 py-2 text-sm font-medium bg-primary text-white rounded-lg hover:bg-[#153a5c] disabled:opacity-50 transition-colors"
              >
                <Save size={14} />
                Save
              </button>
              <button
                onClick={handleSaveAndNext}
                disabled={updateReceipt.isPending || (!nextId && !fromReview) || readOnly}
                className="flex items-center gap-1.5 px-4 py-2 text-sm font-medium bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 disabled:opacity-50 transition-colors"
              >
                <CheckCircle2 size={14} />
                {can.review(role) ? 'Approve & next' : 'Save & next'}
                <kbd className="rounded bg-emerald-800/60 px-1.5 text-[10px] font-medium">Ctrl ↵</kbd>
              </button>
            </div>
            {dirty && <span className="text-[10px] font-medium text-amber-600">Unsaved changes</span>}
          </div>
        </div>
      </div>
    </div>
  );
}
