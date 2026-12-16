import { useEffect, useState, useCallback } from "react";
import { readRoute, writeRoute } from "./route.js";
import { api, getToken, setToken, getUser, setUser } from "./api.js";
import { t, getLang, setLang, LANGS } from "./i18n.js";
import {
  Overview, Agents, Employees, Events, Detections, AppUsage, Screenshots, Messages, WebSites,
  FileActivity, Files, PolicyView, Capabilities, Users, Audit, AgentUpdates, WorkTime,
  GlobalSearch, TelegramView, DrillHost, periodQuery, Reports,
} from "./views.jsx";

// Vaqt davri: Bugun / 7 kun / 30 kun / Hammasi / Oraliq
const PERIODS = [
  { k: "1", l: "Bugun" }, { k: "7", l: "7 kun" }, { k: "30", l: "30 kun" },
  { k: "all", l: "Hammasi" }, { k: "custom", l: "Oraliq" },
];
// Davr filtri qo'llanmaydigan bo'limlar
const NO_PERIOD = new Set(["worktime", "policy", "users", "updates", "capabilities", "agents", "employees"]);
function ymdLocal(d) { const z = (n) => String(n).padStart(2, "0"); return `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())}`; }
function makePeriod(k, c) {
  const now = new Date();
  if (k === "all") return { from: "2000-01-01", to: null, label: t("Hammasi") };
  if (k === "custom") return { from: c.from || null, to: c.to || null, label: `${c.from || "…"} — ${c.to || "…"}` };
  const n = Number(k) || 7;
  const f = new Date(now); f.setDate(now.getDate() - (n - 1));
  return { from: ymdLocal(f), to: ymdLocal(now), label: n === 1 ? t("Bugun") : t("so'nggi {n} kun", { n }) };
}

// Bo'lim guruhlari (tepa panel) va ichidagi sahifalar (subnav)
const GROUPS = [
  { key: "mon", label: "Monitoring" },
  { key: "ch", label: "Kanallar" },
  { key: "ana", label: "Tahlil" },
  { key: "prot", label: "Himoya" },
  { key: "sys", label: "Tizim" },
];
const NAV = [
  { key: "overview", g: "mon", label: "Umumiy ko'rinish" },
  { key: "events", g: "mon", label: "Hodisalar", roles: ["superadmin", "admin", "operator"] },
  { key: "dlp", g: "mon", label: "Maxfiy ma'lumot", badge: "det", roles: ["superadmin", "admin", "operator"] },
  { key: "search", g: "mon", label: "Global qidiruv", roles: ["superadmin", "admin", "operator"] },
  { key: "telegram", g: "ch", label: "Telegram", roles: ["superadmin", "admin", "operator"] },
  { key: "messages", g: "ch", label: "Yozishmalar", roles: ["superadmin", "admin", "operator"] },
  { key: "web", g: "ch", label: "Veb-saytlar", roles: ["superadmin", "admin", "operator"] },
  { key: "filemon", g: "ch", label: "Fayl harakatlari", roles: ["superadmin", "admin", "operator"] },
  { key: "files", g: "ch", label: "Ushlangan fayllar", roles: ["superadmin", "admin", "operator"] },
  { key: "screenshots", g: "ch", label: "Skrinshotlar", roles: ["superadmin", "admin", "operator"] },
  { key: "reports", g: "ana", label: "Hisobotlar", roles: ["superadmin", "admin", "operator"] },
  { key: "worktime", g: "ana", label: "Ish vaqti", roles: ["superadmin", "admin", "operator"] },
  { key: "appusage", g: "ana", label: "Dasturlar", roles: ["superadmin", "admin", "operator"] },
  { key: "policy", g: "prot", label: "Siyosat", roles: ["superadmin", "admin"] },
  { key: "employees", g: "sys", label: "Xodimlar" },
  { key: "agents", g: "sys", label: "Agentlar" },
  { key: "audit", g: "sys", label: "Audit jurnali", roles: ["superadmin", "admin", "auditor"] },
  { key: "users", g: "sys", label: "Foydalanuvchilar", roles: ["superadmin"] },
  { key: "updates", g: "sys", label: "Agent yangilash", roles: ["superadmin"] },
  { key: "capabilities", g: "sys", label: "Imkoniyatlar" },
];

function Shield({ size = 18 }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="2.2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6l8-3z" /><path d="M9 12l2 2 4-4" />
    </svg>
  );
}
function Brand() {
  return <div className="brand"><div className="logo"><Shield /></div><div className="bname">HP<span>DLP</span></div></div>;
}
function LangSelect({ lang, onLang, className = "topsel" }) {
  return (
    <select className={className} value={lang} onChange={(e) => onLang(e.target.value)} title={t("Til")}>
      {LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
    </select>
  );
}

function Login({ onDone, lang, onLang }) {
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      const res = await api.login(u, p);
      setToken(res.token); setUser({ username: res.username, role: res.role }); onDone();
    } catch (ex) {
      setErr(ex.message === "401" ? t("Login yoki parol noto'g'ri") : t("Serverga ulanib bo'lmadi"));
    } finally { setBusy(false); }
  }
  return (
    <div className="login">
      <form className="login-card" onSubmit={submit}>
        <Brand />
        <h2>{t("Tizimga kirish")}</h2>
        <p>{t("Ma'lumotlar sizib chiqishini oldini olish tizimi")}</p>
        <input value={u} onChange={(e) => setU(e.target.value)} placeholder={t("Login")} autoComplete="username" />
        <input type="password" value={p} onChange={(e) => setP(e.target.value)} placeholder={t("Parol")} autoComplete="current-password" />
        {err && <div className="err">{err}</div>}
        <button type="submit" disabled={busy}>{busy ? "..." : t("Kirish")}</button>
        <div className="login-langs"><LangSelect lang={lang} onLang={onLang} className="select sm" /></div>
        <small>{t("Standart")}: <code>admin</code> / <code>admin123</code></small>
      </form>
    </div>
  );
}

export default function App() {
  const [authed, setAuthed] = useState(!!getToken());
  // Ochiq sahifa URL'dan (#/telegram): refresh qilinsa o'sha sahifa qoladi
  const [view, setViewState] = useState(() => readRoute().view || "overview");
  const setView = useCallback((v) => {
    setViewState(v);
    const { params } = readRoute();
    // boshqa sahifaga o'tilsa ochiq xodim profili yopiladi, oraliq sanalari saqlanadi
    writeRoute(v, { from: params.from, to: params.to }, { push: true });
  }, []);
  useEffect(() => {
    const onPop = () => setViewState(readRoute().view || "overview");
    window.addEventListener("popstate", onPop);
    window.addEventListener("hashchange", onPop);
    return () => { window.removeEventListener("popstate", onPop); window.removeEventListener("hashchange", onPop); };
  }, []);
  const [lang, setLangState] = useState(getLang());
  const [theme, setTheme] = useState(() => { try { return localStorage.getItem("qalqon_theme") || "light"; } catch { return "light"; } });
  const [pkey, setPkey] = useState(() => { try { return localStorage.getItem("hp_period") || "7"; } catch { return "7"; } });
  const [custom, setCustomState] = useState(() => {
    const { params } = readRoute();
    return { from: params.from || "", to: params.to || "" };
  });
  const setCustom = (c) => {
    setCustomState(c);
    const { view: v, params } = readRoute();
    writeRoute(v || "overview", { ...params, from: c.from, to: c.to });
  };
  const [overview, setOverview] = useState(null);
  const [eventTypes, setEventTypes] = useState([]);
  const [agents, setAgents] = useState([]);
  const [error, setError] = useState("");
  const user = getUser();

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("qalqon_theme", theme); } catch { /* */ }
  }, [theme]);
  useEffect(() => { setLang(lang); document.title = `HP DLP — ${t("Panel")}`; }, [lang]);
  function changeLang(code) { setLang(code); setLangState(code); }
  function changePeriod(k) { setPkey(k); try { localStorage.setItem("hp_period", k); } catch { /* */ } }
  const period = makePeriod(pkey, custom);
  const pqKey = `${period.from || ""}|${period.to || ""}`;

  const loadGlobal = useCallback(async () => {
    try {
      const pq = periodQuery(period);
      const [ov, et, ag] = await Promise.all([api.overview(pq), api.eventTypes(24, pq), api.agents(200, 0)]);
      setOverview(ov); setEventTypes(et); setAgents(ag.items); setError("");
    } catch (e) {
      if (e.message === "401") { logout(); return; }
      setError("offline");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pqKey]);

  useEffect(() => {
    if (!authed) return;
    loadGlobal();
    const id = setInterval(loadGlobal, 5000);
    return () => clearInterval(id);
  }, [authed, loadGlobal]);

  function logout() { setToken(""); setUser(null); setAuthed(false); }

  if (!authed) return <Login onDone={() => setAuthed(true)} lang={lang} onLang={changeLang} />;

  const amap = {};
  agents.forEach((a) => { amap[a.id] = a.display_name || a.full_name || a.hostname; });

  const role = user?.role;
  const navItems = NAV.filter((n) => !n.roles || n.roles.includes(role));
  const groups = GROUPS.filter((g) => navItems.some((n) => n.g === g.key));
  const current = navItems.some((n) => n.key === view) ? view : "overview";
  const curNav = navItems.find((n) => n.key === current);
  const group = curNav?.g || "mon";

  const views = {
    overview: <Overview overview={overview} eventTypes={eventTypes} amap={amap} canContent={["superadmin", "admin", "operator"].includes(role)} />,
    agents: <Agents role={role} />,
    employees: <Employees role={role} />,
    events: <Events amap={amap} agents={agents} />,
    dlp: <Detections amap={amap} agents={agents} />,
    appusage: <AppUsage agents={agents} />,
    reports: <Reports />,
    worktime: <WorkTime />,
    web: <WebSites amap={amap} />,
    filemon: <FileActivity amap={amap} />,
    screenshots: <Screenshots amap={amap} agents={agents} />,
    telegram: <TelegramView amap={amap} agents={agents} period={period} />,
    messages: <Messages amap={amap} />,
    files: <Files amap={amap} agents={agents} />,
    search: <GlobalSearch amap={amap} />,
    policy: <PolicyView role={role} />,
    audit: <Audit />,
    users: <Users me={user} />,
    updates: <AgentUpdates />,
    capabilities: <Capabilities />,
  };
  const badgeVal = { det: overview?.detections_today };

  return (
    <DrillHost amap={amap} period={period} go={setView}>
    <div className="shell">
      <header className="topbar">
        <Brand />
        <div className="groups">
          {groups.map((g) => (
            <button key={g.key} className={group === g.key ? "on" : ""}
              onClick={() => setView(navItems.find((n) => n.g === g.key).key)}>{t(g.label)}</button>
          ))}
        </div>
        <div className="sp" />
        {error ? <span className="err">● {t("Serverga ulanib bo'lmadi")}</span> : <span className="live">● {t("jonli · 5s")}</span>}
        <select className="topsel srv" title={t("Server")}><option>🖧 {t("Markaziy server")}</option></select>
        <LangSelect lang={lang} onLang={changeLang} />
        <button className="iconbtn" title={t("Mavzu")} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>◐</button>
        <div className="user">
          <div className="avatar">{(user?.username || "?").slice(0, 2)}</div>
          <span className="uname">{user?.username} <span className="role-tag">{user?.role}</span></span>
        </div>
        <button className="iconbtn" title={t("Chiqish")} onClick={logout}>⏻</button>
      </header>

      <nav className="subnav">
        {navItems.filter((n) => n.g === group).map((n) => (
          <button key={n.key} className={current === n.key ? "active" : ""} onClick={() => setView(n.key)}>
            {t(n.label)}
            {n.badge && badgeVal[n.badge] > 0 && <span className="badge">{badgeVal[n.badge]}</span>}
          </button>
        ))}
      </nav>

      <main className="main">
        <div className="pagehead">
          <div>
            <div className="crumb">{t(GROUPS.find((g) => g.key === group)?.label)}</div>
            <h1>{t(curNav?.label)}</h1>
          </div>
          <div className="sp" />
          {!NO_PERIOD.has(current) && (
            <div className="period">
              {pkey === "custom" && (
                <>
                  <input type="date" className="select sm" value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} title={t("Dan")} />
                  <input type="date" className="select sm" value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} title={t("Gacha")} />
                </>
              )}
              <div className="seg">
                {PERIODS.map((p) => <button key={p.k} className={pkey === p.k ? "on" : ""} onClick={() => changePeriod(p.k)}>{t(p.l)}</button>)}
              </div>
            </div>
          )}
        </div>
        <div className="content">{views[current]}</div>
      </main>
    </div>
    </DrillHost>
  );
}
