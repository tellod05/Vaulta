import React, { useEffect, useState } from 'react';
import { api } from '../lib/api';

function actionLabel(action) {
  const labels = {
    'auth.login': 'User signed in',
    'google.gmail.send': 'Gmail sent',
    'google.calendar.create_event': 'Calendar event created',
    'google.sheets.update_values': 'Sheet updated',
    'google.sheets.agent_preview': 'Sheet edit previewed',
    'google.sheets.agent_apply': 'Sheet edit applied',
    'email.draft.suggest': 'Email draft generated',
    'chat.message': 'RAG question asked',
    'docs.upload': 'Document uploaded',
    'google.oauth.start': 'Google connection started',
    'google.oauth.complete': 'Google connected',
    'google.oauth.disconnect': 'Google disconnected',
    'approval.request.create': 'Approval request created',
    'approval.request.approve': 'Action approved',
    'approval.request.reject': 'Action rejected',
  };
  return labels[action] || 'Workspace activity';
}

function metaSummary(raw) {
  if (!raw) return '';
  try {
    const data = JSON.parse(raw);
    if (data.to) return `To ${data.to}`;
    if (data.event_id) return 'Calendar event saved';
    if (data.range) return `Range ${data.range}`;
    if (data.collection) return `Collection ${data.collection}`;
    if (data.chars) return `${data.chars} characters`;
    if (data.error) return 'Error details recorded';
  } catch {
    return '';
  }
  return 'Details recorded';
}

export function AuditLogsPage() {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    api.audit
      .list(200)
      .then((r) => mounted && setRows(r))
      .catch((e) => mounted && setError(e.message || 'Failed to load'))
      .finally(() => mounted && setLoading(false));
    return () => {
      mounted = false;
    };
  }, []);

  return (
    <div>
      <div className="pageTitle">
        <h2>Audit logs</h2>
        <div className="muted">Visible to admin/auditor only.</div>
      </div>

      {loading ? <div className="muted">Loading…</div> : null}
      {error ? <div className="error">{error}</div> : null}

      <div className="tableWrap">
        <table className="table">
          <thead>
            <tr>
              <th>Time</th>
              <th>User</th>
              <th>Action</th>
              <th>Outcome</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{new Date(r.created_at).toLocaleString()}</td>
                <td>{r.actor_user_id ? `User ${r.actor_user_id}` : '-'}</td>
                <td>{actionLabel(r.action)}</td>
                <td>{r.outcome}</td>
                <td>{metaSummary(r.metadata_json)}</td>
              </tr>
            ))}
            {rows.length === 0 && !loading ? (
              <tr>
                <td colSpan={5} className="muted">
                  No logs yet.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </div>
  );
}

