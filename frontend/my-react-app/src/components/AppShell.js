import React, { useEffect, useState } from 'react';
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { api } from '../lib/api';

export function AppShell() {
  const [me, setMe] = useState(null);
  const [error, setError] = useState('');
  const [theme, setTheme] = useState(() => localStorage.getItem('theme') || 'dark');
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('theme', theme);
  }, [theme]);

  useEffect(() => {
    let mounted = true;
    api.auth
      .me()
      .then((u) => mounted && setMe(u))
      .catch((e) => {
        if (!mounted) return;
        // Stale token (e.g. backend restarted, different JWT_SECRET) passes RequireAuth
        // because localStorage still has a string — clear it and send user to sign in.
        if (e.status === 401) {
          api.auth.logout();
          navigate('/login', { replace: true, state: { from: location.pathname } });
          return;
        }
        setError(e.message || 'Session expired');
      });

    return () => {
      mounted = false;
    };
  }, [navigate, location.pathname]);

  function logout() {
    api.auth.logout();
    navigate('/login');
  }

  function goBack() {
    if (window.history.length > 1) {
      navigate(-1);
      return;
    }
    navigate('/');
  }

  return (
    <div className="shell">
      <div className="topbar">
        {location.pathname !== '/' ? (
          <button className="btn backButton" onClick={goBack} aria-label="Go back">
            ←
          </button>
        ) : null}
        <Link className="brand" to="/">
          Vaulta
        </Link>
        <div className="spacer" />
        <button
          className="btn themeToggle"
          onClick={() => setTheme((current) => (current === 'dark' ? 'light' : 'dark'))}
        >
          {theme === 'dark' ? 'Light mode' : 'Dark mode'}
        </button>
        {me ? (
          <div className="me">
            <span className="pill">{me.role}</span>
            <span className="muted">{me.email}</span>
            <button className="btn" onClick={logout}>
              Log out
            </button>
          </div>
        ) : (
          <div className="muted">{error ? error : 'Loading…'}</div>
        )}
      </div>

      <div className="layout">
        <main key={location.pathname} className="content pageTransition">
          <Outlet context={{ me }} />
        </main>
      </div>
    </div>
  );
}