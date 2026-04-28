import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../lib/api';

const loadingSteps = ['Reading your question', 'Retrieving relevant documents', 'Preparing the answer'];
const welcomeMessages = [
  'Welcome, what are you working on today?',
  'Good to see you. What can I help you understand?',
  'Ready when you are. What should we look into?',
  'Welcome back. Ask me anything about your documents.',
  'What would you like to figure out today?',
];

export function ChatPage() {
  const [message, setMessage] = useState('');
  const [turns, setTurns] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadingStep, setLoadingStep] = useState(0);
  const [welcomeMessage] = useState(() => welcomeMessages[Math.floor(Math.random() * welcomeMessages.length)]);
  const canSend = useMemo(() => message.trim().length > 0 && !loading, [message, loading]);

  useEffect(() => {
    if (!loading) {
      setLoadingStep(0);
      return undefined;
    }

    const timer = window.setInterval(() => {
      setLoadingStep((step) => Math.min(step + 1, loadingSteps.length - 1));
    }, 1400);

    return () => window.clearInterval(timer);
  }, [loading]);

  async function send() {
    if (!canSend) return;
    const userMsg = message.trim();
    setTurns((t) => [...t, { role: 'user', text: userMsg }]);
    setMessage('');
    setLoadingStep(0);
    setLoading(true);
    try {
      const res = await api.chat.send(userMsg);
      setTurns((t) => [...t, { role: 'assistant', text: res.answer }]);
    } catch (e) {
      setTurns((t) => [...t, { role: 'assistant', text: `Error: ${e.message}` }]);
    } finally {
      setLoading(false);
    }
  }

  function onKeyDown(e) {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send();
  }

  return (
    <div>
      <div className="pageTitle">
        <h2>Chat</h2>
      </div>

      <div className="chat">
        {turns.length === 0 ? (
          <div className="welcomeCard">
            <h3>{welcomeMessage}</h3>
          </div>
        ) : null}

        {turns.map((t, idx) => (
          <div key={idx} className={`turn ${t.role}`}>
            <div className="role">{t.role}</div>
            <div className="bubble">
              <pre className="text">{t.text}</pre>
            </div>
          </div>
        ))}

        {loading ? (
          <div className="turn assistant">
            <div className="role">assistant</div>
            <div className="bubble">
              <div className="thinkingStatus">
                <span>{loadingSteps[loadingStep]}...</span>
                <span className="thinkingDots" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </span>
              </div>
              <div className="progressTrack" aria-label={loadingSteps[loadingStep]}>
                <div className="progressFill" />
              </div>
            </div>
          </div>
        ) : null}
      </div>

      <div className="composer">
        <textarea
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Ask a question…"
          rows={3}
        />
        <button className="btn primary" onClick={send} disabled={!canSend}>
          {loading ? 'Thinking…' : 'Send'}
        </button>
      </div>
    </div>
  );
}

