import { NavLink } from 'react-router-dom';
import { Download, FileStack } from 'lucide-react';

/** Exports and the templates they use are one job: two tabs of one menu item. */
export default function OutputTabs() {
  const cls = ({ isActive }: { isActive: boolean }) =>
    `inline-flex items-center gap-2 px-4 py-2 text-sm font-semibold border-b-2 -mb-px transition-colors ${
      isActive ? 'border-primary text-primary' : 'border-transparent text-slate-500 hover:text-slate-800'}`;
  return (
    <div className="flex gap-1 border-b border-slate-200 shrink-0">
      <NavLink to="/exports" className={cls}><Download className="w-4 h-4" />Export</NavLink>
      <NavLink to="/templates" className={cls}><FileStack className="w-4 h-4" />Templates</NavLink>
    </div>
  );
}
