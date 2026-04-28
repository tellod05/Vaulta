import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../lib/api';

export function CalendarPage() {
  const [connected, setConnected] = useState(false);
  const [calendars, setCalendars] = useState([]);
  const [calendarId, setCalendarId] = useState('primary');
  const [summary, setSummary] = useState('');
  const [description, setDescription] = useState('');
  const [startLocal, setStartLocal] = useState('');
  const [endLocal, setEndLocal] = useState('');
  const [attendees, setAttendees] = useState('');
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [eventLink, setEventLink] = useState('');
  const [calendarScopeNote, setCalendarScopeNote] = useState('');

  async function checkGoogle() {
    try {
      const s = await api.google.oauthStatus();
      setConnected(!!s.connected);
      return !!s.connected;
    } catch (e) {
      setConnected(false);
      setError(e.message || 'Could not verify Google connection');
      return false;
    }
  }

  async function loadCalendars() {
    try {
      const list = await api.google.calendar.listCalendars();
      const items = Array.isArray(list) ? list : [];
      setError('');
      setCalendars(items);
      const note = items.find((c) => c.scope_note)?.scope_note || '';
      setCalendarScopeNote(note);
      const primary = items.find((c) => c.primary);
      if (primary?.id) setCalendarId(primary.id);
    } catch (e) {
      setCalendars([]);
      setCalendarScopeNote('');
      setCalendarId('primary');
      setError(e.message || 'Could not load calendars');
    }
  }

  useEffect(() => {
    let mounted = true;
    (async () => {
      setLoading(true);
      setError('');
      const ok = await checkGoogle();
      if (mounted && ok) await loadCalendars();
      if (mounted) setLoading(false);
    })();
    return () => {
      mounted = false;
    };
  }, []);

  async function createEvent() {
    setError('');
    setSuccess('');
    setEventLink('');
    try {
      if (!startLocal || !endLocal) {
        throw new Error('Start and end date/time are required');
      }
      const startIso = new Date(startLocal).toISOString();
      const endIso = new Date(endLocal).toISOString();
      setSubmitting(true);
      const att = attendees
        .split(/[,;\n]/)
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await api.google.calendar.createEvent({
        calendar_id: calendarId,
        summary,
        description,
        start_iso: startIso,
        end_iso: endIso,
        attendees: att,
      });
      const link = res?.result?.htmlLink;
      setSuccess('Calendar event created.');
      setEventLink(link || '');
    } catch (e) {
      setError(e.message || 'Request failed');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div>
      <div className="pageTitle">
        <h2>Google Calendar</h2>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <Link className="btn" to="/integrations/google">
            Google connection
          </Link>
          {connected ? (
            <button type="button" className="btn" onClick={() => loadCalendars()} disabled={loading}>
              Refresh calendars
            </button>
          ) : null}
        </div>
      </div>

      {!connected ? (
        <p className="muted">
          Connect Google first on the{' '}
          <Link to="/integrations/google">Google Workspace</Link> page.
        </p>
      ) : null}

      {loading ? <div className="muted">Loading…</div> : null}
      {error ? <div className="error">{error}</div> : null}
      {calendarScopeNote ? (
        <div className="muted" style={{ marginBottom: 12, padding: 10, background: '#2a2419', borderRadius: 6 }}>
          {calendarScopeNote}
        </div>
      ) : null}
      {success ? (
        <div className="successBanner">
          {success}
          {eventLink ? (
            <>
              {' '}
              <a href={eventLink} target="_blank" rel="noreferrer">
                Open in Google Calendar
              </a>
            </>
          ) : null}
        </div>
      ) : null}

      {connected && !loading ? (
        <div className="docCard">
          <h3 style={{ margin: '0 0 12px', fontSize: 15 }}></h3>
          <div className="form">
            <label>
              <div className="label">Calendar</div>
              <select value={calendarId} onChange={(e) => setCalendarId(e.target.value)}>
                {calendars.length === 0 ? (
                  <option value="primary">Primary calendar</option>
                ) : null}
                {calendars.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.summary || c.id}
                    {c.primary ? ' (primary)' : ''}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <div className="label">Title</div>
              <input value={summary} onChange={(e) => setSummary(e.target.value)} />
            </label>
            <label>
              <div className="label">Description</div>
              <textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
            </label>
            <label>
              <div className="label">Start (local)</div>
              <input type="datetime-local" value={startLocal} onChange={(e) => setStartLocal(e.target.value)} />
            </label>
            <label>
              <div className="label">End (local)</div>
              <input type="datetime-local" value={endLocal} onChange={(e) => setEndLocal(e.target.value)} />
            </label>
            <label>
              <div className="label">Attendees (comma-separated emails)</div>
              <input
                value={attendees}
                onChange={(e) => setAttendees(e.target.value)}
                placeholder="alice@example.com, bob@example.com"
              />
            </label>
            <button type="button" className="btn primary" onClick={createEvent} disabled={submitting}>
              {submitting ? 'Creating…' : 'Create event'}
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
