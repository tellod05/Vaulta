// Dev: leave REACT_APP_API_BASE unset; src/setupProxy.js forwards /api/* to the backend (see REACT_APP_PROXY_TARGET).
// Production: set REACT_APP_API_BASE to your API URL.
const _envBase = (process.env.REACT_APP_API_BASE || '').trim().replace(/\/$/, '');
const API_BASE = _envBase;

function getToken() {
  return localStorage.getItem('access_token');
}

function setToken(token) {
  if (!token) localStorage.removeItem('access_token');
  else localStorage.setItem('access_token', token);
}

async function request(path, { method = 'GET', body, auth = true } = {}) {
  const headers = {};
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }

  if (auth) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (err) {
    const target = API_BASE || '(same origin → dev proxy to http://127.0.0.1:8001)';
    const hint = `Cannot reach API ${target}. Start the backend on port 8001. In dev, src/setupProxy.js forwards /api to 8001 (restart npm after changing REACT_APP_PROXY_TARGET). If you set REACT_APP_API_BASE, it must match where the browser can reach the API.`;
    const msg = err && err.message === 'Failed to fetch' ? `Failed to fetch. ${hint}` : err?.message || String(err);
    throw new Error(msg);
  }

  const contentType = res.headers.get('content-type') || '';
  const data = contentType.includes('application/json') ? await res.json() : await res.text();

  if (!res.ok) {
    let message = 'Request failed';
    if (typeof data === 'string') {
      message = data;
    } else if (Array.isArray(data?.detail)) {
      message = data.detail.map((d) => (typeof d === 'string' ? d : d.msg || JSON.stringify(d))).join('; ');
    } else if (data?.detail != null) {
      message = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
    }
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }

  return data;
}

async function requestMultipart(path, { formData, auth = true } = {}) {
  const headers = {};
  if (auth) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      headers,
      body: formData,
    });
  } catch (err) {
    const target = API_BASE || '(same origin → dev proxy)';
    const hint = `Cannot reach API ${target}. Start the backend on port 8001 and restart npm if you changed REACT_APP_PROXY_TARGET.`;
    const msg = err && err.message === 'Failed to fetch' ? `Failed to fetch. ${hint}` : err?.message || String(err);
    throw new Error(msg);
  }

  const contentType = res.headers.get('content-type') || '';
  const data = contentType.includes('application/json') ? await res.json() : await res.text();

  if (!res.ok) {
    let message = 'Request failed';
    if (typeof data === 'string') {
      message = data;
    } else if (Array.isArray(data?.detail)) {
      message = data.detail.map((d) => (typeof d === 'string' ? d : d.msg || JSON.stringify(d))).join('; ');
    } else if (data?.detail != null) {
      message = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
    }
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }

  return data;
}

export const api = {
  token: { get: getToken, set: setToken },

  auth: {
    async login(email, password) {
      const data = await request('/api/auth/login', {
        method: 'POST',
        body: { email, password },
        auth: false,
      });
      setToken(data.access_token);
      return data;
    },
    async me() {
      return await request('/api/auth/me');
    },
    logout() {
      setToken(null);
    },
  },

  chat: {
    async send(message) {
      return await request('/api/chat', {
        method: 'POST',
        body: { message },
      });
    },
  },

  email: {
    async suggestDraft(topic) {
      return await request('/api/email/suggest-draft', {
        method: 'POST',
        body: { topic },
      });
    },
    async listSent(limit = 50) {
      return await request(`/api/email/sent?limit=${encodeURIComponent(limit)}`);
    },
  },

  docs: {
    /**
     * @param {File} file
     * @param {string} collection - public | hr | finance
     */
    async upload(file, collection = 'public') {
      const form = new FormData();
      form.append('file', file);
      form.append('collection', collection);
      return await requestMultipart('/api/docs/upload', { formData: form });
    },
  },

  notes: {
    async list() {
      return await request('/api/notes');
    },
    async create(title, content) {
      return await request('/api/notes', {
        method: 'POST',
        body: { title, content },
      });
    },
    async update(id, title, content) {
      return await request(`/api/notes/${id}`, {
        method: 'PUT',
        body: { title, content },
      });
    },
    async delete(id) {
      return await request(`/api/notes/${id}`, { method: 'DELETE' });
    },
    async runAi(id, action) {
      return await request(`/api/notes/${id}/ai`, {
        method: 'POST',
        body: { action },
      });
    },
    async runDraftAi(title, content, action) {
      return await request('/api/notes/ai', {
        method: 'POST',
        body: { title, content, action },
      });
    },
  },

  audit: {
    async list(limit = 100) {
      return await request(`/api/audit-logs?limit=${encodeURIComponent(limit)}`);
    },
  },

  approvals: {
    async list(statusFilter = '', limit = 100) {
      const qs = new URLSearchParams();
      if (statusFilter) qs.set('status_filter', statusFilter);
      qs.set('limit', String(limit));
      return await request(`/api/approvals?${qs.toString()}`);
    },

    async create(actionType, actionPayload, note = '') {
      return await request('/api/approvals/request', {
        method: 'POST',
        body: {
          action_type: actionType,
          action_payload: actionPayload,
          note: note || null,
        },
      });
    },

    async approve(id, note = '') {
      return await request(`/api/approvals/${id}/approve`, {
        method: 'POST',
        body: { note: note || null },
      });
    },

    async reject(id, note = '') {
      return await request(`/api/approvals/${id}/reject`, {
        method: 'POST',
        body: { note: note || null },
      });
    },
  },

  google: {
    async oauthStatus() {
      return await request('/api/google/oauth/status');
    },
    async oauthDisconnect() {
      return await request('/api/google/oauth/disconnect', { method: 'POST' });
    },
    /** @param {string} redirectTo - path after FRONTEND_PUBLIC_URL, e.g. /integrations/google */
    async oauthConnectUrl(redirectTo = '/integrations/google') {
      const qs = new URLSearchParams({ redirect_to: redirectTo });
      return await request(`/api/google/oauth/connect-url?${qs.toString()}`, { method: 'POST' });
    },
    calendar: {
      async listCalendars() {
        return await request('/api/google/calendar/calendars');
      },
      async createEvent(body) {
        return await request('/api/google/calendar/create-event', { method: 'POST', body });
      },
      async requestCreateEvent(body) {
        return await request('/api/google/calendar/request-create-event', { method: 'POST', body });
      },
      async executeApproved(approvalId) {
        return await request(`/api/google/calendar/execute-approved/${approvalId}`, {
          method: 'POST',
          body: {},
        });
      },
    },
    gmail: {
      async sendNow(body) {
        return await request('/api/google/gmail/send', { method: 'POST', body });
      },
      async requestSend(body) {
        return await request('/api/google/gmail/request-send', { method: 'POST', body });
      },
      async executeApproved(approvalId) {
        return await request(`/api/google/gmail/execute-approved/${approvalId}`, {
          method: 'POST',
          body: {},
        });
      },
    },
    sheets: {
      async analyze(body) {
        return await request('/api/google/sheets/analyze', { method: 'POST', body });
      },
      async inspect(body) {
        return await request('/api/google/sheets/inspect', { method: 'POST', body });
      },
      async updateValues(body) {
        return await request('/api/google/sheets/update-values', { method: 'POST', body });
      },
      async agentPreview(body) {
        return await request('/api/google/sheets/agent-preview', { method: 'POST', body });
      },
      async agentApply(body) {
        return await request('/api/google/sheets/agent-apply', { method: 'POST', body });
      },
    },
  },
};