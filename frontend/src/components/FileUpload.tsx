import { useRef, useState, useCallback, useEffect } from 'react';
import { Upload, Image as ImageIcon, Save, Plus, ChevronLeft, ChevronRight, Trash2 } from 'lucide-react';
import { useFileUpload, isPdfFile, pdfToRenderedImage, type ReceiptFile } from '../hooks/useFileUpload';
import ThumbnailStrip from './ThumbnailStrip';
import ReceiptPreviewEditor from './ReceiptPreviewEditor';
import PushBatchButton, { type ReceiptData } from './PushBatchButton';
import ExportButton from './ExportButton';
import DraftTemplateExport from './DraftTemplateExport';
import DeleteButton from './DeleteButton';
import StatusBadge from './StatusBadge';
import { useSelection } from '../hooks/useSelection';
import { useModal } from './modal/useModal';
import { useToast } from '../hooks/useToast';
import { apiClient, API_BASE, withToken } from '../api/client';

const makeDraftData = (fileName: string): ReceiptData => ({
  vendor: fileName.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' '),
  date: '',
  invoice_no: '',
  amount: '',
  tax: '',
  total: '',
  hostel_no: '',
  account_no: '',
  ifsc: '',
  remarks: '',
  gstin: '',
  pan: '',
  currency: '',
  payment_method: '',
  due_date: '',
  discount: '0.00',
  po_number: '',
  place_of_supply: '',
  confidence: null,
  amount_paid: '',
  amount_remaining: '',
  shipping_amount: '',
  order_number: '',
  waybill_number: '',
  phone: '',
  email: '',
  customer_name: '',
  billing_address: '',
  shipping_address: '',
  items_count: '',
});

// A draft row from /api/staging/{batch}/drafts.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type SavedDraft = Record<string, any> & { id: number; status?: string; image_path?: string; image_url?: string; file_size?: number };

/** Turns a saved draft into the screen's file + form data, without downloading the image. */
const restoreDraft = (draft: SavedDraft): { file: ReceiptFile; data: ReceiptData; uploadedKey: string | null } => {
  const id = `draft_${draft.id}`;
  const filename = draft.image_path?.split('/').pop() || `receipt_${draft.id}.jpg`;

  // Create a lightweight File stub without downloading the image blob.
  // The real file size comes from the backend so the UI can display it.
  const file = new File([], filename, { type: 'image/jpeg' });
  const actualSize = draft.file_size || 0;
  if (actualSize > 0) {
    Object.defineProperty(file, 'size', { value: actualSize, writable: false });
  }

  // Use the direct static-served URL for the preview (no blob download needed).
  const preview = draft.image_url ? withToken(`${API_BASE}${draft.image_url}`) : '';

  // Keep hash format consistent with addFiles() dedupe logic.
  const hash = `${filename}_${actualSize}`;

  const restoredFile: ReceiptFile = {
    id,
    file,
    preview,
    status: 'extracted',
    isDuplicate: false,
    isValid: true,
    hash,
  };
  const uploadedKey = draft.image_path ? `${id}:${filename}:${actualSize}` : null;

  const data: ReceiptData = {
    vendor: draft.vendor || '',
    date: draft.date || '',
    invoice_no: draft.invoice_no || '',
    amount: draft.amount || '0.00',
    tax: draft.tax || '0.00',
    total: draft.total || '0.00',
    hostel_no: draft.hostel_no || '',
    account_no: draft.account_no || '',
    ifsc: draft.ifsc || '',
    remarks: draft.remarks || '',
    gstin: draft.gstin || '',
    pan: draft.pan || '',
    currency: draft.currency || '',
    payment_method: draft.payment_method || '',
    due_date: draft.due_date || '',
    discount: draft.discount || '0.00',
    po_number: draft.po_number || '',
    place_of_supply: draft.place_of_supply || '',
    confidence: draft.confidence !== undefined ? draft.confidence : null,
    amount_paid: draft.amount_paid || '',
    amount_remaining: draft.amount_remaining || '',
    shipping_amount: draft.shipping_amount || '',
    order_number: draft.order_number || '',
    waybill_number: draft.waybill_number || '',
    phone: draft.phone || '',
    email: draft.email || '',
    customer_name: draft.customer_name || '',
    billing_address: draft.billing_address || '',
    shipping_address: draft.shipping_address || '',
    items_count: draft.items_count || '',
    field_confidence: draft.field_confidence ?? null,
    ocr_text: draft.ocr_text || '',
  };
  return { file: restoredFile, data, uploadedKey };
};

// Run Baseline DocTR sequentially so PyTorch CPU threads and RAM don't contend across parallel uploads.
const OCR_CONCURRENCY = 1;

type FileUploadProps = {
  batchId: number;
};

const FileUpload = ({ batchId }: FileUploadProps) => {
  const inputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);
  const {
    files,
    activeIndex,
    setActiveIndex,
    addFiles,
    setFiles,
    feedback,
    setFeedback,
    markFilesApproved,
    removeFiles,
    removeImage,
  } = useFileUpload();
  const [receiptDataMap, setReceiptDataMap] = useState<Record<string, ReceiptData>>({});
  const filesRef = useRef<ReceiptFile[]>([]);
  const receiptDataMapRef = useRef<Record<string, ReceiptData>>({});
  const activeOcrCountRef = useRef(0);
  const processingOcrIdsRef = useRef<Set<string>>(new Set());
  const [ocrScanningMap, setOcrScanningMap] = useState<Record<string, boolean>>({});
  const { openConfirm } = useModal();
  const { addToast } = useToast();
  const { selectedIds, toggleSelect, clearSelection } = useSelection(files.map(file => file.id));

  useEffect(() => {
    filesRef.current = files;
  }, [files]);

  useEffect(() => {
    receiptDataMapRef.current = receiptDataMap;
  }, [receiptDataMap]);

  const handleDraftChange = useCallback((fileId: string, data: ReceiptData) => {
    setReceiptDataMap(prev => {
      if (prev[fileId] === data) return prev;
      return { ...prev, [fileId]: data };
    });
  }, []);

  const startBackgroundOcr = useCallback(async (file: ReceiptFile) => {
    if (processingOcrIdsRef.current.has(file.id)) return;

    processingOcrIdsRef.current.add(file.id);
    activeOcrCountRef.current += 1;

    setOcrScanningMap(prev => ({ ...prev, [file.id]: true }));
    setFiles(prev => prev.map(item => (
      item.id === file.id && item.status === 'pending'
        ? { ...item, status: 'processing' }
        : item
    )));

    try {
      const formData = new FormData();
      formData.append('file', file.file);

      const response = await apiClient.post('/api/ocr/scan', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 120000,
      });

      const extracted = response.data;
      const defaultDraft = makeDraftData(file.file.name);

      // A PDF comes back with its pages rendered as a PNG; use that from here on.
      if (extracted.preview_png && isPdfFile(file.file)) {
        const rendered = pdfToRenderedImage(file.file, extracted.preview_png);
        setFiles(prev => prev.map(item => (
          item.id === file.id ? { ...item, file: rendered.file, preview: rendered.preview } : item
        )));
      }

      setReceiptDataMap(prev => {
        const current = prev[file.id] ?? defaultDraft;
        const next: ReceiptData = {
          vendor: current.vendor && current.vendor !== defaultDraft.vendor ? current.vendor : (extracted.vendor || current.vendor),
          date: current.date || extracted.date || '',
          invoice_no: current.invoice_no || extracted.invoice_no || '',
          amount: current.amount || extracted.amount || '0.00',
          tax: current.tax || extracted.tax || '0.00',
          total: current.total || extracted.total || '0.00',
          hostel_no: current.hostel_no || extracted.hostel_no || '',
          account_no: current.account_no || extracted.account_no || '',
          ifsc: current.ifsc || extracted.ifsc || '',
          remarks: current.remarks || extracted.remarks || '',
          gstin: current.gstin || extracted.gstin || '',
          pan: current.pan || extracted.pan || '',
          currency: current.currency || extracted.currency || '',
          payment_method: current.payment_method || extracted.payment_method || '',
          due_date: current.due_date || extracted.due_date || '',
          discount: current.discount || extracted.discount || '0.00',
          po_number: current.po_number || extracted.po_number || '',
          place_of_supply: current.place_of_supply || extracted.place_of_supply || '',
          confidence: current.confidence ?? extracted.confidence ?? null,
          amount_paid: current.amount_paid || extracted.amount_paid || '',
          amount_remaining: current.amount_remaining || extracted.amount_remaining || '',
          shipping_amount: current.shipping_amount || extracted.shipping_amount || '',
          order_number: current.order_number || extracted.order_number || '',
          waybill_number: current.waybill_number || extracted.waybill_number || '',
          phone: current.phone || extracted.phone || '',
          email: current.email || extracted.email || '',
          customer_name: current.customer_name || extracted.customer_name || '',
          billing_address: current.billing_address || extracted.billing_address || '',
          shipping_address: current.shipping_address || extracted.shipping_address || '',
          items_count: current.items_count || extracted.items_count || '',
          field_confidence: extracted.field_confidence ?? current.field_confidence ?? null,
          ocr_text: extracted.ocr_text || current.ocr_text || '',
        };

        return { ...prev, [file.id]: next };
      });

      setFiles(prev => prev.map(item => (
        item.id === file.id && item.status !== 'approved'
          ? { ...item, status: 'extracted' }
          : item
      )));
    } catch {
      setFiles(prev => prev.map(item => (
        item.id === file.id && item.status !== 'approved'
          ? { ...item, status: 'error' }
          : item
      )));
    } finally {
      setOcrScanningMap(prev => ({ ...prev, [file.id]: false }));
      processingOcrIdsRef.current.delete(file.id);
      activeOcrCountRef.current = Math.max(0, activeOcrCountRef.current - 1);
    }
  }, [setFiles]);

  useEffect(() => {
    if (files.length === 0) return;

    const available = Math.max(0, OCR_CONCURRENCY - activeOcrCountRef.current);
    if (available === 0) return;

    const pending = files.filter(file => (
      file.status === 'pending'
      && file.file.size > 0
      && !processingOcrIdsRef.current.has(file.id)
    ));

    if (pending.length === 0) return;

    pending.slice(0, available).forEach(file => {
      void startBackgroundOcr(file);
    });
  }, [files, startBackgroundOcr]);

  // Draft persistence refs
  const isSavingRef = useRef(false);
  const loadedRef = useRef(false);
  const uploadedFileKeysRef = useRef<Set<string>>(new Set());
  // Drafts the background queue made: every one already on screen, and those
  // not yet saved from here (the server keeps 'new' drafts a save doesn't name).
  const seenDraftIdsRef = useRef<Set<number>>(new Set());
  const adoptedNewIdsRef = useRef<Set<number>>(new Set());
  const [draftStatus, setDraftStatus] = useState<'idle' | 'saving' | 'saved'>('idle');

  // Load saved drafts on mount
  useEffect(() => {
    if (loadedRef.current) return;
    loadedRef.current = true;
    uploadedFileKeysRef.current.clear();

    apiClient.get(`/api/staging/${batchId}/drafts`).then((res) => {
      const drafts = res.data?.drafts;
      if (!drafts || drafts.length === 0) return;

      const restoredFiles: ReceiptFile[] = [];
      const restoredData: Record<string, ReceiptData> = {};
      const seenHashes = new Set<string>();

      for (const draft of drafts as SavedDraft[]) {
        seenDraftIdsRef.current.add(draft.id);
        if (draft.status === 'new') adoptedNewIdsRef.current.add(draft.id);
        const r = restoreDraft(draft);
        if (seenHashes.has(r.file.hash)) continue;
        seenHashes.add(r.file.hash);
        restoredFiles.push(r.file);
        restoredData[r.file.id] = r.data;
        if (r.uploadedKey) uploadedFileKeysRef.current.add(r.uploadedKey);
      }

      if (restoredFiles.length > 0) {
        setFiles(restoredFiles);
        setReceiptDataMap(restoredData);
        addToast(`Restored ${restoredFiles.length} draft receipt(s)`, 'info', 2500);
      }
    }).catch(() => {});
  }, [batchId]);

  // Auto-save drafts
  // Read from refs so callback identity stays stable across keystrokes.
  // This prevents the debounce timer from resetting on every character.
  const saveDrafts = useCallback(() => {
    const currentFiles = filesRef.current;
    const currentDataMap = receiptDataMapRef.current;
    if (isSavingRef.current || currentFiles.length === 0) return;
    isSavingRef.current = true;
    setDraftStatus('saving');

    const metadata = currentFiles.map(f => ({
      client_id: f.id,
      vendor: currentDataMap[f.id]?.vendor || '',
      date: currentDataMap[f.id]?.date || '',
      invoice_no: currentDataMap[f.id]?.invoice_no || '',
      amount: currentDataMap[f.id]?.amount || '0.00',
      tax: currentDataMap[f.id]?.tax || '0.00',
      total: currentDataMap[f.id]?.total || '0.00',
      hostel_no: currentDataMap[f.id]?.hostel_no || '',
      account_no: currentDataMap[f.id]?.account_no || '',
      ifsc: currentDataMap[f.id]?.ifsc || '',
      remarks: currentDataMap[f.id]?.remarks || '',
      gstin: currentDataMap[f.id]?.gstin || '',
      pan: currentDataMap[f.id]?.pan || '',
      currency: currentDataMap[f.id]?.currency || '',
      payment_method: currentDataMap[f.id]?.payment_method || '',
      due_date: currentDataMap[f.id]?.due_date || '',
      discount: currentDataMap[f.id]?.discount || '0.00',
      po_number: currentDataMap[f.id]?.po_number || '',
      place_of_supply: currentDataMap[f.id]?.place_of_supply || '',
      confidence: currentDataMap[f.id]?.confidence !== undefined ? currentDataMap[f.id]?.confidence : null,
      amount_paid: currentDataMap[f.id]?.amount_paid || '',
      amount_remaining: currentDataMap[f.id]?.amount_remaining || '',
      shipping_amount: currentDataMap[f.id]?.shipping_amount || '',
      order_number: currentDataMap[f.id]?.order_number || '',
      waybill_number: currentDataMap[f.id]?.waybill_number || '',
      phone: currentDataMap[f.id]?.phone || '',
      email: currentDataMap[f.id]?.email || '',
      customer_name: currentDataMap[f.id]?.customer_name || '',
      billing_address: currentDataMap[f.id]?.billing_address || '',
      shipping_address: currentDataMap[f.id]?.shipping_address || '',
      items_count: currentDataMap[f.id]?.items_count || '',
      field_confidence: currentDataMap[f.id]?.field_confidence ?? null,
      ocr_text: currentDataMap[f.id]?.ocr_text || '',
      filename: f.file.name,
    }));

    const formData = new FormData();
    formData.append('metadata', JSON.stringify(metadata));
    const adoptedSent = [...adoptedNewIdsRef.current];
    formData.append('adopted_ids', JSON.stringify(adoptedSent));

    const pendingKeys: string[] = [];
    for (const f of currentFiles) {
      const key = `${f.id}:${f.file.name}:${f.file.size}`;
      if (f.file.size > 0 && !f.id.startsWith('draft_') && !uploadedFileKeysRef.current.has(key)) {
        formData.append('files', f.file, f.file.name);
        pendingKeys.push(key);
      }
    }

    apiClient.post(`/api/staging/${batchId}/save`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 60000,
    }).then(() => {
      pendingKeys.forEach(k => uploadedFileKeysRef.current.add(k));
      adoptedSent.forEach(id => adoptedNewIdsRef.current.delete(id));
      setDraftStatus('saved');
      setTimeout(() => setDraftStatus('idle'), 2000);
    }).catch(() => {
      setDraftStatus('idle');
    }).finally(() => {
      isSavingRef.current = false;
    });
  }, [batchId]);

  // Debounced auto-save: fires 3s after last data change
  const saveDraftsTimerRef = useRef<number | null>(null);
  useEffect(() => {
    if (files.length === 0) return;
    if (saveDraftsTimerRef.current) window.clearTimeout(saveDraftsTimerRef.current);
    saveDraftsTimerRef.current = window.setTimeout(saveDrafts, 3000);
    return () => {
      if (saveDraftsTimerRef.current) window.clearTimeout(saveDraftsTimerRef.current);
    };
  }, [files, receiptDataMap, saveDrafts]);

  // Save on unmount
  useEffect(() => {
    return () => {
      if (filesRef.current.length > 0) saveDrafts();
    };
  }, [saveDrafts]);

  useEffect(() => {
    if (feedback.length === 0) return;
    feedback.forEach((msg) => {
      const isWarning = msg.includes('skipped') || msg.includes('No valid');
      addToast(msg, isWarning ? 'warning' : 'success');
    });
    const timer = setTimeout(() => setFeedback([]), 4000);
    return () => clearTimeout(timer);
  }, [addToast, feedback, setFeedback]);

  useEffect(() => {
    if (files.length === 0) return;
    setReceiptDataMap(prev => {
      let changed = false;
      const next = { ...prev };
      for (const file of files) {
        if (!next[file.id]) {
          next[file.id] = makeDraftData(file.file.name);
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [files]);

  const handleFiles = useCallback((fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    addFiles(fileList);
  }, [addFiles]);

  const onInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    handleFiles(e.target.files);
    e.target.value = '';
  };

  const onDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const onDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    handleFiles(e.dataTransfer.files);
  };

  useEffect(() => {
    if (selectedIds.length === 0) return;
    const idSet = new Set(files.map(file => file.id));
    const hasInvalid = selectedIds.some(id => !idSet.has(id));
    if (hasInvalid) clearSelection();
  }, [files, selectedIds, clearSelection]);

  // Bills queued for this batch are read in the background; show each one as it finishes.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!loadedRef.current) return;
      apiClient.get(`/api/staging/${batchId}/drafts`).then((res) => {
        const fresh = ((res.data?.drafts ?? []) as SavedDraft[])
          .filter(d => d.status === 'new' && !seenDraftIdsRef.current.has(d.id));
        if (fresh.length === 0) return;
        const restored = fresh.map(d => {
          seenDraftIdsRef.current.add(d.id);
          adoptedNewIdsRef.current.add(d.id);
          const r = restoreDraft(d);
          if (r.uploadedKey) uploadedFileKeysRef.current.add(r.uploadedKey);
          return r;
        });
        setFiles(prev => {
          const have = new Set(prev.map(f => f.hash));
          return [...prev, ...restored.map(r => r.file).filter(f => !have.has(f.hash))];
        });
        setReceiptDataMap(prev => {
          const next = { ...prev };
          restored.forEach(r => { next[r.file.id] = r.data; });
          return next;
        });
        addToast(`${restored.length} queued bill(s) read and added as drafts`, 'info', 2500);
      }).catch(() => {});
    }, 4000);
    return () => window.clearInterval(timer);
  }, [batchId, setFiles, addToast]);

  const forgetFiles = useCallback((ids: string[]) => {
    removeFiles(ids);
    setReceiptDataMap(prev => {
      const next = { ...prev };
      ids.forEach(id => delete next[id]);
      return next;
    });
  }, [removeFiles]);

  // Pushed bills are in the database now; the server already dropped their drafts.
  const handlePushSuccess = useCallback((pushedIds: string[]) => {
    forgetFiles(pushedIds);
  }, [forgetFiles]);

  const handleDiscardAll = useCallback(() => {
    openConfirm({
      title: `Discard all ${filesRef.current.length} draft(s)?`,
      message: 'The images and everything extracted from them are deleted. Nothing is saved to the database. Receipts you already pushed are not affected.',
      confirmText: 'Discard drafts',
      cancelText: 'Keep',
      onConfirm: () => {
        apiClient.delete(`/api/staging/${batchId}/drafts`).then(() => {
          adoptedNewIdsRef.current.clear();
          uploadedFileKeysRef.current.clear();
          setFiles([]);
          setReceiptDataMap({});
          addToast('Drafts discarded', 'success');
        }).catch(() => addToast('Could not discard the drafts', 'error'));
      },
    });
  }, [batchId, openConfirm, setFiles, addToast]);

  const handleApproveReceipt = useCallback((fileId: string) => {
    markFilesApproved([fileId]);
  }, [markFilesApproved]);

  const goToIndex = useCallback((index: number) => {
    if (!files.length) return;
    const nextIndex = Math.max(0, Math.min(files.length - 1, index));
    setActiveIndex(nextIndex);
  }, [files.length, setActiveIndex]);

  const activeFile = files[activeIndex];

  return (
    <div 
      className="flex h-full w-full overflow-hidden bg-slate-100"
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
    >
      <input
        ref={inputRef}
        type="file"
        multiple
        accept="image/jpeg,image/png,image/jpg,image/webp,image/bmp,application/pdf,.pdf"
        className="hidden"
        onChange={onInputChange}
      />

      {files.length === 0 ? (
        // Empty state — entire screen is a dropzone
        <div className="m-auto flex flex-col items-center justify-center p-10 max-w-lg w-full">
          <div
            onClick={() => inputRef.current?.click()}
            className={`
              relative flex flex-col items-center justify-center gap-4 w-full rounded-3xl border-4 border-dashed
              cursor-pointer transition-all duration-200 select-none aspect-[4/3]
              ${isDragging
                ? 'border-blue-500 bg-blue-50 scale-105'
                : 'border-slate-300 hover:border-blue-400 hover:bg-white bg-white/50'
              }
            `}
          >
            <div className={`w-20 h-20 rounded-full flex items-center justify-center transition-colors ${isDragging ? 'bg-blue-100' : 'bg-slate-100'}`}>
              {isDragging
                ? <ImageIcon size={40} className="text-blue-500" />
                : <Upload size={40} className="text-slate-400" />
              }
            </div>
            <div className="text-center px-6">
              <h3 className={`text-xl font-bold mb-2 transition-colors ${isDragging ? 'text-blue-600' : 'text-slate-700'}`}>
                {isDragging ? 'Drop receipts here!' : 'Click to upload or drag & drop'}
              </h3>
              <p className="text-sm text-slate-500">
                Support for JPEG, PNG, WebP, BMP and PDF files.
              </p>
            </div>
          </div>
        </div>
      ) : (
        // Sub-layout: Vertical Strip -> Preview Editor
        <>
          <ThumbnailStrip
            files={files}
            activeIndex={activeIndex}
            setActiveIndex={setActiveIndex}
            selectedIds={selectedIds}
            toggleSelect={toggleSelect}
            onDeleteImage={(id) => {
              openConfirm({
                title: 'Delete this image?',
                message: 'Image will be removed, receipt data will be kept.',
                confirmText: 'Delete Image',
                cancelText: 'Cancel',
                onConfirm: () => {
                  removeImage(id);
                  addToast('Image deleted', 'success');
                },
              });
            }}
          />
          <div className="flex-1 flex flex-col min-w-0 h-full relative">
            {/* Top Toolbar overlayed over editor or just right above it */}
            <div className="flex flex-wrap items-center gap-2 px-2 py-1.5 bg-white border-b border-slate-200 shrink-0 shadow-sm z-10">
              <div className="flex items-center gap-1 bg-slate-50 rounded-lg border border-slate-200 p-0.5">
                <button
                  type="button"
                  onClick={() => goToIndex(activeIndex - 1)}
                  disabled={!files.length || activeIndex <= 0}
                  className="flex items-center justify-center rounded-md px-1.5 py-0.5 text-xs font-medium text-slate-600 transition-colors hover:bg-white disabled:opacity-40"
                >
                  <ChevronLeft size={14} className="mr-0.5" /> Prev
                </button>
                <div className="w-px h-4 bg-slate-200" />
                <button
                  type="button"
                  onClick={() => goToIndex(activeIndex + 1)}
                  disabled={!files.length || activeIndex >= files.length - 1}
                  className="flex items-center justify-center rounded-md px-1.5 py-0.5 text-xs font-medium text-slate-600 transition-colors hover:bg-white disabled:opacity-40"
                >
                  Next <ChevronRight size={14} className="ml-0.5" />
                </button>
              </div>

              <div className="flex items-center gap-2 min-w-0 text-sm text-slate-700 font-medium">
                <span className="truncate">Receipt #{activeIndex + 1} ({activeIndex + 1}/{files.length})</span>
                {activeFile && <StatusBadge status={activeFile.status} />}
              </div>

              {/* Action Buttons */}
              <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
                {draftStatus === 'saving' && (
                  <span className="flex items-center gap-1.5 text-xs text-amber-600 font-medium animate-pulse bg-amber-50 px-2 py-1 rounded-md">
                    <Save size={14} /> Saving…
                  </span>
                )}
                {draftStatus === 'saved' && (
                  <span className="flex items-center gap-1.5 text-xs text-green-600 font-medium bg-green-50 px-2 py-1 rounded-md">
                    <Save size={14} /> Saved
                  </span>
                )}
                <div className="hidden h-6 w-px bg-slate-200 mx-1 lg:block"></div>
                <DeleteButton
                  selectedIds={selectedIds}
                  onDeleteSuccess={(ids) => {
                    forgetFiles(ids);
                    // An empty screen never saves, so clear the stored drafts here.
                    if (ids.length >= files.length) {
                      apiClient.delete(`/api/staging/${batchId}/drafts`).catch(() => {});
                      adoptedNewIdsRef.current.clear();
                    }
                  }}
                  onClearSelection={clearSelection}
                />
                <button
                  onClick={() => inputRef.current?.click()}
                  className="flex items-center gap-1.5 text-sm font-semibold text-slate-600 hover:text-blue-600 bg-slate-100 hover:bg-blue-50 px-3 py-1 rounded-lg transition-colors border border-slate-200"
                >
                  <Plus size={16} /> Add More
                </button>
                <button
                  type="button"
                  onClick={handleDiscardAll}
                  title="Delete every draft in this batch without saving anything to the database"
                  className="flex items-center gap-1.5 text-sm font-semibold text-red-700 bg-red-50 hover:bg-red-100 px-3 py-1 rounded-lg transition-colors border border-red-200"
                >
                  <Trash2 size={16} /> Discard drafts
                </button>
                <ExportButton
                  batchId={batchId}
                  files={files}
                  receiptDataMap={receiptDataMap}
                />
                <DraftTemplateExport
                  batchId={batchId}
                  files={files}
                  receiptDataMap={receiptDataMap}
                />
                <PushBatchButton
                  batchId={batchId}
                  files={files}
                  receiptDataMap={receiptDataMap}
                  setActiveIndex={setActiveIndex}
                  markFilesApproved={markFilesApproved}
                  onPushSuccess={handlePushSuccess}
                />
              </div>
            </div>
            
            {/* Main Editor */}
            <div className="flex-1 flex min-h-0">
              <ReceiptPreviewEditor
                files={files}
                activeIndex={activeIndex}
                setActiveIndex={setActiveIndex}
                receiptDataMap={receiptDataMap}
                ocrScanningById={ocrScanningMap}
                onDraftChange={handleDraftChange}
                onApproveReceipt={handleApproveReceipt}
              />
            </div>
          </div>
        </>
      )}
    </div>
  );
};

export default FileUpload;
