import { useState } from 'react';
import { Users, UserPlus, Copy, LogOut, KeyRound } from 'lucide-react';
import { ROLE_HELP, ROLE_LABELS, useCreateUser, useUpdateUser, useUsers } from '../hooks/useAdmin';
import type { AppUser, Role } from '../hooks/useAdmin';
import { useChangePassword, useCurrentUser, useLogout } from '../hooks/useAuth';
import { errorMessage, setSession } from '../api/client';
import { useToast } from '../hooks/useToast';
import { useQueryClient } from '@tanstack/react-query';

const input = 'px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-[#1F4E79]/30';
const ROLES: Role[] = ['admin', 'reviewer', 'entry', 'auditor'];

/** Settings → Users: turn on logins, add people with roles, recovery code. */
export default function UsersPanel() {
  const me = useCurrentUser();
  const isAdmin = me.role === 'admin';
  const { data: users } = useUsers(isAdmin);
  const create = useCreateUser();
  const qc = useQueryClient();
  const { addToast } = useToast();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<Role>(me.loginsEnabled ? 'entry' : 'admin');
  const [recovery, setRecovery] = useState<string | null>(null);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    create.mutate({ username: username.trim(), password, role: me.loginsEnabled ? role : 'admin' }, {
      onSuccess: (res) => {
        setUsername(''); setPassword('');
        if (res.session) {
          // The first user: logins are now on and we're signed in as them.
          setSession(res.session);
          void qc.invalidateQueries({ queryKey: ['auth-status'] });
        }
        if (res.recovery_code) setRecovery(res.recovery_code);
        addToast('User added', 'success');
      },
      onError: (err) => addToast(errorMessage(err, 'Could not add user'), 'error'),
    });
  };

  return (
    <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-100">
        <h3 className="font-bold text-slate-800 text-sm flex items-center gap-2"><Users className="w-4 h-4 text-[#1F4E79]" />Users &amp; roles</h3>
        <p className="text-xs text-slate-500 mt-1">
          {me.loginsEnabled
            ? <>Signed in as <b>{me.username}</b> ({ROLE_LABELS[me.role]}). Every change is recorded under the person who made it.</>
            : 'Anyone using this PC can do everything. Add an admin account to turn on sign-in, then add people with limited roles.'}
        </p>
      </div>

      {recovery && (
        <div className="px-5 py-4 bg-amber-50 border-b border-amber-200 text-sm text-amber-900 space-y-2">
          <p><b>Write down this recovery code now.</b> It's the only way back in if the admin password is forgotten, and it won't be shown again.</p>
          <div className="flex items-center gap-2">
            <code className="font-mono bg-white border border-amber-200 rounded px-3 py-1.5 select-all">{recovery}</code>
            <button onClick={() => void navigator.clipboard.writeText(recovery)} className="p-1.5 hover:bg-amber-100 rounded" title="Copy"><Copy className="w-4 h-4" /></button>
            <button onClick={() => setRecovery(null)} className="ml-auto text-xs font-medium underline">I've saved it</button>
          </div>
        </div>
      )}

      {me.loginsEnabled && <MyAccount />}

      {isAdmin && users && users.length > 0 && (
        <ul className="divide-y divide-slate-100">
          {users.map((u) => <UserRow key={u.id} u={u} self={u.username === me.username} />)}
        </ul>
      )}

      {isAdmin && (
        <form onSubmit={submit} className="px-5 py-4 bg-slate-50 border-t border-slate-100 flex flex-wrap items-end gap-3">
          <label className="text-xs text-slate-600 flex flex-col gap-1">
            Username
            <input value={username} onChange={(e) => setUsername(e.target.value)} required className={`${input} w-40`} autoComplete="off" />
          </label>
          <label className="text-xs text-slate-600 flex flex-col gap-1">
            Password (8+ characters)
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8}
              className={`${input} w-44`} autoComplete="new-password" />
          </label>
          {me.loginsEnabled && (
            <label className="text-xs text-slate-600 flex flex-col gap-1">
              Role
              <select value={role} onChange={(e) => setRole(e.target.value as Role)} className={input} title={ROLE_HELP[role]}>
                {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
              </select>
            </label>
          )}
          <button type="submit" disabled={create.isPending}
            className="px-4 py-2 bg-[#1F4E79] text-white text-sm font-medium rounded-lg hover:bg-[#173d5f] disabled:opacity-50 flex items-center gap-1.5">
            <UserPlus className="w-4 h-4" />{me.loginsEnabled ? 'Add user' : 'Create admin & turn on sign-in'}
          </button>
          {me.loginsEnabled && <p className="basis-full text-xs text-slate-500">{ROLE_LABELS[role]}: {ROLE_HELP[role]}</p>}
        </form>
      )}
    </div>
  );
}

function UserRow({ u, self }: { u: AppUser; self: boolean }) {
  const update = useUpdateUser();
  const { addToast } = useToast();
  const [resetting, setResetting] = useState(false);
  const [pw, setPw] = useState('');
  const onErr = (err: unknown) => addToast(errorMessage(err, 'Could not update user'), 'error');

  return (
    <li className="px-5 py-3 flex flex-wrap items-center gap-3 text-sm">
      <div className="min-w-0 flex-1">
        <div className={`font-medium ${u.active ? 'text-slate-800' : 'text-slate-400 line-through'}`}>{u.username}{self && <span className="text-xs text-slate-400 font-normal"> (you)</span>}</div>
        <div className="text-xs text-slate-400">{u.last_login_at ? `Last sign-in ${new Date(u.last_login_at).toLocaleString()}` : 'Never signed in'}</div>
      </div>
      <select value={u.role} disabled={update.isPending}
        onChange={(e) => update.mutate({ id: u.id, role: e.target.value as Role }, { onError: onErr })}
        className="border border-slate-200 rounded-lg px-2 py-1.5 text-sm bg-white">
        {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
      </select>
      {resetting ? (
        <form className="flex items-center gap-1.5" onSubmit={(e) => {
          e.preventDefault();
          update.mutate({ id: u.id, password: pw }, {
            onSuccess: () => { setResetting(false); setPw(''); addToast('Password changed', 'success'); },
            onError: onErr,
          });
        }}>
          <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="New password" minLength={8} required
            className="border border-slate-300 rounded-lg px-2 py-1.5 text-sm w-36" autoComplete="new-password" />
          <button className="text-xs font-medium text-[#1F4E79]">Save</button>
          <button type="button" onClick={() => setResetting(false)} className="text-xs text-slate-500">Cancel</button>
        </form>
      ) : (
        <button onClick={() => setResetting(true)} className="text-xs font-medium text-slate-600 hover:text-[#1F4E79] flex items-center gap-1">
          <KeyRound className="w-3.5 h-3.5" />Reset password
        </button>
      )}
      {!self && (
        <button onClick={() => update.mutate({ id: u.id, active: !u.active }, { onError: onErr })}
          className={`text-xs font-medium ${u.active ? 'text-red-600' : 'text-green-700'}`}>
          {u.active ? 'Disable' : 'Enable'}
        </button>
      )}
    </li>
  );
}

function MyAccount() {
  const change = useChangePassword();
  const logout = useLogout();
  const { addToast } = useToast();
  const [open, setOpen] = useState(false);
  const [cur, setCur] = useState('');
  const [next, setNext] = useState('');
  return (
    <div className="px-5 py-3 border-b border-slate-100 flex flex-wrap items-center gap-3 text-sm">
      {open ? (
        <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => {
          e.preventDefault();
          change.mutate({ current_password: cur, new_password: next }, {
            onSuccess: (r) => {
              const s = (r as { session?: string }).session;
              if (s) setSession(s);
              setOpen(false); setCur(''); setNext('');
              addToast('Password changed', 'success');
            },
            onError: (err) => addToast(errorMessage(err, 'Could not change password'), 'error'),
          });
        }}>
          <input type="password" placeholder="Current password" value={cur} onChange={(e) => setCur(e.target.value)} required className={`${input} w-40 py-1.5`} autoComplete="current-password" />
          <input type="password" placeholder="New password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={8} className={`${input} w-40 py-1.5`} autoComplete="new-password" />
          <button className="text-xs font-medium text-[#1F4E79]">Save</button>
          <button type="button" onClick={() => setOpen(false)} className="text-xs text-slate-500">Cancel</button>
        </form>
      ) : (
        <button onClick={() => setOpen(true)} className="text-xs font-medium text-slate-600 hover:text-[#1F4E79] flex items-center gap-1">
          <KeyRound className="w-3.5 h-3.5" />Change my password
        </button>
      )}
      <button onClick={() => logout.mutate()} className="ml-auto text-xs font-medium text-slate-600 hover:text-red-600 flex items-center gap-1">
        <LogOut className="w-3.5 h-3.5" />Sign out
      </button>
    </div>
  );
}
