# Smoke test checklist

Use this after pulling changes or before a demo.

## Startup

- [ ] Ollama running at `http://localhost:11434` (optional; only needed for AI draft + chat)
- [ ] Backend running at `http://127.0.0.1:8001` and `GET /api/health` returns `{"ok": true}`
- [ ] Frontend running (default `http://localhost:3000`; use the same origin as `FRONTEND_PUBLIC_URL` in `backend/.env` for Google OAuth)
- [ ] (Optional) Google OAuth configured in `backend/.env` and you can connect successfully

## Auth

- [ ] Log in as `employee@example.com` / `employee123`
- [ ] Refresh the page → session stays valid
- [ ] Stop/restart backend and refresh → you are redirected to `/login` (stale token cleared)

## Email approval (simulated)

- [ ] As employee, go to **Email (simulated)** and click **Request human approval**
- [ ] Confirm the human-approval browser prompt
- [ ] Go to **Approval requests** → approve the pending request as the requester
- [ ] Go back to **Email (simulated)** → a new row appears in **Simulated outbox**

## Documents + RAG chat

- [ ] Upload a small PDF/text file in **Documents**
- [ ] Ask a question about that file in **Chat (RAG)** → confirm the human-approval prompt → confirm the answer is relevant

## Google Workspace (Calendar/Gmail/Sheets)

- [ ] Connect Google account (API status: `GET /api/google/oauth/status` returns `connected: true`)
- [ ] Calendar: create human-approval request via `POST /api/google/calendar/request-create-event` → approve as requester/admin → execute via `POST /api/google/calendar/execute-approved/{id}`
- [ ] Gmail: create human-approval request via `POST /api/google/gmail/request-send` → approve as requester/admin → execute via `POST /api/google/gmail/execute-approved/{id}`
- [ ] Sheets: analyze via `POST /api/google/sheets/analyze` with a valid Google Sheet URL
- [ ] Sheets: update via `POST /api/google/sheets/update-values` (same sheet URL, A1 range, JSON `values`); account must have edit access
- [ ] Sheets: agent edit via UI or `POST /api/google/sheets/agent-preview` → review changed cells → `POST /api/google/sheets/agent-apply` (requires Ollama)

