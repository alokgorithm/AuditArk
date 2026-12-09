import { useState } from 'react';
import { Outlet, NavLink, useNavigate, useLocation } from 'react-router-dom';
import { LayoutDashboard, Folder, Receipt, Users, BarChart3, Download, X, Globe, Mail, User, Settings, KeyRound, Inbox, Wallet, History, Search, LogOut } from 'lucide-react';
import { can, useCurrentUser, useLogout } from '../hooks/useAuth';
import { ROLE_LABELS } from '../hooks/useAdmin';
import { useReviewQueue } from '../hooks/useReview';
import { useQueue } from '../hooks/useQueue';
import { useBatches } from '../hooks/useBatches';
import { useLicense } from '../hooks/useLicense';
import UpdateProvider from '../updates/UpdateProvider';
import UpdateBanner from '../updates/UpdateBanner';
import BackendMonitor from './BackendMonitor';
import devPhoto from '../assets/dev_photo_no_bg.png';
import appLogo from '../assets/app_logo.png';

export default function Layout() {
  const [isAboutOpen, setIsAboutOpen] = useState(false);
  const { data: lic } = useLicense();
  const me = useCurrentUser();
  const logout = useLogout();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [q, setQ] = useState('');
  const { data: review } = useReviewQueue();
  const { data: queue } = useQueue();
  const { data: batches } = useBatches();
  const inQueue = (queue?.counts.queued ?? 0) + (queue?.counts.running ?? 0);
  const drafts = (batches ?? []).reduce((n, b) => n + (b.staging_count ?? 0), 0);
  // Inbox badge: everything waiting on a person or on OCR.
  const waiting = (review?.counts.total ?? 0) + drafts + inQueue;

  type Item = { name: string; path: string; icon: React.ReactNode; badge?: number; also?: string[]; end?: boolean };
  // Grouped in the order of the work: capture, keep, understand, hand over.
  const groups: { label: string; items: Item[] }[] = [
    { label: 'Work', items: [
      { name: 'Inbox', path: '/inbox', icon: <Inbox size={20} />, badge: waiting, also: ['/queue', '/review'] },
      { name: 'Batches', path: '/batches', icon: <Folder size={20} /> },
    ] },
    { label: 'Ledger', items: [
      { name: 'Receipts', path: '/receipts', icon: <Receipt size={20} />, also: ['/search'] },
      { name: 'Vendors', path: '/vendors', icon: <Users size={20} /> },
    ] },
    { label: 'Insight', items: [
      { name: 'Dashboard', path: '/', icon: <LayoutDashboard size={20} />, end: true },
      { name: 'Budgets', path: '/budgets', icon: <Wallet size={20} /> },
      { name: 'Reports', path: '/reports', icon: <BarChart3 size={20} /> },
    ] },
    { label: 'Output', items: [
      { name: 'Exports & Templates', path: '/exports', icon: <Download size={20} />, also: ['/templates'] },
    ] },
  ];
  const isActive = (item: Item) => (item.end ? pathname === item.path : pathname.startsWith(item.path))
    || (item.also ?? []).some((p) => pathname.startsWith(p));

  return (
    <UpdateProvider>
    <div className="flex h-screen bg-slate-50 overflow-hidden text-slate-800">
      {/* Sidebar */}
      <aside className="w-64 bg-[#1F4E79] text-white flex flex-col shrink-0 shadow-lg">
        <div 
          className="px-4 py-6 border-b border-white/10 flex flex-row items-center cursor-pointer hover:bg-white/5 transition-colors gap-3"
          onClick={() => setIsAboutOpen(true)}
        >
          <img src={appLogo} alt="App Logo" className="w-12 h-12 object-contain drop-shadow-md rounded bg-[#1F4E79]/50" />
          <div className="flex flex-col">
            <h1 className="text-sm font-bold tracking-wide leading-tight">
              AuditArk
            </h1>
            <p className="text-[9px] text-white/60 tracking-wider uppercase mt-0.5">Financial Ledger</p>
          </div>
        </div>
        <form className="px-4 pt-4" onSubmit={(e) => {
          e.preventDefault();
          if (q.trim()) navigate(`/search?q=${encodeURIComponent(q.trim())}`);
        }}>
          <div className="relative">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-white/50" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search receipts…"
              className="w-full rounded-lg bg-white/10 pl-8 pr-2 py-2 text-sm text-white placeholder-white/50 outline-none focus:bg-white/15 focus:ring-1 focus:ring-white/30" />
          </div>
        </form>
        <nav className="flex-1 px-4 py-2 overflow-y-auto">
          {groups.map((g) => (
            <div key={g.label} className="mb-1">
              <div className="px-4 pt-3 pb-1 text-[10px] font-bold tracking-[0.12em] uppercase text-white/45">{g.label}</div>
              <div className="space-y-0.5">
                {g.items.map((item) => (
                  <NavLink
                    key={item.name}
                    to={item.path}
                    className={`flex items-center space-x-3 px-4 py-2 rounded-lg transition-colors ${
                      isActive(item) ? 'bg-[#F2F7FB] text-[#1F4E79] font-semibold' : 'hover:bg-white/10 text-slate-300 hover:text-white'
                    }`}
                  >
                    {item.icon}
                    <span className="flex-1">{item.name}</span>
                    {!!item.badge && (
                      <span className="min-w-[1.25rem] text-center rounded-full bg-amber-400 text-[#1F4E79] text-[10px] font-bold px-1.5 py-0.5">
                        {item.badge > 999 ? '999+' : item.badge}
                      </span>
                    )}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>
        <div className="px-4 pb-4">
          {lic && lic.state !== 'licensed' && (
            <NavLink
              to="/settings#license"
              className={`mb-2 flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-semibold transition-colors ${
                lic.watermark ? 'bg-red-500/90 text-white hover:bg-red-500' : 'bg-white/10 text-white/90 hover:bg-white/20'
              }`}
            >
              <KeyRound size={14} className="shrink-0" />
              <span>
                {lic.state === 'trial'
                  ? `Trial: ${lic.days_left} day${lic.days_left === 1 ? '' : 's'} left`
                  : lic.state === 'trial_expired' ? 'Trial ended — enter key' : 'License expired — renew'}
              </span>
            </NavLink>
          )}
          {me.loginsEnabled && (
            <div className="mb-2 flex items-center gap-2 rounded-lg bg-white/5 px-3 py-2 text-xs">
              <User size={14} className="shrink-0 text-white/70" />
              <div className="min-w-0 flex-1">
                <div className="truncate font-semibold">{me.username}</div>
                <div className="text-white/60">{ROLE_LABELS[me.role]}</div>
              </div>
              <button onClick={() => logout.mutate()} title="Sign out" className="p-1 rounded hover:bg-white/10">
                <LogOut size={14} />
              </button>
            </div>
          )}
          <div className="border-t border-white/20 pt-2 space-y-0.5">
            {can.audit(me.role) && (
              <NavLink
                to="/history"
                className={({ isActive }) =>
                  `flex items-center space-x-3 px-4 py-2 rounded-lg transition-colors text-sm ${
                    isActive ? 'bg-[#F2F7FB] text-[#1F4E79] font-semibold' : 'hover:bg-white/10 text-slate-300 hover:text-white'
                  }`
                }
              >
                <History size={18} />
                <span>History</span>
              </NavLink>
            )}
            <NavLink
              to="/settings"
              className={({ isActive }) =>
                `flex items-center space-x-3 px-4 py-3 rounded-lg transition-colors ${
                  isActive ? 'bg-[#F2F7FB] text-[#1F4E79] font-semibold' : 'hover:bg-white/10 text-slate-300 hover:text-white'
                }`
              }
            >
              <Settings size={20} />
              <span>Settings</span>
            </NavLink>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <UpdateBanner />
        <BackendMonitor />
        <main className="flex-1 overflow-auto bg-white m-4 rounded-xl shadow-sm border border-slate-200 flex flex-col">
          <Outlet />
        </main>
      </div>

      {/* About Modal */}
      {isAboutOpen && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-[9999] p-4">
          <div className="bg-white rounded-2xl shadow-xl w-full max-w-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-200 flex flex-col md:flex-row">
            
            {/* Modal Header/Sidebar (App Info) */}
            <div className="bg-[#1F4E79] p-6 text-white relative md:w-5/12 flex flex-col items-center justify-center">
              <img src={appLogo} alt="AuditArk Logo" className="w-24 h-24 object-contain mb-4 drop-shadow-lg rounded-2xl" />
              <h2 className="text-xl font-bold tracking-wide text-center">AuditArk</h2>
              <p className="text-white/80 text-xs mt-1 uppercase tracking-wider font-medium text-center">Financial Ledger System</p>
              
              <div className="mt-8 space-y-3 w-full bg-black/10 p-4 rounded-xl">
                <div className="flex justify-between items-center text-xs">
                  <span className="text-white/60">Type:</span>
                  <span className="font-medium text-right ml-2 text-white">Offline desktop app</span>
                </div>
                <div className="flex justify-between items-center text-xs">
                  <span className="text-white/60">Version:</span>
                  <span className="font-bold text-white">v{__APP_VERSION__}</span>
                </div>
                <div className="flex justify-between items-center text-xs">
                  <span className="text-white/60">License:</span>
                  <span className="font-medium text-right ml-2 text-white">
                    {lic?.state === 'licensed' ? lic.name : lic?.state === 'trial' ? `Trial (${lic.days_left} days left)` : 'Not licensed'}
                  </span>
                </div>
                <div className="flex justify-between items-center text-xs">
                  <span className="text-white/60">Your data:</span>
                  <span className="font-medium text-right ml-2 text-white">Stays on this PC</span>
                </div>
              </div>
            </div>
            
            {/* Modal Body (Details & Dev Info) */}
            <div className="p-6 text-slate-700 md:w-7/12 flex flex-col relative w-full">
              <button 
                onClick={() => setIsAboutOpen(false)}
                className="absolute top-4 right-4 text-slate-400 hover:text-slate-800 transition-colors bg-slate-100/50 p-1 rounded-full"
                title="Close"
              >
                <X size={20} />
              </button>

              <h3 className="text-lg font-bold text-slate-800 mb-2">About Application</h3>
              <p className="text-sm text-slate-600 leading-relaxed mb-6 italic border-l-2 border-blue-200 pl-3">
                "Turns bills and invoices — photos, scans and PDFs — into ledgers, vouchers and reports. Reads them offline, so nothing ever leaves your computer."
              </p>

              <h3 className="text-lg font-bold text-slate-800 mb-3 border-b border-slate-100 pb-2">Developer Info</h3>
              <div className="flex flex-row items-center gap-4 bg-slate-50 p-4 rounded-xl border border-slate-100 shadow-sm">
                <div className="shrink-0 w-20 h-20 rounded-full bg-blue-100 overflow-hidden border-2 border-white shadow-md flex items-center justify-center">
                   <img src={devPhoto} alt="Alok Nath" className="w-full h-full object-cover" />
                </div>
                
                <div className="flex flex-col space-y-1.5 flex-1 overflow-hidden">
                  <div className="flex items-center text-sm">
                    <User size={14} className="text-slate-400 mr-2 shrink-0" />
                    <span className="font-semibold text-slate-800 truncate">Alok Nath</span>
                    <span className="ml-2 text-[10px] bg-blue-100 text-blue-700 px-2 py-0.5 rounded-full font-bold uppercase tracking-wider shrink-0">Developer</span>
                  </div>
                  <div className="flex items-center text-sm">
                    <Mail size={14} className="text-slate-400 mr-2 shrink-0" />
                    <a href="mailto:alokgorithm@gmail.com" className="text-blue-600 hover:underline truncate">alokgorithm@gmail.com</a>
                  </div>
                  <div className="flex items-center text-sm">
                    <Globe size={14} className="text-slate-400 mr-2 shrink-0" />
                    <a href="https://github.com/alokgorithm" target="_blank" rel="noopener noreferrer" className="text-blue-600 hover:underline truncate">github.com/alokgorithm</a>
                  </div>
                </div>
              </div>

              <div className="mt-auto pt-6 flex justify-end">
                <button 
                  onClick={() => setIsAboutOpen(false)}
                  className="px-6 py-2 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg text-sm font-medium transition-colors"
                >
                  Close
                </button>
              </div>
            </div>
            
          </div>
        </div>
      )}
    </div>
    </UpdateProvider>
  );
}
