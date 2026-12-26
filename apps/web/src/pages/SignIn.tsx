import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api, type Me } from '../api';
import { useAuth } from '../auth';
import { ErrorBox, Spinner } from '../components/ui';

export function SignIn() {
  const { me, loading, signedIn } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const config = useQuery({ queryKey: ['auth-config'], queryFn: () => api<{ signup_open: boolean }>('/api/v1/auth/config') });
  const [mode, setMode] = useState<'signin' | 'signup' | null>(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [orgName, setOrgName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  if (loading || config.isLoading)
    return (
      <div className="auth-wrap">
        <Spinner />
      </div>
    );
  const from = (loc.state as { from?: string } | null)?.from || '/';
  if (me) return <Navigate to={from} replace />;

  const open = config.data?.signup_open ?? false;
  const current = mode ?? (open ? 'signup' : 'signin');

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res =
        current === 'signin'
          ? await api<Me>('/api/v1/auth/login', { method: 'POST', json: { email, password } })
          : await api<Me>('/api/v1/auth/signup', {
              method: 'POST',
              json: { email, password, display_name: name, org_name: orgName },
            });
      signedIn(res);
      nav(from, { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-wrap">
      <div className="auth-card">
        <div className="brand" aria-label="TRACE">
          TRA<span>C</span>E
        </div>
        <div className="card">
          <form className="stack" onSubmit={submit}>
            <h2>{current === 'signin' ? 'Sign in' : 'Create your team'}</h2>
            {current === 'signup' ? (
              <p className="dim" style={{ margin: 0 }}>
                The first account creates your organisation. You can add analysts and players afterwards.
              </p>
            ) : null}
            <label>
              Email
              <input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label>
              Password
              <input
                type="password"
                autoComplete={current === 'signin' ? 'current-password' : 'new-password'}
                required
                minLength={current === 'signup' ? 10 : undefined}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            {current === 'signup' ? (
              <>
                <label>
                  Your name
                  <input autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
                </label>
                <label>
                  Team / organisation name
                  <input required value={orgName} onChange={(e) => setOrgName(e.target.value)} />
                </label>
              </>
            ) : null}
            <ErrorBox error={error} />
            <button className="primary" type="submit" disabled={busy}>
              {busy ? <Spinner /> : null}
              {current === 'signin' ? 'Sign in' : 'Create account'}
            </button>
          </form>
        </div>
        {open ? (
          <button className="ghost" onClick={() => setMode(current === 'signin' ? 'signup' : 'signin')}>
            {current === 'signin' ? 'New here? Create an account' : 'Already have an account? Sign in'}
          </button>
        ) : (
          <p className="faint" style={{ textAlign: 'center', margin: 0 }}>
            Accounts are created by your organisation's owner.
          </p>
        )}
      </div>
    </div>
  );
}
