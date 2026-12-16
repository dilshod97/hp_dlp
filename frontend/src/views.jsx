import { useState, useEffect, useRef, Fragment, createContext, useContext } from "react";
import {
  Kpi, Panel, Chip, Empty, Pager, usePaged,
  SEV, TYPE_LABEL, timeAgo, hhmm, eventDesc, toDate,
} from "./ui.jsx";
import { api, mediaUrl, safeHref } from "./api.js";
import { readRoute, setRouteParam } from "./route.js";
import { t, getLocale } from "./i18n.js";

const nm = (amap, id) => amap[id] || `#${id}`;
function fmtDur(sec) {
  sec = Math.round(sec || 0);
  if (sec < 60) return `${sec}s`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m ${sec % 60}s`;
  return `${Math.floor(sec / 3600)}h ${Math.floor((sec % 3600) / 60)}m`;
}
function fmtSize(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
const KIND_LABEL = { card: "Karta", passport: "Pasport", keyword: "Kalit so'z" };
const kindText = (kinds) => (kinds || "").split(",").filter(Boolean).map((k) => t(KIND_LABEL[k] || k)).join(", ");

function SearchBox({ value, onChange, placeholder }) {
  return <input className="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder || t("Qidirish...")} />;
}

// Qidiruvli ro'yxat (ko'p xodim/dastur uchun) — yozib qidirib tanlaysiz
function SearchSelect({ options, value, onChange, placeholder }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const cur = options.find((o) => String(o.value) === String(value));
  const list = options.filter((o) => o.label.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="combo">
      <input className="select combo-input" value={open ? q : (cur ? cur.label : "")}
        placeholder={placeholder || t("Qidirish...")}
        onFocus={() => { setOpen(true); setQ(""); }}
        onChange={(e) => setQ(e.target.value)}
        onBlur={() => setTimeout(() => setOpen(false), 150)} />
      {open && (
        <div className="combo-list">
          {list.slice(0, 80).map((o) => (
            <div key={o.value} className="combo-item"
              onMouseDown={() => { onChange(o.value); setOpen(false); setQ(""); }}>{o.label}</div>
          ))}
          {list.length === 0 && <div className="combo-item muted">{t("Topilmadi")}</div>}
        </div>
      )}
    </div>
  );
}
const agentOptions = (agents) => [
  { value: "all", label: t("Barcha xodimlar") },
  ...agents.map((a) => ({ value: String(a.id), label: a.display_name || a.full_name || a.hostname })),
];

// Ro'yxatlar uchun oddiy ustun filtri (tur, kanal, manba...)
function FilterSelect({ value, onChange, options, allLabel }) {
  return (
    <select className="fsel" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{allLabel}</option>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}
// Hodisa turlari (filter uchun) — TYPE_LABEL'dan tarjima bilan
const EVENT_TYPE_KEYS = ["active_window", "keyboard", "usb", "printer", "software", "process",
  "session", "clipboard", "file_monitor", "web", "telegram", "email", "screenshot"];
const typeOptions = () => EVENT_TYPE_KEYS.map((k) => ({ value: k, label: t(TYPE_LABEL[k] || k) }));
// Fayl kanallari (filter uchun)
const channelOptions = () => [
  { value: "usb", label: "USB" }, { value: "telegram", label: "Telegram" },
  { value: "clipboard", label: t("Bufer") }, { value: "file", label: t("Papka/Fayl") },
  { value: "web", label: t("Veb") }, { value: "email", label: "E-mail" },
];

// Eksport tugmalari (Excel / PDF / CSV) — joriy ko'rinishni yoki hisobotni fayl qilib yuklab olish.
// `run(fmt)` — api.downloadExport(...) yoki api.downloadReport(...) ni chaqiradi.
function ExportButtons({ run }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  async function go(fmt) {
    setBusy(fmt); setErr("");
    try { await run(fmt); }
    catch { setErr(t("Eksport qilinmadi")); setTimeout(() => setErr(""), 4000); }
    finally { setBusy(""); }
  }
  return (
    <div className="exportbtns" title={t("Yuklab olish")}>
      <span className="exportlbl">{t("Eksport")}:</span>
      <button type="button" className="mini" disabled={!!busy} onClick={() => go("xlsx")}>{busy === "xlsx" ? "…" : "Excel"}</button>
      <button type="button" className="mini" disabled={!!busy} onClick={() => go("pdf")}>{busy === "pdf" ? "…" : "PDF"}</button>
      <button type="button" className="mini" disabled={!!busy} onClick={() => go("csv")}>{busy === "csv" ? "…" : "CSV"}</button>
      {err && <span className="err-inline">{err}</span>}
    </div>
  );
}

// ---------- Umumiy kontekst: davr filtri + svoddan ochish (drill-down) ----------
export const AppCtx = createContext(null);
const NOOP_CTX = { period: null, pq: {}, pk: "", amap: {}, emap: {}, employees: [], employeeOfAgent: () => null, reloadEmployees: () => {},
  drill: () => {}, openEvent: () => {}, openFile: () => {}, openDetection: () => {}, openEmployee: () => {}, go: () => {} };
function useApp() { return useContext(AppCtx) || NOOP_CTX; }

// Xodim nomi: bosilsa — xodim profili (Telegram, hodisalar, fayllar...) ochiladi.
// Yozuvda employee_id bo'lsa — o'sha PAYTDAGI xodim (kompyuter keyin boshqaga o'tgan bo'lsa ham to'g'ri).
// Faqat qurilma (id) berilsa — hozir unga biriktirilgan xodim.
function Emp({ id, eid, row, name }) {
  const { amap, emap, openEmployee, employeeOfAgent } = useApp();
  const aid = id ?? row?.agent_id;
  const e = eid ?? row?.employee_id ?? (aid != null ? employeeOfAgent(Number(aid)) : null);
  const label = name || (e && emap[e]) || nm(amap, aid);
  return (
    <button className="linkcell" title={t("Xodim profili")}
      onClick={(ev) => { ev.stopPropagation(); if (e) openEmployee(Number(e)); }}>{label}</button>
  );
}
function localDayISO(ymd, plusDays = 0) {
  const [y, m, d] = String(ymd).split("-").map(Number);
  return new Date(y, m - 1, d + plusDays).toISOString();
}
// Davr (mahalliy kunlar) -> server uchun aniq UTC chegaralar: from = kun boshi, to = keyingi kun boshi
export function periodQuery(p) {
  const o = {};
  if (p?.from) o.from = localDayISO(p.from);
  if (p?.to) o.to = localDayISO(p.to, 1);
  return o;
}

// ---------- Boshqaruv paneli ----------
const EMPTY_PAGE = Promise.resolve({ items: [], total: 0 });
export function Overview({ overview, eventTypes, amap, canContent = true }) {
  const { pq, pk, period, drill: drill0, go, openDetection } = useApp();
  const drill = canContent ? drill0 : () => {};
  const o = overview;
  const det = usePaged((l, of) => (canContent ? api.detections(l, of, pq) : EMPTY_PAGE), { size: 6, deps: [pk, canContent] });
  const ev = usePaged((l, of) => (canContent ? api.events(l, of, pq) : EMPTY_PAGE), { size: 8, deps: [pk, canContent] });
  const max = Math.max(1, ...eventTypes.map((e) => e.count));
  const plabel = period?.label || t("so'nggi 24 soat");

  return (
    <div className="view">
      <div className="kpis">
        <Kpi label={t("Faol agentlar")} value={o ? `${o.agents_online}/${o.agents_total}` : "—"} hint={t("so'nggi 5 daqiqada")} onClick={() => go("agents")} />
        <Kpi label={t("Hodisalar")} value={o ? o.events_today : "—"} hint={plabel}
          onClick={() => drill({ kind: "events", title: t("Hodisalar"), filter: {} })} />
        <Kpi label={t("Maxfiy ma'lumot")} value={o ? o.detections_today : "—"} accent="crit" hint={plabel}
          onClick={() => drill({ kind: "detections", title: t("Maxfiy ma'lumot aniqlashlari"), filter: {} })} />
        <Kpi label={t("Ogohlantirishlar")} value={o ? o.alerts_today : "—"} hint={t("O'rta va Yuqori")}
          onClick={() => drill({ kind: "events", title: t("Ogohlantirishlar"), filter: { severities: "warn,crit" } })} />
      </div>

      <div className="grid-2">
        <Panel title={t("Hodisalar turlari bo'yicha")} sub={plabel}>
          {eventTypes.length === 0 ? <Empty>{t("Hali hodisa yo'q")}</Empty> : (
            <div className="bars">
              {eventTypes.map((e) => (
                <div className="bar-row click" key={e.type} title={t("Batafsil ko'rish")}
                  onClick={() => drill({ kind: "events", title: t(TYPE_LABEL[e.type] || e.type), filter: { type: e.type } })}>
                  <span className="bar-name">{t(TYPE_LABEL[e.type] || e.type)}</span>
                  <div className="bar-track"><div className="bar-fill" style={{ width: `${(e.count / max) * 100}%` }} /></div>
                  <span className="bar-val">{e.count}</span>
                </div>
              ))}
            </div>
          )}
        </Panel>

        {canContent && <Panel title={t("So'nggi maxfiy ma'lumotlar")}>
          {det.items.length === 0 ? <Empty>{t("Aniqlanmagan")}</Empty> : (
            <div className="feed">
              {det.items.map((d) => (
                <div className="feed-item click" key={d.id} onClick={() => openDetection(d)} title={t("Batafsil ko'rish")}>
                  <span className="sev crit" />
                  <div className="feed-main">
                    <div className="feed-title">{d.snippet}</div>
                    <div className="feed-meta">{nm(amap, d.agent_id)} · {kindText(d.kinds)} · {d.source === "file" ? t("fayl") : t("yozishma")} · {hhmm(d.occurred_at)}</div>
                  </div>
                  <Chip sev="crit" />
                </div>
              ))}
            </div>
          )}
        </Panel>}
      </div>

      {canContent ? (
        <Panel title={t("So'nggi hodisalar")}>
          <EventsTable events={ev.items} amap={amap} />
        </Panel>
      ) : <p className="note">{t("Sizning rolingiz (auditor) xodimlarning shaxsiy kuzatuv ma'lumotlarini ko'rmaydi — faqat umumiy statistika va audit jurnali.")}</p>}
    </div>
  );
}

// ---------- Agentlar ----------
export function Agents({ role }) {
  const canEdit = role === "superadmin" || role === "admin";
  const { items, total, page, setPage, size, reload } = usePaged(api.agents, { size: 25 });
  const { employees, reloadEmployees } = useApp();
  const [editing, setEditing] = useState(null);
  const [moving, setMoving] = useState(null);
  const [locking, setLocking] = useState(null);
  async function unlock(a) {
    if (!window.confirm(t("{h} kompyuterini blokdan chiqarasizmi?", { h: a.hostname }))) return;
    try { await api.unlockAgent(a.id); reload(); } catch { /* */ }
  }
  async function toggleUsb(a) {
    const on = !a.lock_usb;
    const msg = on ? t("{h}: USB (olib yuriladigan disk) yozuvini bloklaysizmi?", { h: a.hostname })
                   : t("{h}: USB blokini ochasizmi?", { h: a.hostname });
    if (!window.confirm(msg)) return;
    try { await api.usbBlockAgent(a.id, on); reload(); } catch { /* */ }
  }
  const holders = (a) => employees.filter((e) => e.devices.some((d) => d.agent_id === a.id));
  const [q, setQ] = useState("");
  const name = (a) => a.display_name || a.full_name || a.hostname;
  const list = items.filter((a) => `${name(a)} ${a.hostname} ${a.ip_address || ""} ${a.note || ""}`.toLowerCase().includes(q.toLowerCase()));

  return (
    <>
      <Panel title={t("Agentlar")} sub={t("{n} ta", { n: total })} right={<SearchBox value={q} onChange={setQ} placeholder={t("Ism, kompyuter, IP...")} />}>
        <div className="tbl-wrap">
          <table>
            <thead><tr><th>{t("Hozirgi xodim")}</th><th>{t("Kompyuter")}</th><th>{t("IP")}</th><th>{t("OT")}</th><th>{t("Qurilma")}</th><th>{t("Versiya")}</th><th>{t("Faollik")}</th><th>{t("Holat")}</th>{canEdit && <th></th>}</tr></thead>
            <tbody>
              {list.map((a) => (
                <tr key={a.id} className={a.active ? "" : "row-off"}>
                  <td>
                    {holders(a).length ? holders(a).map((e) => <div key={e.id}><Emp eid={e.id} />{e.auto && <span className="chip warn" title={t("Yangi Windows akkaunti — ismini tasdiqlang")}>{t("Avtomatik")}</span>}</div>)
                      : <span className="sub">{t("Biriktirilmagan")}</span>}
                    {a.last_os_user && <div className="sub mono">{a.last_os_user}</div>}
                    {a.note && <div className="sub">{a.note}</div>}
                  </td>
                  <td className="mono">{a.hostname}</td>
                  <td className="mono">{a.ip_address || "—"}</td>
                  <td>{a.os_name || "—"}</td>
                  <td><DeviceInfo s={a.sysinfo} /></td>
                  <td className="mono">{a.agent_version || "—"}</td>
                  <td>{timeAgo(a.last_seen)}</td>
                  <td>{(a.lock_screen || a.lock_isolate)
                    ? <span className="chip crit" title={`${a.lock_reason || ""} · ${a.lock_by || ""}`}>
                        🔒 {[a.lock_screen && t("ekran"), a.lock_isolate && t("tarmoq")].filter(Boolean).join(" + ")}
                        {" · "}{a.lock_applied_at ? t("qo'llandi") : t("kutilmoqda")}</span>
                    : a.active ? <Chip sev="info">{t("Faol")}</Chip> : <span className="chip off">{t("Ishdan bo'shagan")}</span>}</td>
                  {canEdit && <td className="nowrap">
                    {(a.lock_screen || a.lock_isolate)
                      ? <button className="mini" onClick={() => unlock(a)}>🔓 {t("Ochish")}</button>
                      : <button className="mini danger" onClick={() => setLocking(a)}>🔒 {t("Bloklash")}</button>}{" "}
                    <button className={`mini ${a.lock_usb ? "danger" : ""}`} onClick={() => toggleUsb(a)}
                      title={t("Olib yuriladigan disklarga (USB) yozishni to'sish")}>
                      {a.lock_usb ? `🚫 ${t("USB ochish")}` : `🔌 ${t("USB bloklash")}`}</button>{" "}
                    <button className="mini" onClick={() => setMoving(a)} title={t("Kompyuter boshqa xodimga o'tdi")}>{t("O'tkazish")}</button>{" "}
                    <button className="mini" onClick={() => setEditing(a)}>{t("Tahrirlash")}</button></td>}
                </tr>
              ))}
              {list.length === 0 && <tr><td colSpan="9"><Empty>{t("Topilmadi")}</Empty></td></tr>}
            </tbody>
          </table>
        </div>
        <Pager page={page} size={size} total={total} onPage={setPage} />
      </Panel>
      {editing && <AgentEdit agent={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} />}
      {locking && <LockDialog agent={locking} holders={holders(locking)} onClose={() => { setLocking(null); reload(); }} />}
      {moving && <TransferDialog agent={moving} current={holders(moving)} employees={employees}
        onClose={() => setMoving(null)} onDone={() => { setMoving(null); reload(); reloadEmployees(); }} />}
    </>
  );
}

// Qurilma ma'lumotlari (agent 0.6.4+): qisqa ko'rinish, to'liq — ustiga olib borilganda
function DeviceInfo({ s }) {
  if (!s) return <span className="muted small" title={t("Agent 0.6.4 va undan yangi versiyalar yuboradi")}>—</span>;
  const cpu = (s.cpu || "").replace(/\(R\)|\(TM\)|CPU|@.*$/gi, "").replace(/\s+/g, " ").trim();
  const full = [
    s.vendor || s.model ? `${s.vendor || ""} ${s.model || ""}`.trim() : null,
    s.serial ? `${t("Seriya")}: ${s.serial}` : null,
    s.cpu ? `${t("Protsessor")}: ${s.cpu}${s.cores ? ` (${s.cores} ${t("yadro")})` : ""}` : null,
    s.ram_gb ? `${t("Xotira")}: ${s.ram_gb} GB` : null,
    s.disk_total_gb ? `${t("Disk")}: ${s.disk_free_gb} / ${s.disk_total_gb} GB ${t("bo'sh")}` : null,
    s.os || null,
    s.uptime_h != null ? `${t("Ishlab turibdi")}: ${s.uptime_h} ${t("soat")}` : null,
    s.ips?.length ? `IP: ${s.ips.join(", ")}` : null,
  ].filter(Boolean).join("\n");
  const low = s.disk_total_gb && s.disk_free_gb / s.disk_total_gb < 0.1;
  return (
    <div className="devinfo" title={full}>
      <div>{cpu || s.arch || "—"}{s.cores ? ` · ${s.cores} ${t("yadro")}` : ""}{s.ram_gb ? ` · ${s.ram_gb} GB` : ""}</div>
      {s.disk_total_gb ? <div className={`sub ${low ? "warn-text" : ""}`}>{t("Disk")}: {s.disk_free_gb}/{s.disk_total_gb} GB {t("bo'sh")}</div> : null}
    </div>
  );
}

// Masofadan bloklash: ekran va/yoki tarmoqdan ajratish. Ochish kodi faqat shu yerda bir marta ko'rsatiladi.
function LockDialog({ agent, holders, onClose }) {
  const [screen, setScreen] = useState(true);
  const [isolate, setIsolate] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState(null);
  async function save() {
    setBusy(true); setErr("");
    try { setDone(await api.lockAgent(agent.id, { screen, isolate, reason: reason.trim() })); }
    catch (e) { setErr(e.detail || t("Saqlab bo'lmadi")); } finally { setBusy(false); }
  }
  return (
    <div className="modal-bg" onClick={done ? onClose : undefined}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3>🔒 {t("Kompyuterni bloklash")}</h3>
        <p className="sub">🖥 <b className="mono">{agent.hostname}</b> · {holders.map((h) => h.full_name).join(", ") || t("Biriktirilmagan")}</p>
        {done ? (<>
          <p>{t("Buyruq yuborildi. Agent ~3 soniyada bloklaydi (tarmoqdan ajratish — 1 daqiqagacha).")}</p>
          <div className="unlock-code">
            <div className="sub">{t("Bir martalik ochish kodi (server bilan aloqa bo'lmasa, kompyuterda kiritiladi). Faqat hozir ko'rsatiladi — yozib oling:")}</div>
            <div className="mono code">{done.unlock_code}</div>
          </div>
          <div className="modal-actions"><button className="primary" onClick={onClose}>{t("Yopish")}</button></div>
        </>) : (<>
          <label className="check"><input type="checkbox" checked={screen} onChange={(e) => setScreen(e.target.checked)} /> {t("Ekranni bloklash — xodim kompyuterdan foydalana olmaydi")}</label>
          <label className="check"><input type="checkbox" checked={isolate} onChange={(e) => setIsolate(e.target.checked)} /> {t("Tarmoqdan ajratish — internet, Telegram, pochta uziladi (faqat DLP serveri qoladi)")}</label>
          <label>{t("Sabab")}<input value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("Masalan: maxfiy hujjat USB'ga ko'chirildi")} autoFocus /></label>
          <p className="note">{t("Bloklash qayta yuklashdan keyin ham saqlanadi. Har harakat audit jurnaliga yoziladi.")}</p>
          {err && <div className="err">{err}</div>}
          <div className="modal-actions">
            <button className="ghost" onClick={onClose}>{t("Bekor qilish")}</button>
            <button className="danger" disabled={busy || reason.trim().length < 3 || !(screen || isolate)} onClick={save}>{t("Bloklash")}</button>
          </div>
        </>)}
      </div>
    </div>
  );
}

// Kompyuterni boshqa xodimga o'tkazish: shu paytdan keyingi yozuvlar yangi xodimga, oldingilari eskisida qoladi
function TransferDialog({ agent, current, employees, onClose, onDone }) {
  const [mode, setMode] = useState("new");
  const [name, setName] = useState("");
  const [position, setPosition] = useState("");
  const [department, setDepartment] = useState("");
  const [target, setTarget] = useState("");
  const [onlyUser, setOnlyUser] = useState(false);
  const [deact, setDeact] = useState(true);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const others = employees.filter((e) => !current.some((c) => c.id === e.id));
  async function save() {
    setBusy(true); setErr("");
    const body = { reason: reason || null, deactivate_previous: deact,
      os_user: onlyUser ? agent.last_os_user : null,
      ...(mode === "new" ? { new_employee: { full_name: name.trim(), position: position || null, department: department || null } }
                         : { employee_id: Number(target) }) };
    try { await api.transferAgent(agent.id, body); onDone(); }
    catch (e) { setErr(e.detail || t("Saqlab bo'lmadi")); } finally { setBusy(false); }
  }
  const ok = mode === "new" ? name.trim().length > 0 : !!target;
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3>{t("Kompyuterni boshqa xodimga o'tkazish")}</h3>
        <p className="sub">🖥 <b className="mono">{agent.hostname}</b> · {t("hozir")}: {current.map((c) => c.full_name).join(", ") || t("Biriktirilmagan")}</p>
        <p className="note">{t("Shu paytdan keyingi barcha yozuvlar yangi xodimga yoziladi. Oldingi ishlar (hodisalar, fayllar, Telegram, skrinshotlar) eski xodimda qoladi va o'zgarmaydi.")}</p>
        <div className="seg" style={{ marginBottom: 10 }}>
          <button className={mode === "new" ? "on" : ""} onClick={() => setMode("new")}>{t("Yangi xodim")}</button>
          <button className={mode === "existing" ? "on" : ""} onClick={() => setMode("existing")}>{t("Mavjud xodim")}</button>
        </div>
        {mode === "new" ? (<>
          <label>{t("F.I.Sh.")}<input value={name} onChange={(e) => setName(e.target.value)} autoFocus /></label>
          <label>{t("Lavozim")}<input value={position} onChange={(e) => setPosition(e.target.value)} /></label>
          <label>{t("Bo'lim")}<input value={department} onChange={(e) => setDepartment(e.target.value)} /></label>
        </>) : (
          <label>{t("Xodim")}<select value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">—</option>
            {others.map((e) => <option key={e.id} value={e.id}>{e.full_name}{e.department ? ` (${e.department})` : ""}</option>)}
          </select></label>
        )}
        <label>{t("Sabab")}<input value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("Masalan: oldingi xodim ishdan bo'shadi")} /></label>
        <label className="check"><input type="checkbox" checked={deact} onChange={(e) => setDeact(e.target.checked)} /> {t("Oldingi xodimni \"ishdan ketgan\" deb belgilash")}</label>
        {agent.last_os_user && <label className="check"><input type="checkbox" checked={onlyUser} onChange={(e) => setOnlyUser(e.target.checked)} /> {t("Faqat shu Windows akkaunti uchun")}: <span className="mono">{agent.last_os_user}</span></label>}
        {err && <div className="err">{err}</div>}
        <div className="modal-actions">
          <button className="ghost" onClick={onClose}>{t("Bekor qilish")}</button>
          <button className="primary" disabled={!ok || busy} onClick={save}>{t("O'tkazish")}</button>
        </div>
      </div>
    </div>
  );
}

// Xodimlar ro'yxati: ism/lavozim/bo'lim, hozirgi kompyuterlari, holati (ishlaydi / ketgan / avtomatik)
export function Employees({ role }) {
  const canEdit = role === "superadmin" || role === "admin";
  const { employees, reloadEmployees, openEmployee } = useApp();
  const [q, setQ] = useState("");
  const [show, setShow] = useState("active");
  const [editing, setEditing] = useState(null);
  const list = employees.filter((e) => (show === "all" || (show === "active" ? e.active : !e.active))
    && `${e.full_name} ${e.position || ""} ${e.department || ""} ${e.devices.map((d) => `${d.hostname} ${d.os_user || ""}`).join(" ")}`
      .toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <Panel title={t("Xodimlar")} sub={t("{n} ta", { n: list.length })}
        right={<div className="row-gap">
          <div className="seg">{[["active", "Ishlaydi"], ["left", "Ishdan ketgan"], ["all", "Hammasi"]].map(([k, l]) =>
            <button key={k} className={show === k ? "on" : ""} onClick={() => setShow(k)}>{t(l)}</button>)}</div>
          <SearchBox value={q} onChange={setQ} placeholder={t("Ism, bo'lim, kompyuter...")} />
          {canEdit && <button className="primary" onClick={() => setEditing({})}>+ {t("Xodim")}</button>}
        </div>}>
        <p className="note">{t("Xodim va kompyuter alohida: har bir yozuv kelgan paytdagi xodimga biriktiriladi. Yangi Windows akkaunti paydo bo'lsa, avtomatik yangi xodim yaratiladi — ismini tasdiqlang.")}</p>
        <div className="tbl-wrap">
          <table>
            <thead><tr><th>{t("Xodim")}</th><th>{t("Lavozim")}</th><th>{t("Bo'lim")}</th><th>{t("Kompyuter")}</th><th>{t("Faollik")}</th><th>{t("Holat")}</th>{canEdit && <th></th>}</tr></thead>
            <tbody>
              {list.map((e) => (
                <tr key={e.id} className={`click ${e.active ? "" : "row-off"}`} onClick={() => openEmployee(e.id)}>
                  <td><b>{e.full_name}</b>{e.auto && <span className="chip warn" title={t("Yangi Windows akkaunti — ismini tasdiqlang")}>{t("Avtomatik")}</span>}</td>
                  <td>{e.position || "—"}</td><td>{e.department || "—"}</td>
                  <td>{e.devices.length ? e.devices.map((d) => <div key={`${d.agent_id}|${d.os_user || ""}`} className="mono">{d.hostname}{d.os_user ? ` · ${d.os_user}` : ""}</div>) : "—"}</td>
                  <td>{e.last_seen ? timeAgo(e.last_seen) : "—"}</td>
                  <td>{e.active ? <Chip sev="info">{t("Ishlaydi")}</Chip> : <span className="chip off">{t("Ishdan ketgan")}</span>}</td>
                  {canEdit && <td><button className="mini" onClick={(ev) => { ev.stopPropagation(); setEditing(e); }}>{t("Tahrirlash")}</button></td>}
                </tr>))}
              {list.length === 0 && <tr><td colSpan="7"><Empty>{t("Topilmadi")}</Empty></td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
      {editing && <EmployeeEdit emp={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reloadEmployees(); }} />}
    </>
  );
}

function EmployeeEdit({ emp, onClose, onSaved }) {
  const [f, setF] = useState({ full_name: emp.full_name || "", position: emp.position || "", department: emp.department || "",
                               note: emp.note || "", active: emp.id ? emp.active : true });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  async function save() {
    setBusy(true); setErr("");
    const body = { full_name: f.full_name.trim(), position: f.position || null, department: f.department || null, note: f.note || null };
    try { if (emp.id) await api.updateEmployee(emp.id, { ...body, active: f.active }); else await api.createEmployee(body); onSaved(); }
    catch (e) { setErr(e.detail || t("Saqlab bo'lmadi")); } finally { setBusy(false); }
  }
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3>{emp.id ? t("Xodimni tahrirlash") : t("Yangi xodim")}</h3>
        <label>{t("F.I.Sh.")}<input value={f.full_name} onChange={set("full_name")} autoFocus /></label>
        <label>{t("Lavozim")}<input value={f.position} onChange={set("position")} /></label>
        <label>{t("Bo'lim")}<input value={f.department} onChange={set("department")} /></label>
        <label>{t("Izoh")}<input value={f.note} onChange={set("note")} /></label>
        {emp.id && <label className="check"><input type="checkbox" checked={f.active} onChange={set("active")} /> {t("Ishlaydi (belgini olib tashlang — ishdan ketgan)")}</label>}
        {err && <div className="err">{err}</div>}
        <div className="modal-actions">
          <button className="ghost" onClick={onClose}>{t("Bekor qilish")}</button>
          <button className="primary" disabled={!f.full_name.trim() || busy} onClick={save}>{t("Saqlash")}</button>
        </div>
      </div>
    </div>
  );
}

function AgentEdit({ agent, onClose, onSaved }) {
  const [name, setName] = useState(agent.display_name || "");
  const [note, setNote] = useState(agent.note || "");
  const [active, setActive] = useState(agent.active);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function save() {
    setBusy(true); setErr("");
    try { await api.updateAgent(agent.id, { display_name: name, note, active }); onSaved(); }
    catch { setErr(t("Saqlab bo'lmadi")); } finally { setBusy(false); }
  }
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3>{t("Agentni tahrirlash")}</h3>
        <div className="auto-row"><span>{t("Kompyuter")}</span><b className="mono">{agent.hostname}</b></div>
        <div className="auto-row"><span>{t("IP")}</span><b className="mono">{agent.ip_address || "—"}</b></div>
        <label className="fld">{t("Ism-familiya")}<input value={name} onChange={(e) => setName(e.target.value)} placeholder={t("masalan: Alisher Karimov")} /></label>
        <label className="fld">{t("Izoh")}<input value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("masalan: 2026-10-05 da ishdan bo'shadi")} /></label>
        <label className="chk"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> {t("Faol xodim (belgini olsangiz — ishdan bo'shagan)")}</label>
        {err && <div className="err">{err}</div>}
        <div className="modal-actions">
          <button className="ghost" onClick={onClose}>{t("Bekor")}</button>
          <button className="primary" disabled={busy} onClick={save}>{busy ? "..." : t("Saqlash")}</button>
        </div>
      </div>
    </div>
  );
}

// ---------- Hodisalar ----------
function EventsTable({ events, amap, onOpen }) {
  const { openEvent } = useApp();
  const open = onOpen || ((e) => openEvent(e.id));
  return (
    <div className="tbl-wrap">
      <table>
        <thead><tr><th>{t("Vaqt")}</th><th>{t("Xodim")}</th><th>{t("Daraja")}</th><th>{t("Tur")}</th><th>{t("Tavsif")}</th></tr></thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.id} className="click" onClick={() => open(e)} title={t("Batafsil ko'rish")}>
              <td className="mono">{shortWhen(e.occurred_at)}</td>
              <td><Emp row={e} /></td>
              <td><Chip sev={e.severity} /></td>
              <td>{t(TYPE_LABEL[e.type] || e.type)}</td>
              <td>{e.app ? <span className="muted">{e.app} · </span> : null}{eventDesc(e)}</td>
            </tr>
          ))}
          {events.length === 0 && <tr><td colSpan="5"><Empty>{t("Hodisa yo'q")}</Empty></td></tr>}
        </tbody>
      </table>
    </div>
  );
}

export function Events({ amap, agents = [] }) {
  const { pq, pk } = useApp();
  const [sev, setSev] = useState("all");
  const [type, setType] = useState("");
  const [agentId, setAgentId] = useState("all");
  const [q, setQ] = useState("");
  const [qq, setQq] = useState("");
  const filters = { ...pq,
    ...(sev === "all" ? {} : { severity: sev }),
    ...(type ? { type } : {}),
    ...(agentId === "all" ? {} : { agent_id: Number(agentId) }),
    ...(qq ? { q: qq } : {}) };
  const { items, total, page, setPage, size } = usePaged(
    (l, o) => api.events(l, o, filters),
    { size: 25, deps: [sev, type, agentId, pk, qq] },
  );
  const btn = (k, l) => <button className={`filter ${sev === k ? "on" : ""}`} onClick={() => { setSev(k); setPage(0); }}>{t(l)}</button>;
  return (
    <Panel title={t("Barcha hodisalar")} sub={t("{n} ta", { n: total })}
      right={<form className="toolbar" onSubmit={(e) => { e.preventDefault(); setQq(q.trim()); setPage(0); }}>
        <div className="filters">{btn("all", "Hammasi")}{btn("crit", "Yuqori")}{btn("warn", "O'rta")}{btn("info", "Past")}</div>
        <FilterSelect value={type} onChange={(v) => { setType(v); setPage(0); }} options={typeOptions()} allLabel={t("Barcha turlar")} />
        <SearchSelect options={agentOptions(agents)} value={agentId} onChange={(v) => { setAgentId(v); setPage(0); }} placeholder={t("Xodim qidirish...")} />
        <SearchBox value={q} onChange={setQ} placeholder={t("Matn, oyna, dastur... (Enter)")} />
        <ExportButtons run={(fmt) => api.downloadExport("events", fmt, filters)} />
      </form>}>
      <EventsTable events={items} amap={amap} />
      <Pager page={page} size={size} total={total} onPage={setPage} />
    </Panel>
  );
}

// ---------- Maxfiy ma'lumot (DLP aniqlashlar) ----------
function DetectionsTable({ items, amap, onOpen }) {
  return (
    <div className="tbl-wrap">
      <table>
        <thead><tr><th>{t("Vaqt")}</th><th>{t("Xodim")}</th><th>{t("Manba")}</th><th>{t("Tur")}</th><th>{t("Topilgan")}</th></tr></thead>
        <tbody>
          {items.map((d) => (
            <tr key={d.id} className="click" onClick={() => onOpen(d)} title={t("Manbani ochish")}>
              <td className="mono">{shortWhen(d.occurred_at)}</td>
              <td><Emp row={d} /></td>
              <td>{d.source === "file" ? t("Fayl") : t("Yozishma")}</td>
              <td><Chip sev="crit">{kindText(d.kinds)}</Chip></td>
              <td className="snippet">{d.snippet}</td>
            </tr>
          ))}
          {items.length === 0 && <tr><td colSpan="5"><Empty>{t("Aniqlanmagan")}</Empty></td></tr>}
        </tbody>
      </table>
    </div>
  );
}

export function Detections({ amap, agents = [] }) {
  const { pq, pk, openDetection } = useApp();
  const [kind, setKind] = useState("");
  const [source, setSource] = useState("");
  const [agentId, setAgentId] = useState("all");
  const filters = { ...pq,
    ...(kind ? { kind } : {}),
    ...(source ? { source } : {}),
    ...(agentId === "all" ? {} : { agent_id: Number(agentId) }) };
  const { items, total, page, setPage, size } = usePaged(
    (l, o) => api.detections(l, o, filters),
    { size: 25, deps: [pk, kind, source, agentId] });
  const btn = (k, l) => <button className={`filter ${kind === k ? "on" : ""}`} onClick={() => { setKind(k); setPage(0); }}>{t(l)}</button>;
  return (
    <div className="view">
      <p className="note">{t("Siyosatda belgilangan kalit so'zlar, karta va pasport raqamlari yozishma va fayllarda (hujjat ichida va skanerlangan hujjatlarda OCR orqali ham) topilsa, shu yerda chiqadi. Qatorni bosing — manba ochiladi.")}</p>
      <Panel title={t("Maxfiy ma'lumot aniqlashlari")} sub={t("{n} ta", { n: total })}
        right={<div className="toolbar">
          <div className="filters">{btn("", "Hammasi")}{btn("keyword", "Kalit so'z")}{btn("card", "Karta")}{btn("passport", "Pasport")}</div>
          <FilterSelect value={source} onChange={(v) => { setSource(v); setPage(0); }}
            options={[{ value: "file", label: t("Fayl") }, { value: "event", label: t("Yozishma") }]} allLabel={t("Barcha manbalar")} />
          <SearchSelect options={agentOptions(agents)} value={agentId} onChange={(v) => { setAgentId(v); setPage(0); }} placeholder={t("Xodim qidirish...")} />
          <ExportButtons run={(fmt) => api.downloadExport("detections", fmt, filters)} />
        </div>}>
        <DetectionsTable items={items} amap={amap} onOpen={openDetection} />
        <Pager page={page} size={size} total={total} onPage={setPage} />
      </Panel>
    </div>
  );
}

// ---------- Dasturlar ----------
export function AppUsage({ agents }) {
  const { pq, pk, period, drill } = useApp();
  const [agentId, setAgentId] = useState("all");
  const [rows, setRows] = useState([]);
  useEffect(() => {
    let on = true;
    api.appUsage(agentId === "all" ? undefined : Number(agentId), 24, pq).then((r) => { if (on) setRows(r); }).catch(() => {});
    return () => { on = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentId, pk]);
  const max = Math.max(1, ...rows.map((r) => r.seconds));
  const grand = rows.reduce((s, r) => s + r.seconds, 0);
  return (
    <div className="view">
      <p className="note">{t("Dasturlarda o'tkazilgan vaqt ({p}). Jami: {d}. Dasturni bosing — o'sha dasturdagi faollik ochiladi.", { p: period?.label || t("so'nggi 24 soat"), d: fmtDur(grand) })}</p>
      <Panel title={t("Dasturlar bo'yicha vaqt")} sub={t("{n} ta dastur", { n: rows.length })}
        right={<SearchSelect options={agentOptions(agents)} value={agentId} onChange={setAgentId} placeholder={t("Xodim qidirish...")} />}>
        {rows.length === 0 ? <Empty>{t("Ma'lumot yo'q")}</Empty> : (
          <div className="bars">
            {rows.map((r) => (
              <div className="bar-row wide-name click" key={r.app} title={t("Batafsil ko'rish")}
                onClick={() => drill({ kind: "events", title: r.app, filter: { type: "active_window", app: r.app, ...(agentId !== "all" ? { agent_id: agentId } : {}) } })}>
                <span className="bar-name" title={r.app}>{r.app}</span>
                <div className="bar-track"><div className="bar-fill" style={{ width: `${(r.seconds / max) * 100}%` }} /></div>
                <span className="bar-val">{fmtDur(r.seconds)}</span>
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
}

// ---------- Skrinshotlar (xodim filtri + kattalashtirish) ----------
export function Screenshots({ amap, agents = [] }) {
  const { pq, pk } = useApp();
  const [agentId, setAgentId] = useState("all");
  const [zoom, setZoom] = useState(null);
  const { items, total, page, setPage, size } = usePaged(
    (l, o) => api.screenshots(l, o, agentId === "all" ? undefined : Number(agentId), pq),
    { size: 24, deps: [agentId, pk] });
  const aname = (a) => a.display_name || a.full_name || a.hostname;

  return (
    <div className="view">
      <p className="note">{t("Agent oyna almashganda ekran suratini oladi. Kattalashtirish uchun rasmga bosing.")}</p>
      <Panel title={t("Skrinshotlar")} sub={t("{n} ta", { n: total })}
        right={<SearchSelect options={agentOptions(agents)} value={agentId} onChange={(v) => { setAgentId(v); setPage(0); }} placeholder={t("Xodim qidirish...")} />}>
        {items.length === 0 ? <Empty>{t("Hali skrinshot yo'q")}</Empty> : (
          <>
            <div className="shots">
              {items.map((s) => (
                <div className="shot" key={s.id} onClick={() => setZoom(s)} style={{ cursor: "zoom-in" }}>
                  <img src={mediaUrl(s.url)} alt={s.title || t("skrinshot")} loading="lazy" />
                  <div className="shot-meta">
                    <div className="shot-app"><Emp row={s} /></div>
                    <div className="shot-time">{s.app || t("Ekran")} · {hhmm(s.occurred_at)}</div>
                  </div>
                </div>
              ))}
            </div>
            <Pager page={page} size={size} total={total} onPage={setPage} />
          </>
        )}
      </Panel>
      {zoom && (
        <div className="modal-bg" onClick={() => setZoom(null)}>
          <div className="shot-zoom" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>{nm(amap, zoom.agent_id)}</h3>
              <span className="muted">{zoom.app || t("Ekran")} · {hhmm(zoom.occurred_at)}</span>
            </div>
            <img src={mediaUrl(zoom.url)} alt={zoom.title || t("skrinshot")} />
            <div className="modal-actions">
              <a className="ghost" href={mediaUrl(zoom.url)} target="_blank" rel="noreferrer">{t("Yangi oynada")}</a>
              <button className="primary" onClick={() => setZoom(null)}>{t("Yopish")}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ---------- Yozishmalar (klaviatura, clipboard, telegram, email) ----------
const APP_NAME = {
  "telegram.exe": "Telegram", "chrome.exe": "Chrome", "msedge.exe": "Edge",
  "firefox.exe": "Firefox", "outlook.exe": "Outlook", "code.exe": "VS Code",
  "excel.exe": "Excel", "winword.exe": "Word", "windowsterminal.exe": "Terminal",
};
function appLabel(app) {
  if (!app) return "—";
  return APP_NAME[app.toLowerCase()] || app.replace(/\.exe$/i, "");
}
// Oyna sarlavhasidan kontekst (kim bilan): "‎Ali – (2)" -> "Ali"
function msgContext(e) {
  let t = (e.title || "").replace(/[‎‏‪-‮]/g, "").trim(); // ko'rinmas belgilar
  if (!t) return "";
  t = t.replace(/^\(\d+\)\s*/, "").trim(); // boshida "(1) " - o'qilmagan xabar soni
  t = t.replace(/\s*[—–-]\s*(Telegram|Google Chrome|Microsoft\s*Edge|Mozilla Firefox|Opera|Brave|Outlook).*$/i, "").trim();
  t = t.replace(/\s*[—–-]?\s*\(\d+\)\s*$/, "").trim(); // "Py – (2)" / "Py (2)" -> "Py"
  return t;
}

// Qidiruv so'zini matnda sariq bilan belgilaydi (Datagaze uslubida)
function highlight(text, q) {
  if (!q || !text) return text;
  const i = text.toLowerCase().indexOf(q.toLowerCase());
  if (i < 0) return text;
  return (<>{text.slice(0, i)}<mark className="hl">{text.slice(i, i + q.length)}</mark>{text.slice(i + q.length)}</>);
}

function fmtDateTime(iso) {
  const d = toDate(iso);
  return d.toLocaleString(getLocale(), { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

// Global qidiruv — barcha kanallar (klaviatura/clipboard/telegram/email/veb) + fayllar bo'yicha
export function GlobalSearch({ amap }) {
  const { pq, openEvent, openFile } = useApp();
  const [q, setQ] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [res, setRes] = useState(null);   // {items,total,window,capped,q}
  const [page, setPage] = useState(0);
  const [busy, setBusy] = useState(false);
  const size = 50;

  async function load(p, query) {
    setBusy(true);
    try {
      // o'z sanalari kiritilmasa — umumiy davr filtri qo'llanadi
      const extra = (from || to) ? periodQuery({ from, to }) : pq;
      const r = await api.search(query, size, p * size, extra);
      setRes({ ...r, q: query });
    } catch { setRes({ items: [], total: 0, q: query }); }
    finally { setBusy(false); }
  }
  function run(e) { e.preventDefault(); const query = q.trim(); if (!query) return; setPage(0); load(0, query); }
  function goto(p) { setPage(p); load(p, res.q); }

  const total = res?.total || 0;
  const windowN = res?.window ?? total;          // sahifalash mumkin bo'lgan (eng yangi) qism
  const pagerTotal = Math.min(total, windowN);
  const sub = !res ? t("Qidiruv so'zini kiriting")
    : t("{n} ta topildi", { n: total }) + (res.capped ? " · " + t("eng yangi {n} ko'rsatiladi (aniqroq qidiring)", { n: windowN }) : "");

  return (
    <div className="view">
      <p className="note">{t("Barcha ushlangan matn (klaviatura, bufer, Telegram, e-mail, veb) va fayllar bo'yicha yagona qidiruv. Topilgan so'z")} <mark className="hl">{t("sariq")}</mark> {t("bilan belgilanadi.")}</p>
      <Panel title={t("Global qidiruv")} sub={sub}
        right={<form className="toolbar" onSubmit={run} style={{ gap: 8 }}>
          <input className="select" type="date" value={from} onChange={(e) => setFrom(e.target.value)} title={t("Dan")} />
          <input className="select" type="date" value={to} onChange={(e) => setTo(e.target.value)} title={t("Gacha")} />
          <SearchBox value={q} onChange={setQ} placeholder={t("Matn, fayl nomi, URL...")} />
          <button className="btn-primary" type="submit" disabled={busy}>{busy ? "..." : t("Qidirish")}</button>
        </form>}>
        {!res ? <Empty>{t("Yuqoridagi maydonga qidiruv so'zini yozing")}</Empty>
          : res.items.length === 0 ? <Empty>{t("Ma'lumot topilmadi. Boshqa so'z yoki sana oralig'ini sinang.")}</Empty>
          : (
            <>
              <div className="tbl-wrap">
                <table>
                  <thead><tr><th>{t("Sana va vaqt")}</th><th>{t("Xodim")}</th><th>{t("Kanal")}</th><th>{t("Matn / Fayl")}</th></tr></thead>
                  <tbody>
                    {res.items.map((r) => (
                      <tr key={`${r.source}-${r.id}`} className="click" title={t("Batafsil ko'rish")}
                        onClick={() => (r.source === "file" ? openFile(r.id) : openEvent(r.id))}>
                        <td className="mono">{fmtDateTime(r.occurred_at)}</td>
                        <td><Emp row={r} /></td>
                        <td>
                          {r.source === "file" ? t("📎 Fayl") : (t(TYPE_LABEL[r.type] || r.channel))}
                          {r.app ? <div className="sub">{appLabel(r.app)}</div> : null}
                        </td>
                        <td>
                          {highlight(r.text, res.q)}
                          {r.source === "file" && <button className="mini dl" onClick={(ev) => { ev.stopPropagation(); downloadCaptured({ id: r.id, filename: r.text }); }} title={t("Yuklab olish")}>⬇</button>}
                          {r.snippet && <div className="sub snipline"><span className="tag">{t("hujjat ichida")}{r.extract_method ? ` · ${r.extract_method.toUpperCase()}` : ""}</span> {highlight(r.snippet, res.q)}</div>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager page={page} size={size} total={pagerTotal} onPage={goto} />
            </>
          )}
      </Panel>
    </div>
  );
}

export function Messages({ amap }) {
  const { pq, pk, openEvent } = useApp();
  const [q, setQ] = useState("");
  const [app, setApp] = useState("all");
  const [apps, setApps] = useState([]);
  useEffect(() => { api.messageApps().then(setApps).catch(() => {}); }, []);
  const { items, total, page, setPage, size } = usePaged(
    (l, o) => api.events(l, o, { ...pq, types: "keyboard,clipboard,telegram,email", ...(app !== "all" ? { app } : {}) }),
    { size: 25, deps: [app, pk] });
  const list = q ? items.filter((e) => `${nm(amap, e.agent_id)} ${e.text || ""} ${e.title || ""} ${appLabel(e.app)}`.toLowerCase().includes(q.toLowerCase())) : items;

  return (
    <div className="view">
      <p className="note">{t("Klaviatura, bufer, Telegram va e-mail orqali yozilgan matnlar. Kontekst = oyna sarlavhasi (masalan Telegram'da kim bilan yozishayotgani).")}</p>
      <Panel title={t("Yozishmalar")} sub={t("{n} ta", { n: total })}
        right={<div className="toolbar">
          <SearchSelect
            options={[{ value: "all", label: t("Barcha dasturlar") }, ...apps.map((a) => ({ value: a, label: appLabel(a) }))]}
            value={app} onChange={(v) => { setApp(v); setPage(0); }} placeholder={t("Dastur qidirish...")} />
          <SearchBox value={q} onChange={setQ} />
        </div>}>
        {list.length === 0 ? <Empty>{t("Topilmadi")}</Empty> : (
          <div className="feed">
            {list.map((e) => {
              const ctx = msgContext(e);
              return (
                <div className="feed-item click" key={e.id} onClick={() => openEvent(e.id)} title={t("Batafsil ko'rish")}>
                  <span className={`sev ${SEV[e.severity]?.cls || "info"}`} />
                  <div className="feed-main">
                    <div className="feed-title">
                      {ctx && <span className="msg-ctx">{ctx}:</span>} {e.text || e.title}
                    </div>
                    <div className="feed-meta">{nm(amap, e.agent_id)} · {appLabel(e.app)} · {t(TYPE_LABEL[e.type] || e.type)} · {hhmm(e.occurred_at)}</div>
                  </div>
                  {e.severity === "crit" && <Chip sev="crit">{t("Maxfiy")}</Chip>}
                </div>
              );
            })}
          </div>
        )}
        <Pager page={page} size={size} total={total} onPage={setPage} />
      </Panel>
    </div>
  );
}

// ---------- Faylni token bilan yuklab olish (audit jurnaliga yoziladi) ----------
async function downloadCaptured(f) {
  try { await api.downloadFile(f.id, f.filename); }
  catch { window.alert(t("Yuklab bo'lmadi")); }
}

// ---------- Telegram: yozishmani qayta tiklash (Datagaze uslubida) ----------
const AV_COLORS = ["#2aa1d8", "#e08a1e", "#0f8b7d", "#8b5cf6", "#dc3545", "#16a34a", "#d4a20c", "#475569"];
function avColor(s) { let h = 0; for (const c of s || "") h = (h * 31 + c.charCodeAt(0)) >>> 0; return AV_COLORS[h % AV_COLORS.length]; }
function initials(s) { const w = (s || "?").trim().split(/\s+/); return ((w[0]?.[0] || "?") + (w[1]?.[0] || "")).toUpperCase(); }
const chatTitle = (c) => c || t("Noma'lum chat");
function shortWhen(iso) {
  const d = toDate(iso);
  return d.toDateString() === new Date().toDateString()
    ? hhmm(iso) : d.toLocaleDateString(getLocale(), { day: "2-digit", month: "2-digit" });
}

export function TelegramView({ amap, agents = [], period, fixedAgentId, fixedEmployeeId }) {
  const { emap } = useApp();
  const [agentId, setAgentId] = useState(fixedAgentId ? String(fixedAgentId) : "all");
  const who = (c) => (c.employee_id && emap[c.employee_id]) || nm(amap, c.agent_id);
  const fixed = fixedAgentId || fixedEmployeeId;
  const [chats, setChats] = useState(null);
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(null);          // { agent_id, chat }
  const [msgs, setMsgs] = useState([]);
  const [mq, setMq] = useState("");
  const [allTraces, setAllTraces] = useState(false);   // tasdiqlanmagan izlar ham (aniq belgi bilan)
  const box = useRef(null);
  const stick = useRef(true);
  const pf = periodQuery(period);

  useEffect(() => {
    let on = true;
    const load = () => api.messengerChats({ ...(agentId === "all" ? {} : { agent_id: agentId }),
      ...(fixedEmployeeId ? { employee_id: fixedEmployeeId } : {}), ...pf })
      .then((r) => {
        if (!on) return;
        setChats(r);
        const same = (c, s) => c.agent_id === s.agent_id && c.chat === s.chat && (c.employee_id || null) === (s.employee_id || null);
        setSel((s) => (s && r.some((c) => same(c, s)))
          ? s : (r[0] ? { agent_id: r[0].agent_id, employee_id: r[0].employee_id, chat: r[0].chat } : null));
      })
      .catch(() => on && setChats([]));
    load();
    const id = setInterval(load, 10000);
    return () => { on = false; clearInterval(id); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentId, period?.from, period?.to]);

  useEffect(() => {
    if (!sel) { setMsgs([]); return undefined; }
    let on = true; stick.current = true;
    const load = () => api.messengerMessages(sel.agent_id, sel.chat, 300, { ...pf, ...(sel.employee_id ? { employee_id: sel.employee_id } : {}),
      ...(allTraces ? { all_traces: true } : {}) })
      .then((r) => on && setMsgs(r)).catch(() => {});
    load();
    const id = setInterval(load, 10000);
    return () => { on = false; clearInterval(id); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sel?.agent_id, sel?.employee_id, sel?.chat, period?.from, period?.to, allTraces]);

  useEffect(() => { const el = box.current; if (el && stick.current) el.scrollTop = el.scrollHeight; }, [msgs]);
  function onScroll() { const el = box.current; if (el) stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }

  const list = (chats || []).filter((c) => !q || `${chatTitle(c.chat)} ${who(c)} ${c.last_text}`.toLowerCase().includes(q.toLowerCase()));
  const shown = mq ? msgs.filter((m) => (m.text || m.file?.filename || "").toLowerCase().includes(mq.toLowerCase())) : msgs;
  const cur = (chats || []).find((c) => sel && c.agent_id === sel.agent_id && c.chat === sel.chat && (c.employee_id || null) === (sel.employee_id || null));
  const dayOf = (iso) => toDate(iso).toLocaleDateString(getLocale(), { day: "2-digit", month: "long", year: "numeric" });
  let lastDay = "";

  return (
    <div className="view">
      {!fixed && <p className="note">{t("Telegram yozishmalari: xodim kim bilan yozishgani, xabarlar va yuborilgan/qabul qilingan fayllar. Chat nomi Telegram oyna sarlavhasidan olinadi.")}</p>}
      <div className="tg">
        <div className="tg-head">
          <div className="tg-ico">✈</div>
          <div className="tg-ttl">
            <div className="ttl">{cur ? chatTitle(cur.chat) : t("Chat tanlang")}</div>
            {cur && <div className="sub2">{who(cur)} · {t("{n} xabar", { n: cur.count })} · {t("{n} fayl", { n: cur.files })}</div>}
          </div>
          <div className="sp" />
          {!fixed && <SearchSelect options={agentOptions(agents)} value={agentId}
            onChange={(v) => { setAgentId(v); setSel(null); }} placeholder={t("Xodim qidirish...")} />}
        </div>
        <div className="tgwrap">
          <aside className="tgchats">
            <div className="tgsearch"><SearchBox value={q} onChange={setQ} placeholder={t("Chatlarni qidirish...")} /></div>
            <div className="tglist">
              {chats === null ? <div className="empty">{t("Yuklanmoqda...")}</div>
                : list.length === 0 ? <div className="empty">{t("Chatlar yo'q")}</div>
                : list.map((c) => {
                  const on = sel && sel.agent_id === c.agent_id && sel.chat === c.chat && (sel.employee_id || null) === (c.employee_id || null);
                  return (
                    <div key={`${c.agent_id}|${c.employee_id || ""}|${c.chat}`} className={`tgchat ${on ? "active" : ""}`}
                      onClick={() => setSel({ agent_id: c.agent_id, employee_id: c.employee_id, chat: c.chat })}>
                      <div className="tgav" style={{ background: c.chat ? avColor(c.chat) : "#94a3b8" }}>{c.chat ? initials(c.chat) : "?"}</div>
                      <div className="tgmeta">
                        <div className="tgname"><span>{chatTitle(c.chat)}</span><time>{c.last_at ? shortWhen(c.last_at) : ""}</time></div>
                        <div className="tglm">{c.last_dir === "out" && <b>{who(c).split(" ")[0]}: </b>}{c.last_text}</div>
                        {agentId === "all" && !fixedEmployeeId && <div className="tgwho">{who(c)}</div>}
                      </div>
                      {c.files > 0 && <span className="tgfiles" title={t("{n} fayl", { n: c.files })}>📎 {c.files}</span>}
                    </div>
                  );
                })}
            </div>
          </aside>
          <section className="tgpane">
            <div className="tgsearch"><SearchBox value={mq} onChange={setMq} placeholder={t("Xabarlarni qidirish...")} />
              <label className="check tgall" title={t("Terilgan, lekin yuborilgani tasdiqlanmagan matn va buferga nusxalangan fayllar ham — alohida belgi bilan")}>
                <input type="checkbox" checked={allTraces} onChange={(e) => setAllTraces(e.target.checked)} /> {t("Barcha izlar")}</label></div>
            <div className="tgmsgs" ref={box} onScroll={onScroll}>
              {!sel ? <div className="tgempty">{t("Chap tomondan chat tanlang")}</div>
                : shown.length === 0 ? <div className="tgempty">{t("Bu chatda xabar yo'q")}</div>
                : shown.map((m) => {
                  const d = dayOf(m.at); const sep = d !== lastDay; lastDay = d;
                  return (
                    <Fragment key={m.id}>
                      {sep && <div className="tgday">{d}</div>}
                      <div className={`bub ${m.direction} ${m.flag ? "flag" : ""} ${m.confirmed === false ? "unconfirmed" : ""}`}
                        title={m.evidence ? `${t("Dalil")}: ${t(m.evidence)}` : undefined}>
                        {m.confirmed === false && <div className="tgunconf">⚠ {t(m.evidence)}</div>}
                        {m.kind === "file" ? (
                          <div className="fcard">
                            <div className="fic">📄</div>
                            <div>
                              <button className="fname" onClick={() => downloadCaptured(m.file)} title={t("Yuklab olish")}>{m.file.filename}</button>
                              <div className="sub">{fmtSize(m.file.size)} · {m.direction === "out" ? t("yuborildi") : t("qabul qilindi")}</div>
                            </div>
                            <button className="mini dl" onClick={() => downloadCaptured(m.file)} title={t("Yuklab olish")}>⬇</button>
                          </div>
                        ) : (
                          <>
                            {m.sender && m.direction === "in" && <div className="tgsender">{m.sender}</div>}
                            {m.forwarded_from && <div className="tgfwd">↪ {t("Uzatilgan")}: {m.forwarded_from}</div>}
                            {m.files?.length ? m.files.map((f, i) => (
                              <div key={i} className="fcard">
                                <div className="fic">📎</div>
                                <div><div className="fname">{f.name}</div>
                                  <div className="sub">{f.size ? `${f.size} · ` : ""}{t("fayl nusxasi olinmagan")}</div></div>
                              </div>
                            )) : <div>{mq ? highlight(m.text, mq) : m.text}</div>}
                          </>
                        )}
                        <time>{m.flag && <span className="flagtxt">{t("Maxfiy")} · </span>}{m.source === "keyboard" ? "⌨ " : ""}{hhmm(m.at)}</time>
                      </div>
                    </Fragment>
                  );
                })}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

// ---------- Umumiy: tur bo'yicha hodisalar jadvali ----------
const ACTION_UZ = { created: "Yaratildi", modified: "O'zgartirildi", deleted: "O'chirildi", moved: "Ko'chirildi" };
function EventsByType({ amap, types, title, note, cols }) {
  const { pq, pk, openEvent } = useApp();
  const [q, setQ] = useState("");
  const [qq, setQq] = useState("");
  const { items, total, page, setPage, size } = usePaged(
    (l, o) => api.events(l, o, { ...pq, types, ...(qq ? { q: qq } : {}) }), { size: 25, deps: [pk, qq] });
  return (
    <div className="view">
      {note && <p className="note">{note}</p>}
      <Panel title={title} sub={t("{n} ta", { n: total })}
        right={<form onSubmit={(e) => { e.preventDefault(); setQq(q.trim()); setPage(0); }}><SearchBox value={q} onChange={setQ} placeholder={t("Qidirish (Enter)...")} /></form>}>
        <div className="tbl-wrap">
          <table>
            <thead><tr><th>{t("Vaqt")}</th><th>{t("Xodim")}</th><th>{t("Daraja")}</th>{cols.map((c) => <th key={c}>{t(c)}</th>)}</tr></thead>
            <tbody>
              {items.map((e) => (
                <tr key={e.id} className="click" onClick={() => openEvent(e.id)} title={t("Batafsil ko'rish")}>
                  <td className="mono">{shortWhen(e.occurred_at)}</td>
                  <td><Emp row={e} /></td>
                  <td><Chip sev={e.severity} /></td>
                  <td>
                    {e.title || eventDesc(e)}
                    {e.details?.url
                      ? <div className="sub">{safeHref(e.details.url)
                          ? <a href={safeHref(e.details.url)} target="_blank" rel="noreferrer noopener" onClick={(ev) => ev.stopPropagation()}>{e.details.url}</a>
                          : <span className="mono">{e.details.url}</span>}</div>
                      : (e.app && cols.length > 1 ? <div className="sub">{e.app}</div> : null)}
                  </td>
                  {cols.length > 1 && <td className="muted">{t(ACTION_UZ[e.details?.action] || e.details?.action || e.channel) || "—"}</td>}
                </tr>
              ))}
              {items.length === 0 && <tr><td colSpan={3 + cols.length}><Empty>{t("Topilmadi")}</Empty></td></tr>}
            </tbody>
          </table>
        </div>
        <Pager page={page} size={size} total={total} onPage={setPage} />
      </Panel>
    </div>
  );
}

export function WebSites({ amap }) {
  const { pq, pk, period, drill } = useApp();
  const [sites, setSites] = useState([]);
  useEffect(() => {
    let on = true;
    const load = () => api.siteUsage(undefined, 24, pq).then((r) => on && setSites(r)).catch(() => {});
    load();
    const id = setInterval(load, 10000);
    return () => { on = false; clearInterval(id); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pk]);
  const max = Math.max(1, ...sites.map((s) => s.seconds));
  return (
    <div className="view">
      <p className="note">{t("Tashrif buyurilgan saytlar va ularda o'tkazilgan vaqt (masalan kun.uz'da qancha). Saytni bosing — o'sha saytga barcha tashriflar ochiladi.")}</p>
      <Panel title={t("Saytlar bo'yicha vaqt")} sub={t("{n} ta sayt · {p}", { n: sites.length, p: period?.label || t("so'nggi 24 soat") })}>
        {sites.length === 0 ? <Empty>{t("Ma'lumot yo'q")}</Empty> : (
          <div className="bars">
            {sites.slice(0, 20).map((s) => (
              <div className="bar-row wide-name click" key={s.site} title={t("Batafsil ko'rish")}
                onClick={() => drill({ kind: "events", title: s.site, filter: { type: "web", title: s.site } })}>
                <span className="bar-name" title={s.site}>{s.site}</span>
                <div className="bar-track"><div className="bar-fill" style={{ width: `${(s.seconds / max) * 100}%` }} /></div>
                <span className="bar-val">{fmtDur(s.seconds)}</span>
              </div>
            ))}
          </div>
        )}
      </Panel>
      <EventsByType amap={amap} types="web" title={t("Tashriflar")} cols={["Sayt"]} />
    </div>
  );
}

// ---------- Ish vaqti (qachondan qachongacha) ----------
function ymd(d) { return d.toISOString().slice(0, 10); }
export function WorkTime() {
  const { drill } = useApp();
  const [day, setDay] = useState(ymd(new Date()));
  const [rows, setRows] = useState([]);
  useEffect(() => {
    let on = true;
    api.worktime(day, periodQuery({ from: day, to: day })).then((r) => on && setRows(r)).catch(() => {});
    return () => { on = false; };
  }, [day]);
  const hm = (iso) => iso ? toDate(iso).toLocaleTimeString(getLocale(), { hour: "2-digit", minute: "2-digit" }) : "—";
  return (
    <div className="view">
      <p className="note">{t("Har bir xodim tanlangan kunda qachondan qachongacha faol bo'lgani va jami faol vaqti. Qatorni bosing — o'sha kundagi barcha faollik ochiladi.")}</p>
      <Panel title={t("Ish vaqti")} sub={day}
        right={<input type="date" className="select" value={day} onChange={(e) => setDay(e.target.value)} />}>
        <div className="tbl-wrap">
          <table>
            <thead><tr><th>{t("Xodim")}</th><th>{t("Boshlanish")}</th><th>{t("Tugash")}</th><th>{t("Faol vaqt")}</th><th>{t("Hodisalar")}</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.agent_id} className="click" title={t("Batafsil ko'rish")}
                  onClick={() => drill({ kind: "events", title: `${r.name} · ${day}`, filter: { agent_id: r.agent_id, ...periodQuery({ from: day, to: day }) }, noPeriod: true })}>
                  <td><Emp id={r.agent_id} /></td>
                  <td className="mono">{hm(r.first)}</td>
                  <td className="mono">{hm(r.last)}</td>
                  <td>{fmtDur(r.active_seconds)}</td>
                  <td className="mono">{r.events}</td>
                </tr>
              ))}
              {rows.length === 0 && <tr><td colSpan="5"><Empty>{t("Bu kunda faollik yo'q")}</Empty></td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}

export function FileActivity({ amap }) {
  return <EventsByType amap={amap} types="file_monitor" title={t("Fayl harakatlari")} cols={["Fayl", "Harakat"]}
    note={t("Foydalanuvchi papkalarida fayl yaratish, o'zgartirish, o'chirish, ko'chirish.")} />;
}

// ---------- Ushlangan fayllar ----------
function fileOrigin(f) {
  if (f.source_url) {
    try { return new URL(f.source_url).hostname || f.source_url; } catch { return f.source_url; }
  }
  return [appLabel(f.context_app), f.context_title].filter(Boolean).join(" · ");
}

export function Files({ amap, agents = [] }) {
  const { pq, pk, openFile } = useApp();
  const [q, setQ] = useState("");
  const [qq, setQq] = useState("");
  const [crit, setCrit] = useState(false);
  const [channel, setChannel] = useState("");
  const [agentId, setAgentId] = useState("all");
  const filters = { ...pq, ...(qq ? { q: qq } : {}), ...(crit ? { severity: "crit" } : {}),
    ...(channel ? { channel } : {}), ...(agentId === "all" ? {} : { agent_id: Number(agentId) }) };
  const { items, total, page, setPage, size } = usePaged(
    (l, o) => api.files(l, o, filters),
    { size: 25, deps: [pk, qq, crit, channel, agentId] });
  return (
    <div className="view">
      <p className="note">{t("Agent orqali o'tgan (yuborilgan/qabul qilingan) fayllar: USB, Telegram, e-mail. Hujjat ichidagi matn (docx, xlsx, pdf, skanerlangan hujjat — OCR) o'qiladi va qidiruvda topiladi.")}</p>
      <Panel title={t("Ushlangan fayllar")} sub={t("{n} ta", { n: total })}
        right={<form className="toolbar" onSubmit={(e) => { e.preventDefault(); setQq(q.trim()); setPage(0); }}>
          <div className="filters">
            <button type="button" className={`filter ${!crit ? "on" : ""}`} onClick={() => { setCrit(false); setPage(0); }}>{t("Hammasi")}</button>
            <button type="button" className={`filter ${crit ? "on" : ""}`} onClick={() => { setCrit(true); setPage(0); }}>{t("Maxfiy")}</button>
          </div>
          <FilterSelect value={channel} onChange={(v) => { setChannel(v); setPage(0); }} options={channelOptions()} allLabel={t("Barcha kanallar")} />
          <SearchSelect options={agentOptions(agents)} value={agentId} onChange={(v) => { setAgentId(v); setPage(0); }} placeholder={t("Xodim qidirish...")} />
          <SearchBox value={q} onChange={setQ} placeholder={t("Fayl nomi yoki hujjat ichidan (Enter)...")} />
          <ExportButtons run={(fmt) => api.downloadExport("files", fmt, filters)} />
        </form>}>
        {items.length === 0 ? <Empty>{t("Topilmadi")}</Empty> : (
          <div className="tbl-wrap">
            <table>
              <thead><tr><th>{t("Fayl")}</th><th>{t("Xodim")}</th><th>{t("Qayerdan / kontekst")}</th><th>{t("Kanal")}</th><th>{t("Daraja")}</th><th>{t("Hajm")}</th><th>{t("Vaqt")}</th><th></th></tr></thead>
              <tbody>
                {items.map((f) => (
                  <tr key={f.id} className="click" onClick={() => openFile(f.id)} title={t("Ko'rish")}>
                    <td><b>{f.filename}</b>{f.extract_method && !["text", "none", "missing"].includes(f.extract_method) && <span className="tag sm">{f.extract_method.toUpperCase()}</span>}
                      {f.source_path && <div className="sub mono snippet-path" title={f.source_path}>{f.source_path}</div>}</td>
                    <td><Emp row={f} /></td>
                    <td className="snippet-path" title={fileOrigin(f)}>{fileOrigin(f) || "—"}</td>
                    <td><Chip sev="info">{f.channel || "—"}</Chip></td>
                    <td>{f.severity === "crit" ? <Chip sev="crit">{t("Maxfiy")}</Chip> : <span className="muted">—</span>}</td>
                    <td className="mono">{fmtSize(f.size)}</td>
                    <td>{shortWhen(f.occurred_at)}</td>
                    <td><div className="rowbtns">
                      <button className="mini" onClick={(ev) => { ev.stopPropagation(); openFile(f.id); }}>{t("Ko'rish")}</button>
                      <button className="mini" onClick={(ev) => { ev.stopPropagation(); downloadCaptured(f); }} title={t("Yuklab olish")}>⬇ {t("Yuklab olish")}</button>
                    </div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pager page={page} size={size} total={total} onPage={setPage} />
      </Panel>
    </div>
  );
}

// Fayl ko'rish: rasm, matnli fayl yoki hujjatdan chiqarilgan matn (docx/xlsx/pdf/OCR)
const METHOD_LABEL = { text: "Matnli fayl", docx: "Word hujjati", xlsx: "Excel jadvali", pptx: "PowerPoint", odf: "OpenDocument",
  pdf: "PDF (matn qatlami)", "ocr-pdf": "Skanerlangan PDF — OCR", ocr: "Rasm — OCR", legacy: "Eski format (taxminiy)" };
function FileViewer({ file, onClose }) {
  const url = mediaUrl(file.url);
  const isImage = (file.mime || "").startsWith("image/");
  const text = file.text || "";
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head"><h3>{file.filename}</h3><span className="muted">{fmtSize(file.size)} · {file.channel || "—"}</span></div>
        {file.severity === "crit" && <div className="verdict block">{t("Maxfiy ma'lumot aniqlangan")}</div>}
        {file.source_url && <div className="auto-row"><span>{t("Qayerdan (URL)")}</span><b className="mono">{file.source_url}</b></div>}
        {(file.context_app || file.context_title) && <div className="auto-row"><span>{t("Kontekst")}</span><b>{[appLabel(file.context_app), file.context_title].filter(Boolean).join(" · ")}</b></div>}
        {file.source_path && <div className="auto-row"><span>{t("Manzil (disk)")}</span><b className="mono">{file.source_path}</b></div>}
        {file.extract_method && METHOD_LABEL[file.extract_method] && <div className="auto-row"><span>{t("Matn olindi")}</span><b>{t(METHOD_LABEL[file.extract_method])}</b></div>}
        <div className="viewer">
          {isImage && <img src={url} alt={file.filename} />}
          {text ? <pre>{text}</pre>
            : !isImage && <div className="muted">{t("Bu fayldan matn olinmadi.")} <button className="linkbtn" onClick={() => downloadCaptured(file)}>{t("Yuklab olish")}</button></div>}
        </div>
        <div className="modal-actions">
          <button className="ghost" onClick={() => downloadCaptured(file)}>⬇ {t("Yuklab olish")}</button>
          <button className="primary" onClick={onClose}>{t("Yopish")}</button>
        </div>
      </div>
    </div>
  );
}

// ---------- Siyosat (kalit so'zlar + saqlash muddati) ----------
export function PolicyView({ role }) {
  const canEdit = role === "superadmin" || role === "admin";
  const isSuper = role === "superadmin";
  const [p, setP] = useState(null);
  const [kw, setKw] = useState("");
  const [ret, setRet] = useState(90);
  const [dd, setDd] = useState(5);
  const [ocr, setOcr] = useState(2);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [cleanMsg, setCleanMsg] = useState("");
  useEffect(() => {
    api.getPolicy().then((pol) => { setP(pol); setKw(pol.keywords); setRet(pol.retention_days); setDd(pol.dedupe_minutes ?? 5); setOcr(pol.ocr_max_mb ?? 2); }).catch(() => {});
  }, []);
  if (!p) return <Panel><Empty>{t("Yuklanmoqda...")}</Empty></Panel>;

  async function save() {
    setBusy(true); setSaved(false);
    try {
      const upd = await api.updatePolicy({ keywords: kw, detect_cards: p.detect_cards, detect_passport: p.detect_passport, block_usb: p.block_usb, watermark: p.watermark, watermark_opacity: Number(p.watermark_opacity ?? 5), watermark_color: p.watermark_color || "#9aa0a0", ocr_max_mb: Number(ocr), retention_days: Number(ret), dedupe_minutes: Number(dd) });
      setP(upd); setSaved(true);
    } catch { /* */ } finally { setBusy(false); }
  }
  async function runCleanup() {
    setCleanMsg(t("Tozalanmoqda..."));
    try {
      const r = await api.cleanup();
      const d = r.deleted || {};
      setCleanMsg(t("Tozalandi: {n} yozuv o'chirildi", { n: Object.values(d).reduce((s, n) => s + n, 0) }));
    } catch { setCleanMsg(t("Xatolik")); }
  }
  const toggle = (field) => canEdit && setP({ ...p, [field]: !p[field] });

  return (
    <div className="view">
      <p className="note">{t("Kalit so'zlarni vergul bilan kiriting (masalan: Pora, Rais, maxfiy). Shu so'zlar qatnashgan har qanday yozishma yoki fayl \"Maxfiy ma'lumot\" bo'limida alohida chiqadi.")}{!canEdit && " " + t("(Sizning rolingiz faqat ko'rish.)")}</p>
      <Panel title={t("DLP siyosati")}>
        <label className="fld">{t("Kalit so'zlar (vergul bilan)")}
          <textarea className="ta" rows={3} value={kw} disabled={!canEdit} onChange={(e) => { setKw(e.target.value); setSaved(false); }} placeholder={t("Pora, Rais, maxfiy, shartnoma")} />
        </label>
        <label className="chk"><input type="checkbox" checked={p.detect_cards} disabled={!canEdit} onChange={() => toggle("detect_cards")} /> {t("Bank karta raqamlarini aniqlash")}</label>
        <label className="chk"><input type="checkbox" checked={p.detect_passport} disabled={!canEdit} onChange={() => toggle("detect_passport")} /> {t("Pasport raqamlarini aniqlash")}</label>
        <label className="chk"><input type="checkbox" checked={p.block_usb} disabled={!canEdit} onChange={() => toggle("block_usb")} /> {t("USB orqali chiqishni bloklash")} <span className="muted">{t("(yoqilsa, olib yuriladigan disklarga yozib bo'lmaydi — faqat o'qish)")}</span></label>
        <label className="chk"><input type="checkbox" checked={p.watermark} disabled={!canEdit} onChange={() => toggle("watermark")} /> {t("Ekran suv belgisi")} <span className="muted">{t("(ekranga xodim ismi+vaqt yoziladi — telefonda suratga olishni qaytaradi)")}</span></label>
        {p.watermark && <div className="wm-opts">
          <label className="fld inline">{t("Ko'rinish")}
            <input type="range" min="1" max="60" value={p.watermark_opacity ?? 5} disabled={!canEdit}
              onChange={(e) => canEdit && setP({ ...p, watermark_opacity: Number(e.target.value) })} />
            <span className="mono">{p.watermark_opacity ?? 5}%</span>
          </label>
          <label className="fld inline">{t("Rang")}
            <input type="color" value={p.watermark_color || "#9aa0a0"} disabled={!canEdit}
              onChange={(e) => canEdit && setP({ ...p, watermark_color: e.target.value })} />
          </label>
          <span className="muted">{t("Past % — foydalanuvchiga deyarli ko'rinmaydi, lekin ekran suratiga/telefon suratiga tushadi. Admin kuchaytirishi mumkin.")}</span>
        </div>}
        <label className="fld">{t("Fayl ichini o'qish (OCR) hajm chegarasi (MB)")}
          <input type="number" min="0" max="100" className="num" value={ocr} disabled={!canEdit} onChange={(e) => { setOcr(e.target.value); setSaved(false); }} />
          <span className="muted small">{t("Faqat shu hajmgacha bo'lgan rasm/skan fayllar ichidagi matn o'qiladi (katta fayllar serverni sekinlashtirmaydi). 0 — o'chiq.")}</span>
        </label>
        <label className="fld">{t("Ma'lumotni saqlash muddati (kun)")}
          <input type="number" min="1" className="num" value={ret} disabled={!canEdit} onChange={(e) => { setRet(e.target.value); setSaved(false); }} />
        </label>
        <label className="fld">{t("Takrorni saqlamaslik oralig'i (daqiqa)")}
          <input type="number" min="0" max="1440" className="num" value={dd} disabled={!canEdit} onChange={(e) => { setDd(e.target.value); setSaved(false); }} />
          <span className="muted small">{t("Shu oraliqda aynan bir xil ma'lumot (fayl harakati, bufer matni, o'zgarmagan ekran) qayta saqlanmaydi. 0 — o'chiq. Telegram xabari ID bo'yicha har doim bir marta.")}</span>
        </label>
        {canEdit && (
          <div className="modal-actions">
            {saved && <span className="ok-text">{t("Saqlandi ✓")}</span>}
            <button className="primary" disabled={busy} onClick={save}>{busy ? "..." : t("Saqlash")}</button>
          </div>
        )}
      </Panel>
      {isSuper && (
        <Panel title={t("Ma'lumotni tozalash")} sub={t("Saqlash muddatidan ({n} kun) oshgan ma'lumotni o'chirish", { n: p.retention_days })}>
          <div className="modal-actions">
            {cleanMsg && <span className="ok-text">{cleanMsg}</span>}
            <button className="ghost" onClick={runCleanup}>{t("Eskilarni tozalash")}</button>
          </div>
        </Panel>
      )}
    </div>
  );
}

// ---------- Foydalanuvchilar (superadmin) ----------
const ALL_ROLES = ["superadmin", "admin", "operator", "auditor"];
export function Users({ me }) {
  const [users, setUsers] = useState([]);
  const [form, setForm] = useState({ username: "", password: "", role: "operator" });
  const [err, setErr] = useState("");
  const load = () => api.users().then(setUsers).catch(() => {});
  useEffect(() => { load(); }, []);

  async function add() {
    setErr("");
    if (!form.username || !form.password) { setErr(t("Login va parol kiriting")); return; }
    try { await api.createUser(form); setForm({ username: "", password: "", role: "operator" }); load(); }
    catch (e) { setErr(e.detail ? t(e.detail) : t("Xatolik")); }
  }
  async function del(u) {
    if (u.username === me?.username) return;
    try { await api.deleteUser(u.id); load(); } catch { /* */ }
  }
  async function setRole(u, role) { try { await api.updateUser(u.id, { role }); load(); } catch { /* */ } }

  return (
    <div className="view">
      <p className="note">{t("Foydalanuvchilarni yarating va rol bering.")} <b>{t("Superadmin")}</b> {t("— to'liq,")} <b>{t("Admin")}</b> {t("— siyosat+agent,")} <b>{t("Operator")}</b> {t("— faqat kuzatish,")} <b>{t("Auditor")}</b> {t("— hisobot+audit.")}</p>
      <Panel title={t("Yangi foydalanuvchi")}>
        <div className="form-row">
          <input className="search" placeholder={t("Login")} value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
          <input className="search" type="password" placeholder={t("Parol")} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          <select className="select" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
            {ALL_ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
          <button className="primary" onClick={add}>{t("Qo'shish")}</button>
        </div>
        {err && <div className="err">{err}</div>}
      </Panel>
      <Panel title={t("Foydalanuvchilar")} sub={t("{n} ta", { n: users.length })}>
        <div className="tbl-wrap">
          <table>
            <thead><tr><th>{t("Login")}</th><th>{t("Rol")}</th><th>{t("Holat")}</th><th></th></tr></thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td><b>{u.username}</b>{u.username === me?.username && <span className="muted"> {t("(siz)")}</span>}</td>
                  <td>
                    <select className="select sm" value={u.role} onChange={(e) => setRole(u, e.target.value)} disabled={u.username === me?.username}>
                      {ALL_ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
                    </select>
                  </td>
                  <td>{u.active ? <Chip sev="info">{t("Faol")}</Chip> : <span className="chip off">{t("O'chirilgan")}</span>}</td>
                  <td>{u.username !== me?.username && <button className="mini danger" onClick={() => del(u)}>{t("O'chirish")}</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}

// ---------- Audit jurnali ----------
const ACTION_LABEL = {
  login: "Tizimga kirdi", policy_update: "Siyosatni o'zgartirdi", agent_update: "Agentni tahrirladi",
  user_create: "Foydalanuvchi yaratdi", user_update: "Foydalanuvchini o'zgartirdi",
  user_delete: "Foydalanuvchini o'chirdi", file_view: "Faylni ko'rdi", cleanup: "Ma'lumotni tozaladi",
  file_download: "Faylni yuklab oldi", license_upload: "Litsenziya yukladi",
  login_failed: "Kirish urinishi muvaffaqiyatsiz", event_view: "Hodisani ko'rdi", search: "Qidiruv",
  chat_view: "Chatni ko'rdi", release_upload: "Reliz yukladi", reindex: "Qayta indekslash",
};
export function Audit() {
  const { pq, pk } = useApp();
  const { items, total, page, setPage, size } = usePaged((l, o) => api.audit(l, o, pq), { size: 25, deps: [pk] });
  return (
    <div className="view">
      <p className="note">{t("Kim nima qildi va nimani ko'rdi — barcha admin harakatlari.")}</p>
      <Panel title={t("Audit jurnali")} sub={t("{n} ta", { n: total })}>
        <div className="tbl-wrap">
          <table>
            <thead><tr><th>{t("Vaqt")}</th><th>{t("Kim")}</th><th>{t("Harakat")}</th><th>{t("Nimaga")}</th><th>IP</th></tr></thead>
            <tbody>
              {items.map((a) => (
                <tr key={a.id}>
                  <td className="mono">{hhmm(a.created_at)}</td>
                  <td><b>{a.actor}</b></td>
                  <td>{t(ACTION_LABEL[a.action] || a.action)}</td>
                  <td className="muted">{a.target || "—"}</td>
                  <td className="mono muted">{a.ip || "—"}</td>
                </tr>
              ))}
              {items.length === 0 && <tr><td colSpan="5"><Empty>{t("Bo'sh")}</Empty></td></tr>}
            </tbody>
          </table>
        </div>
        <Pager page={page} size={size} total={total} onPage={setPage} />
      </Panel>
    </div>
  );
}

// ---------- Agent yangilash (superadmin) ----------
export function AgentUpdates() {
  const [releases, setReleases] = useState([]);
  const [version, setVersion] = useState("");
  const [notes, setNotes] = useState("");
  const [file, setFile] = useState(null);
  const [sig, setSig] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api.releases().then(setReleases).catch(() => {});
  useEffect(() => { load(); }, []);

  async function upload() {
    setMsg("");
    if (!version || !file) { setMsg(t("Versiya va exe faylni tanlang")); return; }
    setBusy(true);
    try {
      await api.uploadRelease(version, notes, file, sig);
      setVersion(""); setNotes(""); setFile(null); setSig("");
      setMsg(t("Yuklandi ✓ — onlayn agentlar 1–2 daqiqada avtomatik yangilanadi"));
      load();
    } catch (e) {
      setMsg(e.detail ? t(e.detail) : t("Xatolik"));
    } finally { setBusy(false); }
  }

  return (
    <div className="view">
      <p className="note">{t("Yangi agent versiyasini (hp-dlp-agent.exe) yuklang. O'rnatilgan agentlar uni serverdan avtomatik olib, vendor imzosini tekshirib o'zini yangilaydi. Imzo: tools/license_mint.py sign-release.")}</p>
      <Panel title={t("Yangi versiya yuklash")}>
        <div className="form-row">
          <input className="search" placeholder={t("Versiya (masalan 0.5.0)")} value={version} onChange={(e) => setVersion(e.target.value)} />
          <input className="search" placeholder={t("Izoh (ixtiyoriy)")} value={notes} onChange={(e) => setNotes(e.target.value)} />
          <input type="file" accept=".exe" onChange={(e) => setFile(e.target.files[0])} />
          <input className="search" placeholder={t("Reliz imzosi (sign-release)")} value={sig} onChange={(e) => setSig(e.target.value)} />
          <button className="primary" disabled={busy} onClick={upload}>{busy ? "..." : t("Yuklash")}</button>
        </div>
        {msg && <div className={msg.includes("✓") ? "ok-text" : "err"} style={{ marginTop: 8 }}>{msg}</div>}
      </Panel>
      <Panel title={t("Chiqarilgan versiyalar")} sub={t("{n} ta", { n: releases.length })}>
        <div className="tbl-wrap">
          <table>
            <thead><tr><th>{t("Versiya")}</th><th>{t("Izoh")}</th><th>{t("SHA256")}</th><th>{t("Sana")}</th></tr></thead>
            <tbody>
              {releases.map((r) => (
                <tr key={r.id}>
                  <td><b>{r.version}</b></td>
                  <td>{r.notes || "—"}</td>
                  <td className="mono snippet">{r.sha256.slice(0, 16)}…</td>
                  <td>{hhmm(r.created_at)}</td>
                </tr>
              ))}
              {releases.length === 0 && <tr><td colSpan="4"><Empty>{t("Hali versiya yuklanmagan")}</Empty></td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}

// ---------- Imkoniyatlar ----------
const CAPS = [
  { t: "Ekran suratlari", s: "ok" }, { t: "Klaviatura nazorati", s: "ok" },
  { t: "Dastur faolligi va vaqt", s: "ok" }, { t: "USB disklar nazorati", s: "ok" },
  { t: "Printer (hodisa)", s: "ok" }, { t: "O'rnatilgan dasturlar", s: "ok" },
  { t: "Ushlangan fayllarni o'qish", s: "ok" }, { t: "Login/parol va rollar", s: "ok" },
  { t: "Audit jurnali", s: "ok" }, { t: "Agentni avtomatik yangilash", s: "ok" },
  { t: "Maxfiy ma'lumot aniqlash (kalit so'z, karta, pasport)", s: "ok" },
  { t: "DLP siyosati (kalit so'zlar)", s: "ok" },
  { t: "Bufer nazorati (matn)", s: "ok" }, { t: "Bufer orqali fayl/rasm ushlash", s: "ok" },
  { t: "Fayl monitoringi", s: "ok" },
  { t: "Veb-sayt nazorati (to'liq URL)", s: "ok" },
  { t: "OCR (rasmdagi matn)", s: "ok" },
  { t: "USB/fayl chiqishini bloklash (enforcement)", s: "ok" },
  { t: "Veb sahifa mazmuni (kengaytma)", s: "plan" },
  { t: "Telegram nazorati (Desktop, UIA — best-effort)", s: "ok" },
  { t: "E-mail mazmuni (webmail, kengaytma)", s: "plan" },
  { t: "Ekran suv belgisi", s: "ok" },
];
const CAP_LABEL = { ok: "Tayyor", plan: "Rejada" };

// ---------- Hisobotlar (Ekspress / Xavf / Samaradorlik / Xodim / TOP) + eksport ----------
const REPORT_TABS = [
  ["express", "Ekspress"], ["risk", "Xavf"], ["productivity", "Samaradorlik"],
  ["employee", "Xodimlar"], ["top", "TOP"],
];

function ReportTable({ table }) {
  if (!table || !table.columns || table.columns.length === 0) return null;
  return (
    <div className="report-table">
      {table.title && <h3 className="rt-title">{table.title}</h3>}
      <div className="tbl-wrap">
        <table>
          <thead><tr>{table.columns.map((c, i) => <th key={i}>{c}</th>)}</tr></thead>
          <tbody>
            {table.rows.length === 0
              ? <tr><td colSpan={table.columns.length}><Empty>{t("Ma'lumot yo'q")}</Empty></td></tr>
              : table.rows.map((row, ri) => (
                <tr key={ri}>{row.map((c, ci) => <td key={ci} className={typeof c === "number" ? "mono" : ""}>{c}</td>)}</tr>
              ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function Reports() {
  const { pq, pk, employees } = useApp();
  const [kind, setKind] = useState("express");
  const [employeeId, setEmployeeId] = useState("all");
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const useEmp = kind === "employee" && employeeId !== "all";
  const extra = { ...pq, ...(useEmp ? { employee_id: Number(employeeId) } : {}) };
  useEffect(() => {
    let on = true;
    setData(null); setErr("");
    api.report(kind, extra)
      .then((r) => { if (on) setData(r); })
      .catch(() => { if (on) setErr(t("Hisobotni yuklab bo'lmadi")); });
    return () => { on = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kind, pk, employeeId]);
  const empOpts = [{ value: "all", label: t("Barcha xodimlar") },
    ...employees.map((e) => ({ value: String(e.id), label: e.full_name }))];
  return (
    <div className="view">
      <p className="note">{t("Davr bo'yicha tayyor hisobotlar. Istalganini Excel, PDF yoki CSV qilib yuklab olish mumkin. Davrni yuqoridagi davr tanlagichdan o'zgartiring.")}</p>
      <div className="filters report-tabs">
        {REPORT_TABS.map(([k, l]) => (
          <button key={k} className={`filter ${kind === k ? "on" : ""}`} onClick={() => setKind(k)}>{t(l)}</button>
        ))}
      </div>
      <Panel title={data ? data.title : t("Hisobot")} sub={data && data.subtitle}
        right={<div className="toolbar">
          {kind === "employee" && (
            <SearchSelect options={empOpts} value={employeeId} onChange={setEmployeeId} placeholder={t("Bitta xodim...")} />
          )}
          <ExportButtons run={(fmt) => api.downloadReport(kind, fmt, extra)} />
        </div>}>
        {err && <Empty>{err}</Empty>}
        {!err && !data && <Empty>{t("Yuklanmoqda...")}</Empty>}
        {!err && data && (
          <>
            {data.kpis && data.kpis.length > 0 && (
              <div className="kpis report-kpis">
                {data.kpis.map((k, i) => <Kpi key={i} label={k.label} value={k.value} />)}
              </div>
            )}
            {data.tables.map((tb, i) => <ReportTable key={i} table={tb} />)}
          </>
        )}
      </Panel>
    </div>
  );
}

export function Capabilities() {
  const done = CAPS.filter((c) => c.s === "ok").length;
  return (
    <div className="view">
      <Panel title={t("Imkoniyatlar qamrovi")} sub={t("{a}/{b} modul tayyor", { a: done, b: CAPS.length })}>
        <div className="caps">
          {CAPS.map((c) => (
            <div className="cap" key={c.t}>
              <span className={`cap-dot ${c.s}`} /><span className="cap-name">{t(c.t)}</span><span className={`cap-lbl ${c.s}`}>{t(CAP_LABEL[c.s])}</span>
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}

// ---------- Superadmin ----------
const ROLES = [
  { r: "Superadmin", perm: "To'liq nazorat", sev: "crit" },
  { r: "Administrator", perm: "Hodisa + siyosat", sev: "info" },
  { r: "Operator", perm: "Faqat kuzatish", sev: "info" },
  { r: "Auditor", perm: "Faqat hisobot", sev: "info" },
];

export function Superadmin({ user }) {
  return (
    <div className="view">
      <p className="note">{t("Hozirgi foydalanuvchi:")} <b>{user?.username}</b> ({user?.role}). {t("To'liq rol boshqaruvi — Bosqich 4.")}</p>
      <Panel title={t("Rollar (reja)")} sub={t("kim nimani ko'ra oladi")}>
        <div className="tbl-wrap">
          <table>
            <thead><tr><th>{t("Rol")}</th><th>{t("Ruxsatlar")}</th></tr></thead>
            <tbody>{ROLES.map((x) => (<tr key={x.r}><td><Chip sev={x.sev}>{x.r}</Chip></td><td>{t(x.perm)}</td></tr>))}</tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}


// ---------- Drill-down: svod ortidagi yozuvlar (o'ng panel) ----------
function FilesMini({ items, amap, onOpen }) {
  return (
    <div className="tbl-wrap">
      <table>
        <thead><tr><th>{t("Fayl")}</th><th>{t("Xodim")}</th><th>{t("Kanal")}</th><th>{t("Hajm")}</th><th>{t("Vaqt")}</th></tr></thead>
        <tbody>
          {items.map((f) => (
            <tr key={f.id} className="click" onClick={() => onOpen(f)}>
              <td><b>{f.filename}</b></td><td><Emp row={f} /></td><td>{f.channel || "—"}</td>
              <td className="mono">{fmtSize(f.size)}</td><td>{shortWhen(f.occurred_at)}</td>
            </tr>
          ))}
          {items.length === 0 && <tr><td colSpan="5"><Empty>{t("Topilmadi")}</Empty></td></tr>}
        </tbody>
      </table>
    </div>
  );
}

function DrillDrawer({ spec, onClose }) {
  const { pq, pk, amap, openEvent, openFile, openDetection } = useApp();
  const extra = { ...(spec.noPeriod ? {} : pq), ...spec.filter };
  const fetcher = spec.kind === "detections" ? (l, o) => api.detections(l, o, extra)
    : spec.kind === "files" ? (l, o) => api.files(l, o, extra)
    : (l, o) => api.events(l, o, extra);
  const { items, total, page, setPage, size } = usePaged(fetcher, { size: 25, deps: [JSON.stringify(spec), pk], live: false });
  useEffect(() => {
    const k = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="drawer-bg" onClick={onClose}>
      <aside className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <div>
            <div className="crumb">{t("Batafsil")}</div>
            <h3>{spec.title}</h3>
            <div className="sub">{t("{n} ta yozuv", { n: total })}</div>
          </div>
          <button className="ghost" onClick={onClose} title={t("Yopish")}>✕</button>
        </div>
        <div className="drawer-body">
          {spec.kind === "detections" ? <DetectionsTable items={items} amap={amap} onOpen={openDetection} />
            : spec.kind === "files" ? <FilesMini items={items} amap={amap} onOpen={(f) => openFile(f.id)} />
            : <EventsTable events={items} amap={amap} onOpen={(e) => openEvent(e.id)} />}
          <Pager page={page} size={size} total={total} onPage={setPage} />
        </div>
      </aside>
    </div>
  );
}

function EventDetail({ ev, onClose }) {
  const { openEmployee, employeeOfAgent } = useApp();
  const det = ev.details && typeof ev.details === "object" ? ev.details : {};
  const rows = [
    [t("Vaqt"), fmtDateTime(ev.occurred_at)],
    [t("Xodim"), <Emp row={ev} />],
    [t("Tur"), t(TYPE_LABEL[ev.type] || ev.type)],
    [t("Daraja"), <Chip sev={ev.severity} />],
    ev.app && [t("Dastur"), appLabel(ev.app)],
    ev.title && [t("Oyna / sarlavha"), ev.title],
    ev.channel && [t("Kanal"), ev.channel],
    det.url && [t("URL"), safeHref(det.url) ? <a href={safeHref(det.url)} target="_blank" rel="noreferrer noopener">{det.url}</a> : <span className="mono">{det.url}</span>],
    det.duration_sec != null && [t("Davomiyligi"), fmtDur(det.duration_sec)],
    det.chat && [t("Chat"), det.chat],
    det.direction && [t("Yo'nalish"), det.direction === "out" ? t("chiquvchi") : t("kiruvchi")],
    det.action && [t("Harakat"), t(ACTION_UZ[det.action] || det.action)],
    det.path && [t("Manzil"), det.path],
  ].filter(Boolean);
  const dlp = Array.isArray(det.dlp) ? det.dlp : [];
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head"><h3>{t("Hodisa")} #{ev.id}</h3><Chip sev={ev.severity} /></div>
        {dlp.length > 0 && <div className="verdict block">{t("Maxfiy ma'lumot aniqlangan")}: {dlp.map((m) => `${t(KIND_LABEL[m.kind] || m.kind)} (${m.sample})`).join(", ")}</div>}
        <div className="kv">{rows.map(([k, v]) => <Fragment key={k}><div>{k}</div><div>{v}</div></Fragment>)}</div>
        {ev.text && <><div className="fld">{t("Matn")}</div><pre className="snip">{ev.text}</pre></>}
        <details className="tech"><summary>{t("Texnik tafsilotlar")}</summary><pre className="snip">{JSON.stringify(det, null, 2)}</pre></details>
        <div className="modal-actions">
          <button className="ghost" onClick={() => { onClose(); openEmployee(ev.employee_id || employeeOfAgent(ev.agent_id)); }}>{t("Xodim profili")}</button>
          <button className="primary" onClick={onClose}>{t("Yopish")}</button>
        </div>
      </div>
    </div>
  );
}

// ---------- Xodim profili (Datagaze uslubida: tablar, birinchisi — Telegram) ----------
const EMP_TABS = [
  { k: "timeline", l: "Faoliyat tasmasi" }, { k: "telegram", l: "Telegram" }, { k: "live", l: "Jonli kuzatuv" }, { k: "events", l: "Hodisalar" }, { k: "dlp", l: "Maxfiy ma'lumot" },
  { k: "files", l: "Fayllar" }, { k: "web", l: "Veb-saytlar" }, { k: "msgs", l: "Yozishmalar" },
];
function EmpList({ kind, employeeId }) {
  const { pq, pk, amap, openEvent, openFile, openDetection } = useApp();
  const base = { ...pq, employee_id: employeeId };
  const fetcher = kind === "dlp" ? (l, o) => api.detections(l, o, base)
    : kind === "files" ? (l, o) => api.files(l, o, base)
    : kind === "web" ? (l, o) => api.events(l, o, { ...base, type: "web" })
    : kind === "msgs" ? (l, o) => api.events(l, o, { ...base, types: "keyboard,clipboard,telegram,email" })
    : (l, o) => api.events(l, o, base);
  const { items, total, page, setPage, size } = usePaged(fetcher, { size: 25, deps: [kind, employeeId, pk] });
  return (
    <>
      <div className="sub" style={{ marginBottom: 8 }}>{t("{n} ta yozuv", { n: total })}</div>
      {kind === "dlp" ? <DetectionsTable items={items} amap={amap} onOpen={openDetection} />
        : kind === "files" ? <FilesMini items={items} amap={amap} onOpen={(f) => openFile(f.id)} />
        : <EventsTable events={items} amap={amap} onOpen={(e) => openEvent(e.id)} />}
      <Pager page={page} size={size} total={total} onPage={setPage} />
    </>
  );
}

// Jonli kuzatuv: xodim ekrani ~1 kadr/s. Kadrlar serverda saqlanmaydi; seans boshlanishi audit'ga yoziladi.
function LiveView({ agentId, online }) {
  const [src, setSrc] = useState(null);
  const [state, setState] = useState("connecting");   // connecting | live | stale | noresp | error
  const [fps, setFps] = useState(0);
  const boxRef = useRef(null);
  useEffect(() => {
    let alive = true, url = null, seq = 0, lastAt = Date.now(), frames = [];
    const keep = () => api.liveStart(agentId).catch(() => setState("error"));
    keep();
    const k = setInterval(keep, 10000);
    const tick = async () => {
      if (!alive) return;
      try {
        const r = await api.liveFrame(agentId, seq);
        if (r && alive) {
          seq = r.seq;
          const u = URL.createObjectURL(r.blob);
          if (url) URL.revokeObjectURL(url);
          url = u; setSrc(u); lastAt = Date.now();
          frames = [...frames.filter((x) => lastAt - x < 5000), lastAt];
          setFps(frames.length / 5);
          setState(r.stale ? "stale" : "live");
        } else if (Date.now() - lastAt > 15000) {
          setState((s) => (s === "connecting" || s === "noresp" ? "noresp" : "stale"));
        }
      } catch { setState("error"); }
      if (alive) setTimeout(tick, 500);
    };
    tick();
    return () => { alive = false; clearInterval(k); api.liveStop(agentId).catch(() => {}); if (url) URL.revokeObjectURL(url); };
  }, [agentId]);
  const label = { connecting: t("Ulanmoqda…"), live: t("Jonli"), stale: t("Kadr eskirdi — agent javob bermayapti"),
                  noresp: online ? t("Agent javob bermayapti") : t("Xodim kompyuteri oflayn"), error: t("Xato") }[state];
  const full = () => { const el = boxRef.current; if (el?.requestFullscreen) el.requestFullscreen().catch(() => {}); };
  return (
    <div className="live">
      <div className="live-bar">
        <span className={`live-dot ${state}`} /> <b>{label}</b>
        {state === "live" && <span className="muted"> · {fps.toFixed(1)} {t("kadr/s")}</span>}
        <div className="sp" />
        <button className="mini" onClick={full} disabled={!src}>⛶ {t("To'liq ekran")}</button>
      </div>
      <div className="live-box" ref={boxRef} onDoubleClick={full}>
        {src ? <img src={src} alt={t("Jonli kuzatuv")} /> : <div className="live-empty">{label}</div>}
      </div>
      <p className="muted small">{t("Kuzatuv seansi audit jurnaliga yoziladi. Ekran tasvirlari saqlanmaydi.")}</p>
    </div>
  );
}

function EmployeeProfile({ employeeId, onClose }) {
  const { period, employees, amap } = useApp();
  const [tab, setTab] = useState("timeline");
  const [hist, setHist] = useState([]);
  const emp = employees.find((e) => e.id === employeeId) || null;
  useEffect(() => { api.employeeHistory(employeeId).then(setHist).catch(() => setHist([])); }, [employeeId]);
  useEffect(() => {
    const k = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  const name = emp?.full_name || `#${employeeId}`;
  const devices = emp?.devices || [];
  const liveAgent = devices[0]?.agent_id;
  const online = devices.some((d) => (Date.now() - toDate(d.last_seen).getTime()) < 5 * 60 * 1000);
  return (
    <div className="drawer-bg" onClick={onClose}>
      <aside className="drawer wide" onClick={(e) => e.stopPropagation()}>
        <div className="emp-head">
          <div className="emp-av" style={{ background: avColor(name) }}>{initials(name)}{online && <i className="emp-online" />}</div>
          <div className="emp-info">
            <h3>{name} {emp && !emp.active && <span className="chip off">{t("Ishdan ketgan")}</span>}
              {emp?.auto && <span className="chip warn" title={t("Yangi Windows akkaunti — ismini tasdiqlang")}>{t("Avtomatik")}</span>}</h3>
            <div className="emp-meta">
              {emp?.position && <span>{emp.position}</span>}
              {emp?.department && <span>{emp.department}</span>}
              {devices.length === 0 && <span>{t("Hozir qurilma biriktirilmagan")}</span>}
              {devices.map((d) => (
                <span key={`${d.agent_id}|${d.os_user || ""}`} title={t("Biriktirilgan: {d}", { d: toDate(d.since).toLocaleDateString(getLocale()) })}>
                  🖥 {d.hostname}{d.os_user ? ` · ${d.os_user}` : ""} · {timeAgo(d.last_seen)}
                </span>
              ))}
            </div>
          </div>
          <div className="sp" />
          {liveAgent && <button className="live-btn" onClick={() => setTab("live")} title={t("Xodim ekranini jonli ko'rish")}>● {t("Jonli kuzatuv")}</button>}
          <button className="ghost" onClick={onClose} title={t("Yopish")}>✕</button>
        </div>
        <div className="tabs">
          {EMP_TABS.filter((x) => x.k !== "live" || liveAgent).map((x) => (
            <button key={x.k} className={tab === x.k ? "active" : ""} onClick={() => setTab(x.k)}>{t(x.l)}</button>))}
          <button className={tab === "devices" ? "active" : ""} onClick={() => setTab("devices")}>{t("Qurilmalar tarixi")}</button>
        </div>
        <div className="drawer-body">
          {tab === "telegram"
            ? <TelegramView amap={amap} period={period} fixedEmployeeId={employeeId} />
            : tab === "live" ? <LiveView agentId={liveAgent} online={online} />
            : tab === "devices" ? <AssignmentHistory rows={hist} />
            : tab === "timeline" ? <ActivityTimeline employeeId={employeeId} />
            : <EmpList kind={tab} employeeId={employeeId} />}
        </div>
      </aside>
    </div>
  );
}

// Faoliyat tasmasi: xodimning BARCHA izlari bitta vaqt chizig'ida (hech narsa yashirilmaydi, turi aniq ko'rsatiladi)
const TL_ICON = { active_window: "🪟", keyboard: "⌨", clipboard: "📋", web: "🌐", telegram: "✈", usb: "🔌", printer: "🖨",
  print: "🖨", software: "📦", file_monitor: "📁", file: "📄", screenshot: "🖼", process: "▶", session: "🔒", agent: "🛡" };
const TL_FILTERS = [["", "Hammasi"], ["keyboard,clipboard,telegram", "Yozishmalar"], ["web", "Veb-saytlar"],
  ["file,file_monitor,usb", "Fayllar va USB"], ["print,printer", "Chop etish"], ["process,software", "Dasturlar"],
  ["session,agent", "Seans va agent"], ["screenshot", "Skrinshotlar"]];
function ActivityTimeline({ employeeId }) {
  const { pq, pk, openEvent, openFile } = useApp();
  const [types, setTypes] = useState("");
  const [items, setItems] = useState(null);
  const [more, setMore] = useState(false);
  const [shot, setShot] = useState(null);
  const load = (off = 0) => api.timeline({ employee_id: employeeId, limit: 100, offset: off, types, ...pq })
    .then((r) => { setItems((cur) => (off ? [...(cur || []), ...r.items] : r.items)); setMore(r.has_more); })
    .catch(() => setItems([]));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { setItems(null); load(0); }, [employeeId, types, pk]);
  let lastDay = "";
  const dayOf = (v) => toDate(v).toLocaleDateString(getLocale(), { day: "2-digit", month: "long", year: "numeric" });
  const desc = (x) => {
    const d = x.details || {};
    if (x.kind === "file") return `${x.title}${d.channel ? ` · ${t(TYPE_LABEL[d.channel] || d.channel)}` : ""}${x.text ? ` · ${x.text}` : ""}`;
    if (x.type === "web") return `${x.title || ""}${d.url ? ` — ${d.url}` : ""}${d.duration_sec ? ` (${fmtDur(d.duration_sec)})` : ""}`;
    if (x.type === "active_window") return `${x.app || ""} · ${x.title || ""}${d.duration_sec ? ` (${fmtDur(d.duration_sec)})` : ""}`;
    if (x.type === "print") return `${x.title || ""}${d.printer ? ` · ${d.printer}` : ""}${d.pages ? ` · ${d.pages} ${t("bet")}` : ""}`;
    if (x.type === "telegram") return `${d.chat || x.title || ""}: ${x.text || ""}${d.direction === "out" ? ` (${t("yuborildi")})` : d.direction === "in" ? ` (${t("qabul qilindi")})` : ""}`;
    return [x.app && x.type === "keyboard" ? x.app : "", x.title, x.text && x.text !== x.title ? x.text : ""].filter(Boolean).join(" · ");
  };
  return (
    <div className="timeline">
      <div className="seg wrap" style={{ marginBottom: 10 }}>
        {TL_FILTERS.map(([k, l]) => <button key={k || "all"} className={types === k ? "on" : ""} onClick={() => setTypes(k)}>{t(l)}</button>)}
      </div>
      {items === null ? <Empty>{t("Yuklanmoqda…")}</Empty> : items.length === 0 ? <Empty>{t("Topilmadi")}</Empty> : (
        <div className="tl-list">
          {items.map((x) => {
            const day = dayOf(x.at); const sep = day !== lastDay; lastDay = day;
            return (
              <Fragment key={`${x.kind}${x.id}`}>
                {sep && <div className="tl-day">{day}</div>}
                <div className={`tl-row sev-${x.severity}`}
                  onClick={() => (x.kind === "event" ? openEvent(x.id) : x.kind === "file" ? openFile(x.id) : setShot(x.url))}>
                  <time>{hhmm(x.at)}</time>
                  <span className="tl-ic" title={t(TYPE_LABEL[x.type] || x.type)}>{TL_ICON[x.type] || "•"}</span>
                  <span className="tl-type">{t(TYPE_LABEL[x.type] || x.type)}</span>
                  <span className="tl-desc">{desc(x)}</span>
                  {x.severity !== "info" && <Chip sev={x.severity}>{x.severity === "crit" ? t("Maxfiy") : t("Diqqat")}</Chip>}
                </div>
              </Fragment>
            );
          })}
          {more && <button className="mini" onClick={() => load(items.length)}>{t("Yana yuklash")}</button>}
        </div>
      )}
      {shot && <div className="modal-bg" onClick={() => setShot(null)}><img className="tl-shot" src={mediaUrl(shot)} alt="" /></div>}
    </div>
  );
}

// Xodim qaysi kompyuterda qachondan qachongacha ishlagan — yozuvlar shu davrlarga qarab muhrlangan
function AssignmentHistory({ rows }) {
  const d = (v) => (v ? toDate(v).toLocaleString(getLocale(), { dateStyle: "medium", timeStyle: "short" }) : t("hozirgacha"));
  return (
    <div className="tbl-wrap">
      <p className="note">{t("Har bir yozuv kelgan paytdagi xodimga biriktiriladi. Kompyuter boshqa xodimga o'tkazilsa, oldingi ishlar shu xodimda qoladi.")}</p>
      <table>
        <thead><tr><th>{t("Kompyuter")}</th><th>{t("Windows akkaunti")}</th><th>{t("Qachondan")}</th><th>{t("Qachongacha")}</th><th>{t("Kim")}</th><th>{t("Sabab")}</th></tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}><td className="mono">{r.hostname || `#${r.agent_id}`}</td><td className="mono">{r.os_user || t("barchasi")}</td>
              <td>{d(r.from)}</td><td>{d(r.to)}</td><td>{r.by || "—"}</td><td>{r.reason || "—"}</td></tr>))}
          {rows.length === 0 && <tr><td colSpan="6"><Empty>{t("Topilmadi")}</Empty></td></tr>}
        </tbody>
      </table>
    </div>
  );
}

// Butun ilovani o'raydi: davr filtri, drill panel va yozuvni ochish (hodisa / fayl)
export function DrillHost({ amap, period, go, children }) {
  const [spec, setSpec] = useState(null);
  const [rec, setRec] = useState(null);
  // Ochiq xodim profili URL'da (?emp=ID) — refresh qilinsa ham ochiq qoladi
  const [emp, setEmpState] = useState(() => Number(readRoute().params.emp) || null);
  const setEmp = (id) => { setEmpState(id); setRouteParam("emp", id || ""); };
  useEffect(() => {
    const onPop = () => setEmpState(Number(readRoute().params.emp) || null);
    window.addEventListener("popstate", onPop);
    window.addEventListener("hashchange", onPop);
    return () => { window.removeEventListener("popstate", onPop); window.removeEventListener("hashchange", onPop); };
  }, []);
  const [employees, setEmployees] = useState([]);
  const reloadEmployees = () => api.employees().then(setEmployees).catch(() => {});
  useEffect(() => { reloadEmployees(); const id = setInterval(reloadEmployees, 60000); return () => clearInterval(id); }, []);
  const emap = {};
  employees.forEach((e) => { emap[e.id] = e.full_name; });
  const employeeOfAgent = (agentId) => employees.find((e) => e.devices.some((d) => d.agent_id === agentId))?.id || null;
  const pq = periodQuery(period);
  const pk = `${period?.from || ""}|${period?.to || ""}`;
  async function openEvent(id) { if (!id) return; try { setRec({ kind: "event", data: await api.event(id) }); } catch { /* */ } }
  async function openFile(id) { if (!id) return; try { setRec({ kind: "file", data: await api.fileOpen(id) }); } catch { /* */ } }
  function openDetection(d) { if (d.source === "file") openFile(d.ref_id); else openEvent(d.ref_id); }
  const openEmployee = (id) => { if (id) { setSpec(null); setEmp(id); } };
  const value = { period, pq, pk, amap, emap, employees, employeeOfAgent, reloadEmployees,
                  go, drill: setSpec, openEvent, openFile, openDetection, openEmployee };
  return (
    <AppCtx.Provider value={value}>
      {children}
      {emp && <EmployeeProfile employeeId={emp} onClose={() => setEmp(null)} />}
      {spec && <DrillDrawer spec={spec} onClose={() => setSpec(null)} />}
      {rec?.kind === "event" && <EventDetail ev={rec.data} onClose={() => setRec(null)} />}
      {rec?.kind === "file" && <FileViewer file={rec.data} onClose={() => setRec(null)} />}
    </AppCtx.Provider>
  );
}
