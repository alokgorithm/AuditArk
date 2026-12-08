import { Link } from 'react-router-dom';
import { ScanLine } from 'lucide-react';
import QueuePanel from '../components/QueuePanel';
import { useWatch } from '../hooks/useAdmin';

/** All background OCR work: uploads and watch-folder imports. */
export default function QueuePage() {
  const { data: watch } = useWatch();
  return (
    <div className="p-8 space-y-5 overflow-auto">
      <div>
        <h1 className="text-2xl font-bold text-primary flex items-center gap-2"><ScanLine className="w-6 h-6" />OCR Queue</h1>
        <p className="text-sm text-slate-500 mt-1">
          Files are read one at a time in the background, so you can keep working. Add files from a batch card on the{' '}
          <Link to="/batches" className="text-[#1F4E79] font-medium hover:underline">Batches</Link> page
          {watch?.config.enabled
            ? <>, or drop them into the watch folder <code className="text-xs bg-slate-100 px-1 rounded">{watch.config.path}</code>.</>
            : <>, or set up a <Link to="/settings" className="text-[#1F4E79] font-medium hover:underline">watch folder</Link>.</>}
          {' '}Finished receipts appear in <Link to="/review" className="text-[#1F4E79] font-medium hover:underline">Review</Link>.
        </p>
      </div>
      <QueuePanel />
    </div>
  );
}
