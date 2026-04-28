import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../lib/api';

function cleanSheetLink(value) {
  const raw = value.trim();
  const match = raw.match(/docs\.google\.com\/spreadsheets\/d\/([a-zA-Z0-9_-]+)/);
  if (!match) return value;
  return `https://docs.google.com/spreadsheets/d/${match[1]}/edit`;
}

export function SheetsPage() {
  const [connected, setConnected] = useState(false);
  const [googleEmail, setGoogleEmail] = useState('');
  const [sheetUrl, setSheetUrl] = useState('');
  const [loading, setLoading] = useState(true);
  const [checkingAccess, setCheckingAccess] = useState(false);
  const [sheetInfo, setSheetInfo] = useState(null);
  const [sheetInfoError, setSheetInfoError] = useState('');

  const [agentRange, setAgentRange] = useState('A1:Z200');
  const [agentInstruction, setAgentInstruction] = useState('Set Dana status to Approved');
  const [agentValueInputOption, setAgentValueInputOption] = useState('USER_ENTERED');
  const [agentPreviewing, setAgentPreviewing] = useState(false);
  const [agentApplying, setAgentApplying] = useState(false);
  const [agentError, setAgentError] = useState('');
  const [agentPreview, setAgentPreview] = useState(null);
  const [agentApplyResult, setAgentApplyResult] = useState(null);

  useEffect(() => {
    let mounted = true;
    (async () => {
      setLoading(true);
      try {
        const s = await api.google.oauthStatus();
        if (mounted) {
          setConnected(!!s.connected);
          setGoogleEmail(s.google_email || '');
        }
      } catch {
        if (mounted) {
          setConnected(false);
          setGoogleEmail('');
        }
      } finally {
        if (mounted) setLoading(false);
      }
    })();
    return () => {
      mounted = false;
    };
  }, []);

  async function checkSheetAccess() {
    setSheetInfo(null);
    setSheetInfoError('');
    setCheckingAccess(true);
    try {
      const data = await api.google.sheets.inspect({ sheet_url: sheetUrl.trim() });
      setSheetInfo(data);
    } catch (e) {
      setSheetInfoError(e.message || 'Could not check sheet access');
    } finally {
      setCheckingAccess(false);
    }
  }

  async function previewAgentEdit() {
    setAgentError('');
    setAgentPreview(null);
    setAgentApplyResult(null);
    setAgentPreviewing(true);
    try {
      const data = await api.google.sheets.agentPreview({
        sheet_url: sheetUrl.trim(),
        range: agentRange.trim() || 'A1:Z200',
        instruction: agentInstruction.trim(),
        value_input_option: agentValueInputOption,
      });
      setAgentPreview(data);
    } catch (e) {
      setAgentError(e.message || 'Could not preview changes');
    } finally {
      setAgentPreviewing(false);
    }
  }

  async function applyAgentEdit() {
    if (!agentPreview?.preview_id) return;
    setAgentError('');
    setAgentApplyResult(null);
    setAgentApplying(true);
    try {
      const data = await api.google.sheets.agentApply({ preview_id: agentPreview.preview_id });
      setAgentApplyResult(data);
      setAgentPreview(null);
    } catch (e) {
      setAgentError(e.message || 'Could not apply changes');
    } finally {
      setAgentApplying(false);
    }
  }

  return (
    <div>
      <div className="pageTitle">
        <h2>Google Sheets</h2>
        <Link className="btn" to="/integrations/google">
          Google connection
        </Link>
      </div>

      {!connected ? (
        <p className="muted">
          Connect Google on the <Link to="/integrations/google">Google Workspace</Link> page. If permissions changed,
          disconnect and connect again.
        </p>
      ) : null}

      {loading ? <div className="muted">Loading…</div> : null}

      {connected && !loading ? (
        <>
         
          {googleEmail ? (
            <p className="muted small" style={{ marginTop: 0 }}>
              Connected Google account: {googleEmail}. The sheet must be shared with this account as Editor.
            </p>
          ) : null}
          <div className="docCard" style={{ marginBottom: 16 }}>
            <h3 style={{ margin: '0 0 12px', fontSize: 15 }}>Agent edit</h3>
            <div className="form">
              <label>
                <div className="label">Sheet link</div>
                <input
                  value={sheetUrl}
                  onChange={(e) => setSheetUrl(cleanSheetLink(e.target.value))}
                  onBlur={(e) => setSheetUrl(cleanSheetLink(e.target.value))}
                  placeholder="Paste your Google Sheet link"
                />
              </label>
              <button
                type="button"
                className="btn"
                onClick={checkSheetAccess}
                disabled={checkingAccess || !sheetUrl.trim()}
              >
                {checkingAccess ? 'Checking…' : 'Check access & tabs'}
              </button>
              {sheetInfoError ? <div className="error">{sheetInfoError}</div> : null}
              {sheetInfo ? (
                <div className="successBanner">
                  Found <strong>{sheetInfo.title || 'spreadsheet'}</strong>. Tabs:{' '}
                  {(sheetInfo.tabs || []).map((t) => (
                    <span key={t.sheet_id} style={{ marginRight: 8 }}>
                      {t.title}
                    </span>
                  ))}
                  {(sheetInfo.warnings || []).length ? (
                    <div className="small" style={{ marginTop: 6 }}>
                      {sheetInfo.warnings.join(' ')}
                    </div>
                  ) : null}
                </div>
              ) : null}
              <label>
                <div className="label">Working range (A1 notation)</div>
                <input
                  value={agentRange}
                  onChange={(e) => setAgentRange(e.target.value)}
                  placeholder="A1:Z200 or Sheet1!A1:Z200"
                />
              </label>
              <label>
                <div className="label">Instruction</div>
                <textarea
                  rows={3}
                  value={agentInstruction}
                  onChange={(e) => setAgentInstruction(e.target.value)}
                  placeholder="Example: Set Dana's status to Approved"
                />
              </label>
              <label>
                <div className="label">How values are interpreted when applied</div>
                <select
                  value={agentValueInputOption}
                  onChange={(e) => setAgentValueInputOption(e.target.value)}
                  style={{ maxWidth: 360 }}
                >
                  <option value="USER_ENTERED">Normal input</option>
                  <option value="RAW">Plain text only</option>
                </select>
              </label>
              {agentError ? <div className="error">{agentError}</div> : null}
              {agentApplyResult ? (
                <div className="successBanner">Applied {agentApplyResult.updated_cells || 0} cell changes.</div>
              ) : null}
              <button
                type="button"
                className="btn primary"
                onClick={previewAgentEdit}
                disabled={agentPreviewing || !sheetUrl.trim() || !agentInstruction.trim()}
              >
                {agentPreviewing ? 'Preparing preview…' : 'Preview changes'}
              </button>
            </div>

            {agentPreview ? (
              <div style={{ marginTop: 16 }}>
                <h4 style={{ margin: '0 0 8px', fontSize: 14 }}>Preview</h4>
                <p className="muted small" style={{ marginTop: 0 }}>
                  Review the exact cells that will change before applying.
                </p>
                {agentPreview.warnings?.length ? (
                  <div className="error" style={{ marginBottom: 10 }}>
                    {agentPreview.warnings.join(' ')}
                  </div>
                ) : null}
                <div className="tableWrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Cell</th>
                        <th>Current</th>
                        <th>New</th>
                        <th>Reason</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(agentPreview.changes || []).map((c, idx) => (
                        <tr key={`${c.range}-${idx}`}>
                          <td>{c.range}</td>
                          <td>{String(c.current_value ?? '')}</td>
                          <td>{String(c.new_value ?? '')}</td>
                          <td className="small">{c.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <button
                  type="button"
                  className="btn primary"
                  style={{ marginTop: 12 }}
                  onClick={applyAgentEdit}
                  disabled={agentApplying || !agentPreview?.preview_id}
                >
                  {agentApplying ? 'Applying…' : 'Apply previewed changes'}
                </button>
              </div>
            ) : null}
          </div>

        </>
      ) : null}
    </div>
  );
}
