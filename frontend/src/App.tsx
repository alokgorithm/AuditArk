import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { isAuthError, isLoginRequired } from './api/client';
import AuthGate from './components/AuthGate';
import BackendGate from './components/BackendGate';
import Layout from './components/Layout';
import Dashboard from './pages/Dashboard';
import BatchManager from './pages/BatchManager';
import StagingUpload from './pages/StagingUpload';
import ReceiptBrowser from './pages/ReceiptBrowser';
import ReceiptDetail from './pages/ReceiptDetail';
import VendorPage from './pages/VendorPage';
import Reports from './pages/Reports';
import Exports from './pages/Exports';
import Settings from './pages/Settings';
import TemplateManager from './pages/TemplateManager';
import TemplateBuilder from './pages/TemplateBuilder';
import Inbox from './pages/Inbox';
import Budgets from './pages/Budgets';
import SearchPage from './pages/SearchPage';
import AuditLog from './pages/AuditLog';

// 403 = the signed-in role may not do this; 423 = receipt is locked. Retrying won't help.
const isForbidden = (error: unknown) => {
  const status = (error as { response?: { status?: number } })?.response?.status;
  return status === 403 || status === 423;
};

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Retry failed queries up to 3 times with exponential backoff — but not
      // 401s: a token mismatch won't fix itself, and BackendMonitor handles it.
      retry: (failureCount, error) => !isAuthError(error) && !isLoginRequired(error) && !isForbidden(error) && failureCount < 3,
      retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 10000),
      // Data stays fresh for 30s — this is a local SQLite DB, no need for constant refetching
      staleTime: 30_000,
      // Offline desktop app — no point refetching on window focus
      refetchOnWindowFocus: false,
      // Don't refetch on reconnect (offline app)
      refetchOnReconnect: false,
    },
    mutations: {
      retry: 1,
      retryDelay: 1000,
    },
  },
});

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BackendGate>
        <AuthGate>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<Layout />}>
              <Route index element={<Dashboard />} />
              <Route path="batches" element={<BatchManager />} />
              <Route path="batches/:id/stage" element={<StagingUpload />} />
              <Route path="receipts" element={<ReceiptBrowser />} />
              <Route path="receipts/:id" element={<ReceiptDetail />} />
              <Route path="inbox" element={<Inbox />} />
              {/* Old addresses: OCR Queue and Review are tabs of the Inbox now. */}
              <Route path="review" element={<Navigate to="/inbox?tab=review" replace />} />
              <Route path="queue" element={<Navigate to="/inbox?tab=reading" replace />} />
              <Route path="budgets" element={<Budgets />} />
              <Route path="search" element={<SearchPage />} />
              <Route path="history" element={<AuditLog />} />
              <Route path="vendors" element={<VendorPage />} />
              <Route path="reports" element={<Reports />} />
              <Route path="templates" element={<TemplateManager />} />
              <Route path="templates/new" element={<TemplateBuilder />} />
              <Route path="templates/:id/edit" element={<TemplateBuilder />} />
              <Route path="exports" element={<Exports />} />
              <Route path="settings" element={<Settings />} />
            </Route>
          </Routes>
        </BrowserRouter>
        </AuthGate>
      </BackendGate>
    </QueryClientProvider>
  );
}
