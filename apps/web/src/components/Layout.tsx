import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth';

export function Layout() {
  const { me, org, switchOrg, signOut } = useAuth();
  const nav = useNavigate();
  return (
    <div className="shell">
      <header className="topbar">
        <NavLink to="/" className="brand" aria-label="TRACE home">
          TRA<span>C</span>E
        </NavLink>
        <nav className="nav">
          <NavLink to="/" end>
            Matches
          </NavLink>
          <NavLink to="/scouting">Scouting</NavLink>
          <NavLink to="/settings">Settings</NavLink>
        </nav>
        <div className="spacer" />
        {me && me.orgs.length > 1 ? (
          <select
            aria-label="Organisation"
            value={org?.slug ?? ''}
            onChange={(e) => {
              switchOrg(e.target.value);
              nav('/');
            }}
          >
            {me.orgs.map((o) => (
              <option key={o.slug} value={o.slug}>
                {o.name}
              </option>
            ))}
          </select>
        ) : (
          <span className="dim">{org?.name}</span>
        )}
        {org ? <span className="badge">{org.role}</span> : null}
        <span className="faint">{me?.user.display_name || me?.user.email}</span>
        <button
          className="ghost small"
          onClick={async () => {
            await signOut();
            nav('/signin');
          }}
        >
          Sign out
        </button>
      </header>
      {me && me.orgs.length === 0 ? (
        <main className="page">
          <div className="notice">You are not a member of any organisation yet. Ask an owner to add you, or create one in Settings.</div>
          <Outlet />
        </main>
      ) : (
        <main className="page">
          <Outlet />
        </main>
      )}
    </div>
  );
}
