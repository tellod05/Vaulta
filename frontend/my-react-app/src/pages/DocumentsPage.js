import React, { useMemo, useState } from 'react';
import { Link, useOutletContext } from 'react-router-dom';
import { api } from '../lib/api';

export function DocumentsPage() {
  const { me } = useOutletContext() || {};
  const [collection, setCollection] = useState('public');
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [history, setHistory] = useState([]);

  const canUseRestricted = useMemo(
    () => me && ['admin', 'manager'].includes(me.role),
    [me]
  );

  async function onUpload(e) {
    e.preventDefault();
    setError('');
    if (!file) {
      setError('Choose a file (.pdf, .txt, or .md).');
      return;
    }
    setLoading(true);
    try {
      const res = await api.docs.upload(file, collection);
      setHistory((h) => [
        {
          id: Date.now(),
          source: res.source,
          collection,
          chunks: res.chunks_indexed,
          at: new Date().toISOString(),
        },
        ...h,
      ]);
      setFile(null);
      const input = document.getElementById('doc-file');
      if (input) input.value = '';
    } catch (err) {
      setError(err.message || 'Upload failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <div className="pageTitle">
        <h2>Documents</h2>
        <Link className="btn" to="/chat">
          Open chat
        </Link>
      </div>

      <p className="muted" style={{ marginTop: 0 }}>
        Upload internal files for RAG.{' '}
      </p>

      <div className="docCard">
        <form onSubmit={onUpload} className="form">
          <label>
            <div className="label">Collection</div>
            <select value={collection} onChange={(e) => setCollection(e.target.value)}>
              <option value="public">public</option>
              <option value="hr" disabled={!canUseRestricted}>
                hr {!canUseRestricted ? '(restricted)' : ''}
              </option>
              <option value="finance" disabled={!canUseRestricted}>
                finance {!canUseRestricted ? '(restricted)' : ''}
              </option>
            </select>
          </label>

          <label>
            <div className="label">File</div>
            <input
              id="doc-file"
              type="file"
              accept=".pdf,.txt,.md,text/plain,text/markdown,application/pdf"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
          </label>

          {error ? <div className="error">{error}</div> : null}

          <button className="btn primary" type="submit" disabled={loading}>
            {loading ? 'Indexing…' : 'Upload & index'}
          </button>
        </form>
      </div>

      {history.length > 0 ? (
        <div style={{ marginTop: 18 }}>
          <h3 style={{ margin: '0 0 10px', fontSize: 16 }}>This session</h3>
          <div className="tableWrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>File</th>
                  <th>Collection</th>
                  <th>Chunks</th>
                </tr>
              </thead>
              <tbody>
                {history.map((row) => (
                  <tr key={row.id}>
                    <td className="mono small">{new Date(row.at).toLocaleString()}</td>
                    <td className="mono">{row.source}</td>
                    <td>{row.collection}</td>
                    <td>{row.chunks}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </div>
  );
}
