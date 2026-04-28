import React, { useEffect, useState } from 'react';
import { Link, useOutletContext } from 'react-router-dom';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { api } from '../lib/api';

function actionLabel(type) {
  if (type === 'google.gmail.send') return 'Send Gmail';
  if (type === 'google.calendar.create_event') return 'Create calendar event';
  if (type === 'email.send') return 'Send email';
  return 'Workspace action';
}

function payloadSummary(row) {
  try {
    const data = JSON.parse(row.action_payload_json || '{}');
    if (row.action_type === 'google.gmail.send' || row.action_type === 'email.send') {
      return `To ${data.to || 'recipient'} — ${data.subject || 'No subject'}`;
    }
    if (row.action_type === 'google.calendar.create_event') {
      return `${data.summary || 'Event'} (${data.start_iso ? new Date(data.start_iso).toLocaleString() : 'time not set'})`;
    }
  } catch {
    // Fall through to generic summary.
  }
  return 'Request details available in audit history';
}

export function ApprovalsPage() {
  const { me } = useOutletContext() || {};
  const isSupervisor = me && ['admin', 'manager'].includes(me.role);
  const [rows, setRows] = useState([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [success, setSuccess] = useState('');
  const [executingId, setExecutingId] = useState(null);
  const [confirmState, setConfirmState] = useState(null);

  async function load() {
    setLoading(true);
    setError('');
    try {
      const data = await api.approvals.list('', 200);
      setRows(data);
    } catch (e) {
      setError(e.message || 'Failed to load approvals');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function createDemoRequest() {
    setCreating(true);
    setError('');
    try {
      await api.approvals.create(
        'email.send',
        {
          to: 'team@example.com',
          subject: 'Quarterly update draft',
          body: 'Hello team, here is the draft quarterly update for review.',
        },
        'Demo request created from frontend'
      );
      await load();
    } catch (e) {
      setError(e.message || 'Failed to create request');
    } finally {
      setCreating(false);
    }
  }

  async function approveNow(id) {
    try {
      setSuccess('');
      await api.approvals.approve(id, 'Human-approved from UI');
      await load();
    } catch (e) {
      setError(e.message || 'Approve failed');
    }
  }

  async function rejectNow(id) {
    try {
      setSuccess('');
      await api.approvals.reject(id, 'Rejected from UI');
      await load();
    } catch (e) {
      setError(e.message || 'Reject failed');
    }
  }

  function approve(id) {
    setConfirmState({
      title: 'Approve this request?',
      message: 'Confirm this workplace action should proceed.',
      confirmText: 'Human approve',
      onConfirm: () => approveNow(id),
    });
  }

  function reject(id) {
    setConfirmState({
      title: 'Reject this request?',
      message: 'This will mark the request as rejected.',
      confirmText: 'Reject',
      danger: true,
      onConfirm: () => rejectNow(id),
    });
  }

  async function executeGoogle(r) {
    if (!r?.action_type?.startsWith('google.')) return;
    setError('');
    setSuccess('');
    setExecutingId(r.id);
    try {
      if (r.action_type === 'google.calendar.create_event') {
        await api.google.calendar.executeApproved(r.id);
      } else if (r.action_type === 'google.gmail.send') {
        await api.google.gmail.executeApproved(r.id);
      } else {
        throw new Error(`No runner wired for ${r.action_type}`);
      }
      setSuccess('Google action completed successfully.');
      await load();
    } catch (e) {
      setError(e.message || 'Google execute failed');
    } finally {
      setExecutingId(null);
    }
  }

  return (
    <div className="approvalPage">
      <div className="pageTitle">
        <h2>Approval requests</h2>
        <div style={{ display: 'flex', gap: 8 }}>
          <Link className="btn" to="/email">
            Compose email
          </Link>
        </div>
      </div>

      <div className="muted" style={{ marginBottom: 12 }}>
      </div>

      {loading ? <div className="muted">Loading…</div> : null}
      {error ? <div className="error">{error}</div> : null}
      {success ? <div className="successBanner">{success}</div> : null}

      <div className="tableWrap approvalTableWrap">
        <table className="table">
          <thead>
            <tr>
              <th>Created</th>
              <th>Requester</th>
              <th>Action</th>
              <th>Status</th>
              <th>Details</th>
              <th>Review</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const canReview = isSupervisor || (me && r.requested_by_user_id === me.id);
              const canRun = canReview;
              return (
              <tr key={r.id}>
                <td>{new Date(r.created_at).toLocaleString()}</td>
                <td>User {r.requested_by_user_id}</td>
                <td>{actionLabel(r.action_type)}</td>
                <td>{r.status}</td>
                <td>{payloadSummary(r)}</td>
                <td>
                  {r.status === 'pending' && canReview ? (
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                      <button className="btn" onClick={() => approve(r.id)}>
                        Human approve
                      </button>
                      <button className="btn" onClick={() => reject(r.id)}>
                        Reject
                      </button>
                    </div>
                  ) : r.status === 'pending' ? (
                    <span className="muted">Awaiting requester/admin</span>
                  ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      <span className="muted">
                        {r.reviewed_by_user_id ? `Reviewed by user ${r.reviewed_by_user_id}` : '—'}
                      </span>
                      {r.status === 'approved' &&
                      canRun &&
                      r.action_type &&
                      r.action_type.startsWith('google.') &&
                      (r.action_type === 'google.calendar.create_event' || r.action_type === 'google.gmail.send') ? (
                        <button
                          type="button"
                          className="btn primary"
                          disabled={executingId === r.id}
                          onClick={() => executeGoogle(r)}
                        >
                          {executingId === r.id ? 'Running…' : 'Run in Google'}
                        </button>
                      ) : null}
                    </div>
                  )}
                </td>
              </tr>
              );
            })}

            {rows.length === 0 && !loading ? (
              <tr>
                <td colSpan={6} className="muted">
                  No approval requests yet.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
      <ConfirmDialog
        open={Boolean(confirmState)}
        title={confirmState?.title}
        message={confirmState?.message}
        confirmText={confirmState?.confirmText}
        danger={confirmState?.danger}
        onCancel={() => setConfirmState(null)}
        onConfirm={async () => {
          const action = confirmState?.onConfirm;
          setConfirmState(null);
          if (action) await action();
        }}
      />
    </div>
  );
}