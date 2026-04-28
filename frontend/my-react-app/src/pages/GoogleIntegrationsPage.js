import React, { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../lib/api';

export function GoogleIntegrationsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [connected, setConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [banner, setBanner] = useState('');
  const [missingScopes, setMissingScopes] = useState([]);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const s = await api.google.oauthStatus();
      setConnected(!!s.connected);
      setMissingScopes(Array.isArray(s.missing_scopes) ? s.missing_scopes : []);
    } catch (e) {
      setError(e.message || 'Failed to load Google status');
      setConnected(false);
      setMissingScopes([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (searchParams.get('google_connected') === '1') {
      setBanner('Google account connected. You can use Calendar, Gmail, and Sheets features.');
      const next = new URLSearchParams(searchParams);
      next.delete('google_connected');
      setSearchParams(next, { replace: true });
      refresh();
    }
    const ge = searchParams.get('google_error');
    if (ge) {
      setError(`Google: ${decodeURIComponent(ge)}`);
      const next = new URLSearchParams(searchParams);
      next.delete('google_error');
      setSearchParams(next, { replace: true });
    }
  }, [searchParams, setSearchParams, refresh]);

  async function connect() {
    setBusy(true);
    setError('');
    setBanner('');
    try {
      const res = await api.google.oauthConnectUrl('/integrations/google');
      const url = res && res.url;
      if (!url) {
        throw new Error('No Google authorization URL returned from the API.');
      }
      // Google sends the browser to oauth_callback on your machine — not through the CRA proxy.
      const cb = res.oauth_callback;
      if (cb) {
        let origin;
        try {
          origin = new URL(cb).origin;
        } catch {
          origin = null;
        }
        if (origin) {
          try {
            const probe = await fetch(`${origin}/api/health`, { method: 'GET' });
            if (!probe.ok) {
              throw new Error(
                `API at ${origin} returned HTTP ${probe.status}. Google must redirect there after sign-in.`
              );
            }
          } catch (probeErr) {
            const msg =
              probeErr && probeErr.message
                ? probeErr.message
                : 'Could not reach your API where Google will send you after sign-in.';
            throw new Error(
              `${msg} Start the backend (e.g. uvicorn on port 8001) so ${origin} responds, ` +
                `and in Google Cloud Console add this exact Authorized redirect URI: ${cb}`
            );
          }
        }
      }
      window.location.href = url;
    } catch (e) {
      setError(e.message || 'Could not start Google sign-in');
      setBusy(false);
    }
  }

  async function disconnect() {
    setBusy(true);
    setError('');
    setBanner('');
    try {
      await api.google.oauthDisconnect();
      setConnected(false);
      setBanner('Disconnected Google.');
    } catch (e) {
      setError(e.message || 'Disconnect failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="googlePage">
      <div className="pageTitle">
        <h2>Google Workspace</h2>
        <div style={{ display: 'flex', gap: 8 }}>
          <Link className="btn" to="/calendar">
            Calendar
          </Link>
          <Link className="btn" to="/sheets">
            Sheets
          </Link>
          <Link className="btn" to="/email">
            Email
          </Link>
        </div>
      </div>

      <p className="muted googleIntro">
        Connect once to use Google Calendar, Gmail, and Google Sheets through this app.
      </p>

      {banner ? <div className="successBanner">{banner}</div> : null}
      {error ? <div className="error">{error}</div> : null}
      {connected && missingScopes.length ? (
        <div className="error" style={{ marginBottom: 12 }}>
          <strong>Some Google permissions are missing.</strong> Disconnect, then Connect Google again and accept every
          requested permission.
        </div>
      ) : null}

      <div className="docCard googleCard">
        <h3>Connection</h3>
        {loading ? <div className="muted">Loading…</div> : null}
        {!loading ? (
          <div className="form">
            <p className="googleStatus">
              Status:{' '}
              <strong>{connected ? 'Connected' : 'Not connected'}</strong>
            </p>
            <div className="googleActions">
              <button type="button" className="btn primary" onClick={connect} disabled={busy || connected}>
                {busy ? 'Redirecting…' : 'Connect Google'}
              </button>
              <button type="button" className="btn" onClick={disconnect} disabled={busy || !connected}>
                Disconnect
              </button>
            </div>
            <p className="muted small" style={{ marginBottom: 0 }}>
              If connection fails, check that the Google Cloud OAuth setup uses the same redirect address as this app.
            </p>
          </div>
        ) : null}
      </div>
    </div>
  );
}
