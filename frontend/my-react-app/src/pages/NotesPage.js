import React, { useEffect, useMemo, useState } from 'react';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { api } from '../lib/api';

const aiActions = [
  { id: 'summary', label: 'Summarize' },
  { id: 'checklist', label: 'Make checklist' },
  { id: 'tasks', label: 'Extract tasks' },
  { id: 'deadlines', label: 'Find deadlines' },
  { id: 'priorities', label: 'Suggest priorities' },
];

function emptyDraft() {
  return {
    id: null,
    title: 'Untitled note',
    content: '',
  };
}

export function NotesPage() {
  const [notes, setNotes] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [draft, setDraft] = useState(emptyDraft);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [aiLoading, setAiLoading] = useState('');
  const [aiResult, setAiResult] = useState('');
  const [aiActionLabel, setAiActionLabel] = useState('');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false);

  const selectedNote = useMemo(
    () => notes.find((note) => note.id === selectedId) || null,
    [notes, selectedId]
  );
  const canSave = draft.title.trim().length > 0 && !saving;
  const canRunAi = draft.title.trim().length > 0 && draft.content.trim().length > 0 && !aiLoading;
  const hasSavedNote = Boolean(draft.id);

  async function loadNotes() {
    setLoading(true);
    setError('');
    try {
      const rows = await api.notes.list();
      setNotes(rows);
      if (rows.length && !selectedId) {
        setSelectedId(rows[0].id);
        setDraft({ id: rows[0].id, title: rows[0].title, content: rows[0].content });
      }
    } catch (e) {
      setError(e.message || 'Could not load notes');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadNotes();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selectedNote) return;
    setDraft({ id: selectedNote.id, title: selectedNote.title, content: selectedNote.content });
    setAiResult('');
    setSuccess('');
    setError('');
  }, [selectedNote]);

  function startNewNote() {
    setSelectedId(null);
    setDraft(emptyDraft());
    setAiResult('');
    setAiActionLabel('');
    setSuccess('');
    setError('');
  }

  async function persistDraft(nextContent = draft.content) {
    if (!canSave) return;
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      const title = draft.title.trim();
      const saved = draft.id
        ? await api.notes.update(draft.id, title, nextContent)
        : await api.notes.create(title, nextContent);
      setNotes((current) => {
        const exists = current.some((note) => note.id === saved.id);
        const next = exists ? current.map((note) => (note.id === saved.id ? saved : note)) : [saved, ...current];
        return next.sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at));
      });
      setSelectedId(saved.id);
      setDraft({ id: saved.id, title: saved.title, content: saved.content });
      setSuccess('Note saved.');
    } catch (e) {
      setError(e.message || 'Could not save note');
    } finally {
      setSaving(false);
    }
  }

  async function saveNote(e) {
    e.preventDefault();
    await persistDraft();
  }

  async function deleteNote() {
    if (!draft.id) return;
    setDeleteConfirmOpen(true);
  }

  async function deleteNoteNow() {
    setDeleteConfirmOpen(false);
    setError('');
    setSuccess('');
    try {
      await api.notes.delete(draft.id);
      const remaining = notes.filter((note) => note.id !== draft.id);
      setNotes(remaining);
      if (remaining.length) {
        setSelectedId(remaining[0].id);
      } else {
        startNewNote();
      }
      setSuccess('Note deleted.');
    } catch (e) {
      setError(e.message || 'Could not delete note');
    }
  }

  async function runAi(action) {
    if (!canRunAi) {
      setError('Write a note before using AI actions.');
      return;
    }
    setAiLoading(action);
    setAiResult('');
    setAiActionLabel('');
    setError('');
    try {
      const res = await api.notes.runDraftAi(draft.title.trim(), draft.content, action);
      const selectedAction = aiActions.find((item) => item.id === action);
      setAiResult(res.result);
      setAiActionLabel(selectedAction?.label || 'AI answer');
    } catch (e) {
      setError(e.message || 'AI action failed');
    } finally {
      setAiLoading('');
    }
  }

  async function saveAiResult() {
    if (!aiResult.trim()) return;
    setDraft((d) => ({ ...d, content: aiResult }));
    await persistDraft(aiResult);
  }

  async function saveAiAsNewNote() {
    if (!aiResult.trim()) return;
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      const title = `${draft.title.trim() || 'Untitled note'} - ${aiActionLabel || 'AI answer'}`;
      const saved = await api.notes.create(title.slice(0, 200), aiResult);
      setNotes((current) => [saved, ...current].sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at)));
      setSelectedId(saved.id);
      setDraft({ id: saved.id, title: saved.title, content: saved.content });
      setSuccess('AI answer saved as a note.');
    } catch (e) {
      setError(e.message || 'Could not save AI answer');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="notesPage">
      <div className="pageTitle">
        <h2>Smart Notes</h2>
        <button className="btn primary" onClick={startNewNote}>
          New note
        </button>
      </div>

      <p className="muted notesIntro">
        Capture quick work thoughts, reminders, and follow-ups. Then let AI turn them into summaries, tasks,
        checklists, deadlines, or priority labels.
      </p>

      {error ? <div className="error">{error}</div> : null}
      {success ? <div className="successBanner">{success}</div> : null}

      <div className="notesLayout">
        <aside className="notesList docCard">
          <div className="notesListHeader">
            <h3>Your saved notes</h3>
            {loading ? <span className="muted">Loading...</span> : null}
          </div>
          {!loading ? (
            <div className="muted small">
              {notes.length} saved note{notes.length === 1 ? '' : 's'}. Click any note to open it.
            </div>
          ) : null}
          {notes.length === 0 && !loading ? (
            <div className="muted">No notes yet. Create your first note.</div>
          ) : null}
          {notes.map((note) => (
            <button
              key={note.id}
              type="button"
              className={`noteListItem ${note.id === selectedId ? 'active' : ''}`}
              onClick={() => setSelectedId(note.id)}
            >
              <strong>{note.title}</strong>
              <span>{note.content ? note.content.slice(0, 90) : 'Empty note'}</span>
            </button>
          ))}
        </aside>

        <section className="docCard noteEditorCard">
          <form onSubmit={saveNote} className="form">
            <label>
              <div className="label">Title</div>
              <input value={draft.title} onChange={(e) => setDraft((d) => ({ ...d, title: e.target.value }))} />
            </label>
            <label>
              <div className="label">Note</div>
              <textarea
                value={draft.content}
                onChange={(e) => setDraft((d) => ({ ...d, content: e.target.value }))}
                placeholder="Write a note, reminder, checklist, meeting thought, or follow-up..."
                rows={12}
              />
            </label>
            <div className="notesActions">
              <button className="btn primary" disabled={!canSave}>
                {saving ? 'Saving...' : 'Save note'}
              </button>
              <button type="button" className="btn" onClick={deleteNote} disabled={!hasSavedNote}>
                Delete
              </button>
            </div>
          </form>

          <div className="aiPanel">
            <h3>AI actions</h3>
            <div className="aiActionGrid">
              {aiActions.map((action) => (
                <button
                  key={action.id}
                  type="button"
                  className="btn"
                  disabled={!canRunAi}
                  onClick={() => runAi(action.id)}
                >
                  {aiLoading === action.id ? 'Working...' : action.label}
                </button>
              ))}
            </div>
            <div className="aiResultBox">
              {aiLoading ? <div className="muted">Thinking through your note...</div> : null}
              {!aiLoading && aiResult ? <pre className="text">{aiResult}</pre> : null}
              {!aiLoading && !aiResult ? (
                <div className="muted">Write a note, then choose an AI action.</div>
              ) : null}
            </div>
            {aiResult ? (
              <div className="notesActions aiSaveActions">
                <button type="button" className="btn primary" onClick={saveAiAsNewNote} disabled={saving}>
                  {saving ? 'Saving...' : 'Save AI answer as note'}
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => setDraft((d) => ({ ...d, content: aiResult }))}
                >
                  Put result in editor
                </button>
                <button type="button" className="btn" onClick={saveAiResult} disabled={saving}>
                  Replace current note
                </button>
              </div>
            ) : null}
          </div>
        </section>
      </div>
      <ConfirmDialog
        open={deleteConfirmOpen}
        title="Delete this note?"
        message="This note will be removed from your saved notes."
        confirmText="Delete note"
        danger
        onConfirm={deleteNoteNow}
        onCancel={() => setDeleteConfirmOpen(false)}
      />
    </div>
  );
}
