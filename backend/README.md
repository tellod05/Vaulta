# Backend (FastAPI)

## Run (dev)

```bash
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8001
```

The API will be at `http://127.0.0.1:8001`.

If you want to use env vars, create `backend/.env` from `backend/.env.example`.

## Seed users

On first start, the app creates a local SQLite DB and seeds:
- `admin@example.com` / `admin123` (role: admin)
- `employee@example.com` / `employee123` (role: employee)
 - `manager@example.com` / `manager123` (role: manager)
 - `auditor@example.com` / `auditor123` (role: auditor)

