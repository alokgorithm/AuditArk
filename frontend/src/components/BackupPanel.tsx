import { save, open } from '@tauri-apps/plugin-dialog';
import { DatabaseBackup, Download, RotateCcw, Trash2, FolderOpen } from 'lucide-react';
import {
  useBackups, useCreateBackup, useDeleteBackup, useCopyBackup, useRestoreBackup,
} from '../hooks/useBackups';
import type { BackupInfo } from '../hooks/useBackups';
import { useModal } from './modal/useModal';
import { useToast } from '../hooks/useToast';

const KIND_LABELS: Record<BackupInfo['kind'], string> = {
  manual: 'Manual',
  auto: 'Automatic',
  'pre-restore': 'Before restore',
};

function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function errorMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
  return detail || fallback;
}

export default function BackupPanel() {
  const { data, isLoading } = useBackups();
  const createBackup = useCreateBackup();
  const deleteBackup = useDeleteBackup();
  const copyBackup = useCopyBackup();
  const restoreBackup = useRestoreBackup();
  const { openConfirm } = useModal();
  const { addToast } = useToast();

  const busy = createBackup.isPending || restoreBackup.isPending || copyBackup.isPending;

  const handleCreate = async () => {
    try {
      await createBackup.mutateAsync();
      addToast('Backup created', 'success');
    } catch (err) {
      addToast(errorMessage(err, 'Backup failed'), 'error');
    }
  };

  const handleSaveCopy = async (backup: BackupInfo) => {
    const dest = await save({
      title: 'Save backup copy',
      defaultPath: backup.name,
      filters: [{ name: 'AuditArk backup', extensions: ['zip'] }],
    });
    if (!dest) return;
    try {
      await copyBackup.mutateAsync({ name: backup.name, dest });
      addToast('Backup copy saved', 'success');
    } catch (err) {
      addToast(errorMessage(err, 'Could not save backup copy'), 'error');
    }
  };

  const runRestore = async (source: { name: string } | { path: string }) => {
    try {
      const result = await restoreBackup.mutateAsync(source);
      addToast(`Data restored. Previous data saved as ${result.safety_backup}`, 'success');
    } catch (err) {
      addToast(errorMessage(err, 'Restore failed'), 'error');
    }
  };

  const confirmRestore = (label: string, source: { name: string } | { path: string }) => {
    openConfirm({
      title: 'Restore this backup?',
      message: `All current receipts, batches, vendors and settings will be replaced with the backup from ${label}. `
        + 'Your current data is backed up automatically first, so you can undo this.',
      confirmText: 'Restore',
      cancelText: 'Cancel',
      onConfirm: () => { void runRestore(source); },
    });
  };

  const handleRestoreFromFile = async () => {
    const path = await open({
      title: 'Choose an AuditArk backup',
      multiple: false,
      directory: false,
      filters: [{ name: 'AuditArk backup', extensions: ['zip'] }],
    });
    if (typeof path !== 'string') return;
    confirmRestore(path, { path });
  };

  const handleDelete = (backup: BackupInfo) => {
    openConfirm({
      title: 'Delete this backup?',
      message: `${backup.name} will be permanently deleted.`,
      confirmText: 'Delete',
      cancelText: 'Cancel',
      onConfirm: () => {
        deleteBackup.mutate(backup.name, {
          onError: (err) => addToast(errorMessage(err, 'Delete failed'), 'error'),
        });
      },
    });
  };

  return (
    <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h3 className="font-bold text-slate-800 text-sm flex items-center gap-2">
            <DatabaseBackup className="w-4 h-4 text-[#1F4E79]" />
            Backup &amp; Restore
          </h3>
          <p className="text-xs text-slate-500 mt-1">
            Backups include all receipts, batches, vendors, settings and receipt images.
            An automatic backup is made once a day when the app starts (last 7 kept).
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button onClick={handleRestoreFromFile} disabled={busy}
            className="px-3 py-2 text-sm font-medium text-[#1F4E79] border border-[#1F4E79]/30 rounded-lg hover:bg-[#F2F7FB] disabled:opacity-50 flex items-center gap-1.5">
            <FolderOpen className="w-4 h-4" />
            Restore from file…
          </button>
          <button onClick={handleCreate} disabled={busy}
            className="px-3 py-2 text-sm font-medium text-white bg-[#1F4E79] rounded-lg hover:bg-[#173d5f] disabled:opacity-50 flex items-center gap-1.5">
            <DatabaseBackup className="w-4 h-4" />
            {createBackup.isPending ? 'Backing up…' : 'Back up now'}
          </button>
        </div>
      </div>

      {restoreBackup.isPending && (
        <div className="px-5 py-3 bg-amber-50 text-amber-800 text-sm border-b border-amber-100">
          Restoring… please don't close the app.
        </div>
      )}

      {isLoading ? (
        <div className="px-5 py-6 text-sm text-slate-500">Loading backups…</div>
      ) : !data?.backups.length ? (
        <div className="px-5 py-6 text-sm text-slate-500">No backups yet. Click “Back up now” to create one.</div>
      ) : (
        <ul className="divide-y divide-slate-100 max-h-80 overflow-y-auto">
          {data.backups.map(backup => (
            <li key={backup.name} className="px-5 py-3 flex items-center justify-between gap-3 text-sm">
              <div className="min-w-0">
                <div className="font-medium text-slate-800">
                  {new Date(backup.created_at).toLocaleString()}
                  <span className="ml-2 text-xs font-normal px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                    {KIND_LABELS[backup.kind]}
                  </span>
                </div>
                <div className="text-xs text-slate-500 truncate">{backup.name} · {formatSize(backup.size_bytes)}</div>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                <button onClick={() => handleSaveCopy(backup)} disabled={busy} title="Save a copy (e.g. to a USB drive)"
                  className="p-2 text-slate-500 hover:text-[#1F4E79] hover:bg-[#F2F7FB] rounded-lg disabled:opacity-50">
                  <Download className="w-4 h-4" />
                </button>
                <button onClick={() => confirmRestore(new Date(backup.created_at).toLocaleString(), { name: backup.name })}
                  disabled={busy} title="Restore this backup"
                  className="p-2 text-slate-500 hover:text-amber-700 hover:bg-amber-50 rounded-lg disabled:opacity-50">
                  <RotateCcw className="w-4 h-4" />
                </button>
                <button onClick={() => handleDelete(backup)} disabled={busy} title="Delete backup"
                  className="p-2 text-slate-500 hover:text-red-600 hover:bg-red-50 rounded-lg disabled:opacity-50">
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {data?.folder && (
        <div className="px-5 py-2 bg-slate-50 text-xs text-slate-500 border-t border-slate-100 truncate">
          Stored in: {data.folder}
        </div>
      )}
    </div>
  );
}
