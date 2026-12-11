import { Link, Outlet, NavLink, useLocation, useNavigate } from 'react-router-dom';

export default function Layout() {
  const navigate = useNavigate();
  const location = useLocation();

  const handleLogout = () => {
    // Add your logout logic here (e.g., clearing tokens)
    navigate('/');
  };

  const menuItems = [
    { name: 'Trial Balance', path: '/finance/trial-balance', icon: 'TB' },
    { name: 'Student Fee Register', path: '/finance/fee-register', icon: 'FR' },
    { name: 'General Ledger', path: '/finance/general-ledger', icon: 'GL' },
    { name: 'Cashbook', path: '/finance/cashbook', icon: 'CB' },
  ];
  const currentPage = menuItems.find((item) => item.path === location.pathname);

  return (
    <div className="account-layout">
      <aside className="account-sidebar">
        <Link className="account-brand" to="/" aria-label="Umoja School Accounts home">
          <span className="account-brand-mark">U</span>
          <span>
            <strong>UMOJA</strong>
            <small>SCHOOL ACCOUNTS</small>
          </span>
        </Link>

        <div className="account-nav-label">WORKSPACE</div>
        <nav className="account-nav" aria-label="Accounts navigation">
          {menuItems.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              className={({ isActive }) => `account-nav-link${isActive ? ' is-active' : ''}`}
            >
              <span className="account-nav-icon" aria-hidden="true">{item.icon}</span>
              <span>{item.name}</span>
              <span className="account-nav-arrow" aria-hidden="true">›</span>
            </NavLink>
          ))}
        </nav>

        <div className="account-sidebar-bottom">
          <div className="account-sidebar-note">
            <span className="account-sidebar-note-dot" />
            <span>School finance workspace</span>
          </div>
          <button type="button" onClick={handleLogout} className="account-logout">
            <span aria-hidden="true">↗</span> Sign out
          </button>
        </div>
      </aside>

      <div className="account-main">
        <header className="account-topbar">
          <div>
            <span className="account-topbar-kicker">Umoja Senior School</span>
            <span className="account-topbar-divider">/</span>
            <span>{currentPage?.name || 'Accounts'}</span>
          </div>
          <span className="account-topbar-date">
            <span className="account-topbar-dot" />
            {new Date().toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })}
          </span>
        </header>
        <main className="account-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}