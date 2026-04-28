# Private Workplace Assistant (Capstone)

React + FastAPI prototype of a **private workplace assistant** with:

- Auth (JWT) + roles (admin / manager / employee / auditor)
- Document upload + RAG chat (Ollama + Chroma)
- Approval workflow for sensitive actions + audit logs
- Simulated outbound email (and optional **Google** Calendar, Gmail, Sheets behind the same approval pattern)

## Quick start (Windows / PowerShell)

### Prereqs

- Python 3.x  
- Node.js + npm  
- (Optional) [Ollama](https://ollama.com/) at `http://localhost:11434` for chat and AI-assisted email drafts  

### 1) Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
# Edit .env: JWT_SECRET, and for Google features GOOGLE_* + FRONTEND_PUBLIC_URL

uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

API health: `http://127.0.0.1:8001/api/health`

Keep this running for normal use. **Google OAuth** finishes in the browser at `GOOGLE_REDIRECT_URI` (default port **8001**), not through the React dev server.

### 2) Frontend

```powershell
cd frontend\my-react-app
npm install
npm start
```

**Development:** leave `REACT_APP_API_BASE` unset so the browser calls same-origin `/api/...` and `src/setupProxy.js` forwards to `http://127.0.0.1:8001` (override target with `REACT_APP_PROXY_TARGET` if needed).

**Production / custom API URL:** set `REACT_APP_API_BASE` to your deployed API origin (no trailing slash), then rebuild.

Open the app at **`http://localhost:3000`** (default) or **`http://127.0.0.1:3000`**. Set `FRONTEND_PUBLIC_URL` in `backend/.env` to **that exact origin** (including host and port) so Google OAuth returns you to the same place.

## Seed users (created on first backend start)

- `admin@example.com` / `admin123`
- `manager@example.com` / `manager123`
- `employee@example.com` / `employee123`
- `auditor@example.com` / `auditor123`

## Demo script (end-to-end)

### Connect Google (Calendar / Gmail / Sheets)

1. Google Cloud Console → OAuth client (Web) → **Authorized redirect URIs** must include exactly:  
   `http://127.0.0.1:8001/api/google/oauth/callback`  
   (or change `GOOGLE_REDIRECT_URI` in `backend/.env` and register the **same** URI.)
2. Put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `backend/.env`.
3. Set `FRONTEND_PUBLIC_URL` to match how you open the SPA (e.g. `http://localhost:3000`).
4. In the same Google Cloud project, enable **Google Sheets API** and **Google Drive API** (Drive is used to confirm pasted links are native Sheets, not Excel or shortcuts).
5. Restart the backend; in the UI: **Google** → **Connect Google** (after changing scopes, **Disconnect** then **Connect** once).

### Human approval → simulated outbox

- Log in as **employee** → **Email** → **Request human approval**  
- **Approval requests** → approve the pending request as the requester (admins/managers can still supervise)  
- Back to **Email** → row in **Simulated outbox**

### Documents → RAG chat

- **Documents** → upload a file → **Chat (RAG)** → confirm the prompt and ask about it (needs Ollama if models are not available)

### Google Calendar / Gmail (approved)

- **Calendar** or **Email** (Gmail path): create a request from the UI  
- **Approval requests**: requester gives human approval, then **Run in Google** (admins/managers can supervise other users' requests)  

Sheets: **Sheets** page — analyze a range, use **Agent edit** to preview/apply natural-language changes (needs Ollama), or use **Update cells** for direct JSON values + A1 range. The connected Google account needs Editor access on the file.

## Before you submit / present

1. Run through `SMOKE_TEST.md` on a clean machine or fresh clone.  
2. Confirm `backend/.env` is **not** committed (root `.gitignore` excludes it). Rotate any Google client secret that ever appeared in chat or screenshots.  
3. Record your demo (roles, approvals, optional Google) and align slides with the README feature list.  

## Config templates

- `backend/.env.example`  
- `frontend/my-react-app/.env.example`  
