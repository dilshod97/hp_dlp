// Server bilan aloqa. Token localStorage'da saqlanadi.
export const BASE = import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000";

export function getToken() { try { return localStorage.getItem("hp_dlp_token") || ""; } catch { return ""; } }
export function setToken(t) { try { localStorage.setItem("hp_dlp_token", t); } catch { /* */ } }
export function getUser() { try { return JSON.parse(localStorage.getItem("hp_dlp_user") || "null"); } catch { return null; } }
export function setUser(u) { try { localStorage.setItem("hp_dlp_user", JSON.stringify(u)); } catch { /* */ } }

async function req(path, { method = "GET", body } = {}) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: { Authorization: `Bearer ${getToken()}`, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw await httpError(res);
  return res.json();
}

// Xato: e.message = HTTP kod, e.detail = server tushuntirishi (bo'lsa)
async function httpError(res) {
  const err = new Error(`${res.status}`);
  try { const j = await res.json(); err.detail = typeof j.detail === "string" ? j.detail : ""; } catch { /* */ }
  return err;
}

const qs = (o) => Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");

// Token bilan faylni yuklab olish (eksport). Server nomini (Content-Disposition) ishlatadi, bo'lmasa fallback.
async function blobDownload(path, fallbackName) {
  const res = await fetch(`${BASE}${path}`, { headers: { Authorization: `Bearer ${getToken()}` } });
  if (!res.ok) throw await httpError(res);
  const cd = res.headers.get("content-disposition") || "";
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  const name = (m && decodeURIComponent(m[1])) || fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}

export const api = {
  login: async (username, password) => {
    const res = await fetch(`${BASE}/api/v1/auth/login`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (!res.ok) throw new Error(`${res.status}`);
    return res.json();
  },
  overview: (extra = {}) => req(`/api/v1/stats/overview?${qs(extra)}`),
  eventTypes: (hours = 24, extra = {}) => req(`/api/v1/stats/event-types?${qs({ hours, ...extra })}`),
  appUsage: (agentId, hours = 24, extra = {}) => req(`/api/v1/stats/app-usage?${qs({ hours, agent_id: agentId, ...extra })}`),
  siteUsage: (agentId, hours = 24, extra = {}) => req(`/api/v1/stats/site-usage?${qs({ hours, agent_id: agentId, ...extra })}`),
  messageApps: () => req("/api/v1/stats/message-apps"),
  worktime: (day, extra = {}) => req(`/api/v1/stats/worktime?${qs({ day, ...extra })}`),
  agents: (limit = 200, offset = 0) => req(`/api/v1/agents?${qs({ limit, offset })}`),
  updateAgent: (id, body) => req(`/api/v1/agents/${id}`, { method: "PATCH", body }),
  events: (limit = 25, offset = 0, extra = {}) => req(`/api/v1/events?${qs({ limit, offset, ...extra })}`),
  event: (id) => req(`/api/v1/events/${id}`),
  screenshots: (limit = 24, offset = 0, agentId, extra = {}) => req(`/api/v1/screenshots?${qs({ limit, offset, agent_id: agentId, ...extra })}`),
  files: (limit = 25, offset = 0, extra = {}) => req(`/api/v1/files?${qs({ limit, offset, ...extra })}`),
  detections: (limit = 25, offset = 0, extra = {}) => req(`/api/v1/detections?${qs({ limit, offset, ...extra })}`),
  search: (q, limit = 50, offset = 0, extra = {}) => req(`/api/v1/search?${qs({ q, limit, offset, ...extra })}`),
  messengerChats: (extra = {}) => req(`/api/v1/messenger/chats?${qs(extra)}`),
  messengerMessages: (agentId, chat, limit = 300, extra = {}) => req(`/api/v1/messenger/messages?${qs({ agent_id: agentId, chat, limit, ...extra })}`),
  // Xodimlar va qurilmani boshqa xodimga o'tkazish (eski yozuvlar eski xodimda qoladi)
  timeline: (extra = {}) => req(`/api/v1/timeline?${qs(extra)}`),
  employees: () => req("/api/v1/employees"),
  createEmployee: (body) => req("/api/v1/employees", { method: "POST", body }),
  updateEmployee: (id, body) => req(`/api/v1/employees/${id}`, { method: "PATCH", body }),
  employeeHistory: (id) => req(`/api/v1/employees/${id}/history`),
  agentAssignments: (id) => req(`/api/v1/agents/${id}/assignments`),
  lockAgent: (id, body) => req(`/api/v1/agents/${id}/lock`, { method: "POST", body }),
  unlockAgent: (id) => req(`/api/v1/agents/${id}/unlock`, { method: "POST" }),
  usbBlockAgent: (id, on) => req(`/api/v1/agents/${id}/usb-block`, { method: "POST", body: { on } }),
  transferAgent: (id, body) => req(`/api/v1/agents/${id}/transfer`, { method: "POST", body }),
  // Jonli kuzatuv: start (har 10 s yangilanadi), kadr (204 = yangi kadr yo'q), stop
  liveStart: (agentId) => req(`/api/v1/live/${agentId}/start`, { method: "POST" }),
  liveStop: (agentId) => req(`/api/v1/live/${agentId}/stop`, { method: "POST" }),
  liveFrame: async (agentId, after) => {
    const res = await fetch(`${BASE}/api/v1/live/${agentId}/frame?after=${after}`, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (res.status === 204) return null;
    if (!res.ok) throw await httpError(res);
    return { blob: await res.blob(), seq: Number(res.headers.get("X-Frame-Seq") || 0), stale: res.headers.get("X-Frame-Stale") === "1" };
  },
  // Token bilan yuklab olish (audit jurnaliga yoziladi): blob -> brauzer "Saqlash"
  downloadFile: async (id, filename) => {
    const res = await fetch(`${BASE}/api/v1/files/${id}/download`, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!res.ok) throw new Error(`${res.status}`);
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url; a.download = filename || "file";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  },
  // Hisobotlar + eksport (csv/xlsx/pdf)
  reportKinds: () => req("/api/v1/reports"),
  report: (kind, extra = {}) => req(`/api/v1/reports/${kind}?${qs(extra)}`),
  downloadReport: (kind, format, extra = {}) => blobDownload(`/api/v1/reports/${kind}/export?${qs({ format, ...extra })}`, `hisobot-${kind}.${format}`),
  downloadExport: (dataset, format, extra = {}) => blobDownload(`/api/v1/export/${dataset}?${qs({ format, ...extra })}`, `${dataset}.${format}`),
  getPolicy: () => req("/api/v1/policy"),
  updatePolicy: (body) => req("/api/v1/policy", { method: "PUT", body }),
  fileOpen: (id) => req(`/api/v1/files/${id}`),
  audit: (limit = 25, offset = 0, extra = {}) => req(`/api/v1/audit?${qs({ limit, offset, ...extra })}`),
  users: () => req("/api/v1/users"),
  createUser: (body) => req("/api/v1/users", { method: "POST", body }),
  updateUser: (id, body) => req(`/api/v1/users/${id}`, { method: "PATCH", body }),
  deleteUser: (id) => req(`/api/v1/users/${id}`, { method: "DELETE" }),
  cleanup: (days) => req(`/api/v1/maintenance/cleanup${days ? `?days=${days}` : ""}`, { method: "POST" }),
  releases: () => req("/api/v1/agent/releases"),
  uploadRelease: async (version, notes, file, signature = "") => {
    const fd = new FormData();
    fd.append("version", version);
    fd.append("notes", notes || "");
    fd.append("signature", signature || "");
    fd.append("file", file);
    const res = await fetch(`${BASE}/api/v1/agent/releases`, {
      method: "POST",
      headers: { Authorization: `Bearer ${getToken()}` },
      body: fd,
    });
    if (!res.ok) throw await httpError(res);
    return res.json();
  },
};

// Faqat http/https havolalarni bosiladigan qilamiz: "javascript:" kabi manzillar (XSS) — oddiy matn
export function safeHref(u) {
  try { const x = new URL(String(u)); return x.protocol === "http:" || x.protocol === "https:" ? x.href : null; }
  catch { return null; }
}

export function mediaUrl(url) { return `${BASE}${url}`; }
