import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { api } from '../lib/api';

export function EmailPage() {
  const [to, setTo] = useState('it-support@example.com');
  const [subject, setSubject] = useState('VPN access request');
  const [body, setBody] = useState(
    'Hello,\n\nPlease grant VPN access for my workstation for the week of the off-site workshop.\n\nThanks,\n'
  );
  const [topic, setTopic] = useState('Request VPN access for a remote workshop week');
  const [loadingSuggest, setLoadingSuggest] = useState(false);
  const [loadingSubmit, setLoadingSubmit] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [confirmOpen, setConfirmOpen] = useState(false);

  async function suggestDraft() {
    setError('');
    setSuccess('');
    setLoadingSuggest(true);
    try {
      const d = await api.email.suggestDraft(topic);
      setTo(d.to);
      setSubject(d.subject);
      setBody(d.body);
      setSuccess('Draft filled from local model (Ollama). Review before sending.');
    } catch (e) {
      setError(e.message || 'Suggest failed');
    } finally {
      setLoadingSuggest(false);
    }
  }

  async function requestSendApproval() {
    setError('');
    setSuccess('');
    setConfirmOpen(true);
  }

  async function sendEmailNow() {
    setConfirmOpen(false);
    setLoadingSubmit(true);
    try {
      await api.google.gmail.sendNow({
        to: to.trim(),
        subject: subject.trim(),
        body: body.trim(),
      });
      setSuccess('Gmail sent successfully!');
    } catch (e) {
      setError(e.message || 'Request failed');
    } finally {
      setLoadingSubmit(false);
    }
  }

  return (
    <div>
      <div className="pageTitle">
        <h2>Email</h2>
        <div style={{ display: 'flex', gap: 8 }}>
          <Link className="btn" to="/integrations/google">
            Google connection
          </Link>
        </div>
      </div>

      
      <div className="docCard">
        <h3 style={{ margin: '0 0 12px', fontSize: 15 }}>AI draft from topic</h3>
        <div className="form" style={{ marginBottom: 16 }}>
          <label>
            <div className="label">Topic / instructions</div>
            <textarea rows={2} value={topic} onChange={(e) => setTopic(e.target.value)} />
          </label>
          <button type="button" className="btn" onClick={suggestDraft} disabled={loadingSuggest}>
            {loadingSuggest ? 'Asking Ollama…' : 'ask AI'}
          </button>
        </div>

        <h3 style={{ margin: '0 0 12px', fontSize: 15 }}>Compose</h3>
        <div className="form">
          <label>
            <div className="label">To (comma-separated for several recipients)</div>
            <input
              value={to}
              onChange={(e) => setTo(e.target.value)}
              placeholder="colleague@gmail.com, team@company.com"
            />
          </label>
          <label>
            <div className="label">Subject</div>
            <input value={subject} onChange={(e) => setSubject(e.target.value)} />
          </label>
          <label>
            <div className="label">Body</div>
            <textarea rows={8} value={body} onChange={(e) => setBody(e.target.value)} />
          </label>

          {error ? <div className="error">{error}</div> : null}
          {success ? <div className="successBanner">{success}</div> : null}

          <button type="button" className="btn primary" onClick={requestSendApproval} disabled={loadingSubmit}>
            {loadingSubmit ? 'Sending…' : 'Send email'}
          </button>
        </div>
      </div>
      <ConfirmDialog
        open={confirmOpen}
        title="Send this email?"
        message={`Confirm you want to send this Gmail to ${to.trim() || 'the selected recipient'}.`}
        confirmText="Send email"
        onConfirm={sendEmailNow}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
}
