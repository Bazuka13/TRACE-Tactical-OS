import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, type OrgRef, type Role } from '../api';
import { can, useAuth } from '../auth';
import { ErrorBox, Loading, Spinner } from '../components/ui';

interface Member {
  user_id: string;
  email: string;
  display_name: string;
  role: Role;
}
const ROLES: { value: Role; label: string; help: string }[] = [
  { value: 'owner', label: 'Owner', help: 'everything, including members' },
  { value: 'analyst', label: 'Analyst', help: 'upload and analyse' },
  { value: 'player', label: 'Player', help: 'view' },
  { value: 'broadcaster', label: 'Broadcaster', help: 'view' },
];

export function Settings() {
  const { org } = useAuth();
  return (
    <>
      <h1>Settings</h1>
      <div className="grid two">
        {org ? <Members org={org} /> : null}
        <div className="grid" style={{ gap: 16, alignContent: 'start' }}>
          <Password />
          <NewOrg />
        </div>
      </div>
    </>
  );
}

function Members({ org }: { org: OrgRef }) {
  const { me } = useAuth();
  const qc = useQueryClient();
  const key = ['members', org.slug];
  const members = useQuery({ queryKey: key, queryFn: () => api<{ members: Member[] }>('/api/v1/org/members') });
  const manage = can.manage(org);
  const change = useMutation({
    mutationFn: (v: { id: string; role?: Role; remove?: boolean }) =>
      v.remove
        ? api<{ members: Member[] }>(`/api/v1/org/members/${v.id}`, { method: 'DELETE' })
        : api<{ members: Member[] }>(`/api/v1/org/members/${v.id}`, { method: 'PATCH', json: { role: v.role } }),
    onSuccess: (d) => qc.setQueryData(key, d),
  });
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('player');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const add = useMutation({
    mutationFn: () =>
      api<{ members: Member[] }>('/api/v1/org/members', {
        method: 'POST',
        json: { email, role, password: password || null, display_name: name },
      }),
    onSuccess: (d) => {
      qc.setQueryData(key, d);
      setEmail('');
      setPassword('');
      setName('');
    },
  });

  return (
    <div className="card grid" style={{ gap: 14, alignContent: 'start' }}>
      <h2>{org.name} · members</h2>
      {members.isLoading ? <Loading /> : null}
      <ErrorBox error={members.error || change.error} />
      <table>
        <tbody>
          {members.data?.members.map((m) => (
            <tr key={m.user_id}>
              <td>
                {m.display_name || m.email}
                <div className="faint">{m.email}</div>
              </td>
              <td>
                {manage ? (
                  <select
                    value={m.role}
                    disabled={change.isPending}
                    onChange={(e) => change.mutate({ id: m.user_id, role: e.target.value as Role })}
                  >
                    {ROLES.map((r) => (
                      <option key={r.value} value={r.value}>
                        {r.label}
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="badge">{m.role}</span>
                )}
              </td>
              <td>
                {manage && m.user_id !== me?.user.id ? (
                  <button
                    className="small danger"
                    disabled={change.isPending}
                    onClick={() => {
                      if (confirm(`Remove ${m.email} from ${org.name}?`)) change.mutate({ id: m.user_id, remove: true });
                    }}
                  >
                    Remove
                  </button>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {manage ? (
        <form
          className="stack"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <h3>Add a member</h3>
          <label>
            Email
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label>
            Role
            <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
              {ROLES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label} — {r.help}
                </option>
              ))}
            </select>
          </label>
          <label>
            Name (new accounts)
            <input value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            Initial password (only when the person has no TRACE account yet)
            <input type="password" autoComplete="new-password" minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          <ErrorBox error={add.error} />
          <button className="primary" type="submit" disabled={add.isPending}>
            {add.isPending ? <Spinner /> : null} Add member
          </button>
        </form>
      ) : null}
    </div>
  );
}

function Password() {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const m = useMutation({
    mutationFn: () => api('/api/v1/auth/password', { method: 'POST', json: { current, new: next } }),
    onSuccess: () => {
      setCurrent('');
      setNext('');
    },
  });
  return (
    <form
      className="card stack"
      onSubmit={(e) => {
        e.preventDefault();
        m.mutate();
      }}
    >
      <h2>Password</h2>
      <label>
        Current password
        <input type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
      </label>
      <label>
        New password (10+ characters)
        <input type="password" autoComplete="new-password" required minLength={10} value={next} onChange={(e) => setNext(e.target.value)} />
      </label>
      <ErrorBox error={m.error} />
      {m.isSuccess ? <span className="dim">Password changed. Other devices were signed out.</span> : null}
      <button type="submit" disabled={m.isPending}>
        Change password
      </button>
    </form>
  );
}

function NewOrg() {
  const { switchOrg, refresh } = useAuth();
  const [name, setName] = useState('');
  const m = useMutation({
    mutationFn: () => api<OrgRef>('/api/v1/orgs', { method: 'POST', json: { name } }),
    onSuccess: (o) => {
      setName('');
      refresh();
      switchOrg(o.slug);
    },
  });
  return (
    <form
      className="card stack"
      onSubmit={(e) => {
        e.preventDefault();
        m.mutate();
      }}
    >
      <h2>New organisation</h2>
      <span className="dim">For a second team or a separate workspace. You become its owner.</span>
      <label>
        Name
        <input required value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <ErrorBox error={m.error} />
      <button type="submit" disabled={m.isPending}>
        Create
      </button>
    </form>
  );
}
