import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { KeyRound, LogIn, LifeBuoy, Copy } from 'lucide-react';
import { errorMessage, getSession, onLoginRequired, setSession } from '../api/client';
import { CurrentUserContext, useAuthStatus, useLogin, useRecover } from '../hooks/useAuth';
import type { CurrentUser } from '../hooks/useAuth';
import appLogo from '../assets/app_logo.png';

/**
 * Shows the sign-in screen when logins are turned on (Settings → Users) and
 * nobody is signed in; otherwise renders the app and tells it who is using it.
 */
export default function AuthGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const { data, isLoading, isError, refetch } = useAuthStatus();

  // Any request answered with "login_required" (session expired, or logins
  // were just turned on elsewhere) sends us back to the sign-in screen.
  useEffect(() => onLoginRequired(() => {
    if (getSession()) setSession(null);
    void qc.invalidateQueries({ queryKey: ['auth-status'] });
  }), [qc]);

  const user: CurrentUser = useMemo(() => ({
    username: data?.user?.username ?? null,
    role: data?.user?.role ?? 'admin',
    loginsEnabled: !!data?.login_required,
  }), [data]);

  if (isLoading) return null;
  if (isError) {
    // BackendGate already showed the engine is up; a failure here is transient.
    return (
      <div className="h-screen flex items-center justify-center">
        <button onClick={() => void refetch()} className="px-4 py-2 rounded-lg bg-[#1F4E79] text-white text-sm">
          Try again
        </button>
      </div>
    );
  }
  if (data?.login_required && !data.user) {
    return <LoginScreen onSignedIn={() => void refetch()} />;
  }
  return <CurrentUserContext.Provider value={user}>{children}</CurrentUserContext.Provider>;
}

function LoginScreen({ onSignedIn }: { onSignedIn: () => void }) {
  const login = useLogin();
  const recover = useRecover();
  const [mode, setMode] = useState<'login' | 'recover'>('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [newCode, setNewCode] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const submitLogin = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    login.mutate({ username, password }, {
      onSuccess: onSignedIn,
      onError: (err) => setError(errorMessage(err, 'Could not sign in.')),
    });
  };

  const submitRecover = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    recover.mutate({ code: code.trim(), username, new_password: password }, {
      onSuccess: (res) => setNewCode(res.new_recovery_code),
      onError: (err) => setError(errorMessage(err, 'Recovery failed.')),
    });
  };

  const input = 'w-full px-3 py-2.5 border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/30 focus:border-[#1F4E79] text-sm';

  return (
    <div className="h-screen flex items-center justify-center bg-gradient-to-br from-[#1F4E79] to-[#0f2a44] p-4">
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-sm p-8">
        <div className="flex flex-col items-center mb-6">
          <img src={appLogo} alt="" className="w-16 h-16 object-contain rounded-xl mb-3" />
          <h1 className="text-lg font-bold text-slate-800">AuditArk</h1>
          <p className="text-xs text-slate-500 mt-1">
            {mode === 'login' ? 'Sign in to continue' : 'Reset an admin password with the recovery code'}
          </p>
        </div>

        {newCode ? (
          <div className="space-y-4">
            <p className="text-sm text-slate-700">
              Password changed. Your old recovery code no longer works. <b>Write down the new one</b> and keep it somewhere safe:
            </p>
            <div className="flex items-center gap-2">
              <code className="flex-1 font-mono text-sm bg-slate-100 rounded-lg px-3 py-2 select-all break-all">{newCode}</code>
              <button type="button" onClick={() => void navigator.clipboard.writeText(newCode)} title="Copy"
                className="p-2 text-slate-500 hover:text-[#1F4E79] hover:bg-slate-100 rounded-lg">
                <Copy className="w-4 h-4" />
              </button>
            </div>
            <button onClick={() => { setNewCode(null); setMode('login'); setPassword(''); setCode(''); }}
              className="w-full py-2.5 rounded-lg bg-[#1F4E79] text-white text-sm font-medium hover:bg-[#173d5f]">
              Back to sign in
            </button>
          </div>
        ) : (
          <form onSubmit={mode === 'login' ? submitLogin : submitRecover} className="space-y-3">
            {mode === 'recover' && (
              <input className={`${input} font-mono`} placeholder="Recovery code" value={code}
                onChange={(e) => setCode(e.target.value)} autoFocus required />
            )}
            <input className={input} placeholder="Username" value={username} autoComplete="username"
              onChange={(e) => setUsername(e.target.value)} autoFocus={mode === 'login'} required />
            <input className={input} type="password" placeholder={mode === 'login' ? 'Password' : 'New password (8+ characters)'}
              value={password} onChange={(e) => setPassword(e.target.value)}
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'} required />
            {error && <p className="text-sm text-red-600">{error}</p>}
            <button type="submit" disabled={login.isPending || recover.isPending}
              className="w-full py-2.5 rounded-lg bg-[#1F4E79] text-white text-sm font-medium hover:bg-[#173d5f] disabled:opacity-60 flex items-center justify-center gap-2">
              {mode === 'login' ? <LogIn className="w-4 h-4" /> : <KeyRound className="w-4 h-4" />}
              {mode === 'login' ? (login.isPending ? 'Signing in…' : 'Sign in') : (recover.isPending ? 'Resetting…' : 'Reset password')}
            </button>
            <button type="button" onClick={() => { setMode(mode === 'login' ? 'recover' : 'login'); setError(null); }}
              className="w-full text-xs text-slate-500 hover:text-[#1F4E79] flex items-center justify-center gap-1 pt-1">
              <LifeBuoy className="w-3.5 h-3.5" />
              {mode === 'login' ? 'Forgot the admin password? Use the recovery code' : 'Back to sign in'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
