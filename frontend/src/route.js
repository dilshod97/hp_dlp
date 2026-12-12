// Panel holati URL'da (#/sahifa?kalit=qiymat): refresh, "orqaga" tugmasi va havolani ulashishda o'sha joy ochiladi.
// Masalan: #/telegram?emp=2  ·  #/events?from=2026-12-01&to=2026-12-12

export function readRoute() {
  const raw = (window.location.hash || "").replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");
  const params = {};
  new URLSearchParams(query).forEach((v, k) => { params[k] = v; });
  return { view: path || "", params };
}

function build(view, params) {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "")).toString();
  return `#/${view}${q ? `?${q}` : ""}`;
}

// Sahifa almashsa — yangi tarix yozuvi ("orqaga" ishlaydi); faqat parametr o'zgarsa — joriy yozuv yangilanadi
export function writeRoute(view, params = {}, { push = false } = {}) {
  const next = build(view, params);
  if (next === window.location.hash) return;
  if (push) window.history.pushState(null, "", next);
  else window.history.replaceState(null, "", next);
}

export function setRouteParam(key, value) {
  const { view, params } = readRoute();
  if (value === undefined || value === null || value === "") delete params[key];
  else params[key] = String(value);
  writeRoute(view || "overview", params);
}
