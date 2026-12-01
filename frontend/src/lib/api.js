// Small API client: adds the login token and the active client header to every call.

const TOKEN_KEY = "ash.token";
const CLIENT_KEY = "ash.clientId";

// Browser storage can be unavailable (privacy modes, blocked site data). Fall back to memory.
const memory = new Map();
const store = {
  get(k) {
    try { return globalThis.localStorage.getItem(k); } catch { return memory.get(k) ?? null; }
  },
  set(k, v) {
    try { globalThis.localStorage.setItem(k, v); } catch { memory.set(k, v); }
  },
  remove(k) {
    try { globalThis.localStorage.removeItem(k); } catch { /* ignore */ }
    memory.delete(k);
  },
};

export const session = {
  get token() { return store.get(TOKEN_KEY); },
  set token(v) { v ? store.set(TOKEN_KEY, v) : store.remove(TOKEN_KEY); },
  get clientId() { return store.get(CLIENT_KEY); },
  set clientId(v) { v ? store.set(CLIENT_KEY, String(v)) : store.remove(CLIENT_KEY); },
  clear() { store.remove(TOKEN_KEY); store.remove(CLIENT_KEY); },
};

export class ApiError extends Error {
  constructor(status, message, detail) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

function messageFrom(detail, status) {
  if (!detail) return `Request failed (${status})`;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors
    return detail.map((d) => `${(d.loc || []).filter((x) => x !== "body").join(".")}: ${d.msg}`).join("; ");
  }
  if (typeof detail === "object" && detail.message) return detail.message;
  return JSON.stringify(detail);
}

const listeners = new Set();
export function onUnauthorized(fn) { listeners.add(fn); return () => listeners.delete(fn); }

/**
 * api("/api/businesses", { query, method, body, form, raw, client: true })
 * - body: JSON payload; form: FormData (file uploads); raw: return the Response (downloads)
 * - client: send X-Client-Id (default true)
 */
export async function api(path, opts = {}) {
  const { method = "GET", body, form, query, raw = false, client = true, signal } = opts;
  const headers = {};
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  if (client && session.clientId) headers["X-Client-Id"] = session.clientId;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  let url = path;
  if (query) {
    const qs = new URLSearchParams();
    Object.entries(query).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") qs.append(k, v);
    });
    const s = qs.toString();
    if (s) url += `?${s}`;
  }
  let res;
  try {
    res = await fetch(url, { method, headers, body: payload, signal });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new ApiError(0, "Cannot reach the backend. Is it running on port 8000?");
  }
  if (res.status === 401 && session.token) listeners.forEach((fn) => fn());
  if (!res.ok) {
    let detail;
    try { detail = (await res.json()).detail; } catch { /* not JSON */ }
    throw new ApiError(res.status, messageFrom(detail, res.status), detail);
  }
  if (raw) return res;
  if (res.status === 204) return null;
  const type = res.headers.get("content-type") || "";
  return type.includes("application/json") ? res.json() : res.text();
}

/** Download an authenticated file (CSV export, backups) through the browser. */
export async function download(path, fallbackName, query) {
  const res = await api(path, { raw: true, query });
  const disp = res.headers.get("content-disposition") || "";
  const match = disp.match(/filename="?([^"]+)"?/);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = match ? match[1] : fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function login(username, password) {
  const form = new URLSearchParams({ username, password });
  const res = await fetch("/api/auth/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form,
  }).catch(() => { throw new ApiError(0, "Cannot reach the backend. Is it running on port 8000?"); });
  if (!res.ok) {
    let detail;
    try { detail = (await res.json()).detail; } catch { /* ignore */ }
    throw new ApiError(res.status, messageFrom(detail, res.status));
  }
  return res.json();
}
