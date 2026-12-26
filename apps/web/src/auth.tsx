import { createContext, useContext, type ReactNode } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, activeOrg, api, setActiveOrg, type Me, type OrgRef } from './api';

interface AuthState {
  me: Me | null;
  loading: boolean;
  org: OrgRef | null;
  switchOrg: (slug: string) => void;
  signedIn: (me: Me) => void;
  signOut: () => Promise<void>;
  refresh: () => void;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return await api<Me>('/api/v1/auth/me');
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: 60_000,
    retry: false,
  });
  // Cached data of the previous user or organisation is dropped; the 'me' query itself stays
  // (removing it would detach this component from it).
  const dropData = () => qc.removeQueries({ predicate: (query) => query.queryKey[0] !== 'me' });
  const me = q.data ?? null;
  const wanted = activeOrg();
  const org = me ? me.orgs.find((o) => o.slug === wanted) ?? me.orgs[0] ?? null : null;
  if (org && org.slug !== wanted) setActiveOrg(org.slug);

  const state: AuthState = {
    me,
    loading: q.isLoading,
    org,
    switchOrg: (slug) => {
      setActiveOrg(slug);
      dropData();
      qc.invalidateQueries({ queryKey: ['me'] });
    },
    signedIn: (m) => {
      dropData();
      if (!m.orgs.some((o) => o.slug === activeOrg())) setActiveOrg(m.orgs[0]?.slug ?? null);
      qc.setQueryData(['me'], { user: m.user, orgs: m.orgs });
    },
    signOut: async () => {
      try {
        await api('/api/v1/auth/logout', { method: 'POST' });
      } finally {
        dropData();
        qc.setQueryData(['me'], null);
      }
    },
    refresh: () => qc.invalidateQueries({ queryKey: ['me'] }),
  };
  return <Ctx.Provider value={state}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const c = useContext(Ctx);
  if (!c) throw new Error('useAuth outside AuthProvider');
  return c;
}

export const can = {
  upload: (o: OrgRef | null) => o?.role === 'owner' || o?.role === 'analyst',
  manage: (o: OrgRef | null) => o?.role === 'owner',
};
