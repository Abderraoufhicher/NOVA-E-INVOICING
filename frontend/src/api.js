const BASE = (import.meta.env?.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '');
export const TOKEN_KEY = 'nova_einv_token';

export class ApiError extends Error {
  constructor(message, { status = 0, network = false, data = null } = {}) {
    super(message);
    this.status = status;
    this.network = network;
    this.data = data;
  }
}

export function getToken() { try { return localStorage.getItem(TOKEN_KEY); } catch { return null; } }
export function setToken(t) { try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch { /* noop */ } }

async function request(path, { method = 'GET', body, auth = true, blob = false } = {}) {
  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const token = getToken();
  if (auth && token) headers.Authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      method, headers, body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw new ApiError('network', { network: true });
  }
  if (!res.ok) {
    let data = null; let message = `HTTP ${res.status}`;
    try {
      const text = await res.text();
      try { data = JSON.parse(text); message = data.detail || data.message || data.error || message; }
      catch { if (text) message = text.slice(0, 300); }
    } catch { /* keep default */ }
    if (typeof message !== 'string') message = JSON.stringify(message);
    throw new ApiError(message, { status: res.status, data });
  }
  if (blob) return res.blob();
  if (res.status === 204) return null;
  const text = await res.text();
  if (!text) return null;
  try { return JSON.parse(text); } catch { return text; }
}

export const api = {
  get: (p, o) => request(p, o),
  post: (p, body, o) => request(p, { ...o, method: 'POST', body: body ?? {} }),
  patch: (p, body, o) => request(p, { ...o, method: 'PATCH', body }),
  put: (p, body, o) => request(p, { ...o, method: 'PUT', body }),
  del: (p, o) => request(p, { ...o, method: 'DELETE' }),
  blob: (p, o) => request(p, { ...o, blob: true }),
};

export async function download(path, filename) {
  const blob = await api.blob(path);
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}
