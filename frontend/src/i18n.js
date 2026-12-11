// Tillar: O'zbek (lotin) — asosiy, Ўзбек (кирилл) — avtomatik transliteratsiya, Русский — lug'at.
// Foydalanish: t("Lotincha matn")  yoki  t("{n} ta topildi", { n: 5 })
// Kalit = o'zbekcha lotin matn. Rus tarjimasi bo'lmasa — lotincha ko'rsatiladi.
import RU from "./i18n_ru.js";

export const LANGS = [
  { code: "uz", label: "O'zbekcha", short: "O'z" },
  { code: "uzc", label: "Ўзбекча", short: "Ўз" },
  { code: "ru", label: "Русский", short: "Ру" },
];
export const LOCALE = { uz: "uz-Latn", uzc: "uz-Cyrl", ru: "ru" };

let LANG = (() => {
  try { const l = localStorage.getItem("qalqon_lang"); return LANGS.some((x) => x.code === l) ? l : "uz"; }
  catch { return "uz"; }
})();

export function getLang() { return LANG; }
export function getLocale() { return LOCALE[LANG] || "uz"; }
export function setLang(code) {
  LANG = code;
  try { localStorage.setItem("qalqon_lang", code); } catch { /* */ }
  try { document.documentElement.lang = code === "ru" ? "ru" : "uz"; } catch { /* */ }
}

// ---------- Lotin -> Kirill (o'zbek) ----------
const MAP = {
  a: "а", b: "б", d: "д", e: "е", f: "ф", g: "г", h: "ҳ", i: "и", j: "ж", k: "к", l: "л",
  m: "м", n: "н", o: "о", p: "п", q: "қ", r: "р", s: "с", t: "т", u: "у", v: "в", x: "х",
  y: "й", z: "з", c: "ц",
};
const APOS = /['ʻʼ‘’`]/;
// Transliteratsiya qilinmaydigan so'zlar (brend/texnik)
const KEEP = new Set(["chrome", "excel", "word", "outlook", "windows", "desktop", "edge", "firefox",
  "google", "whatsapp", "best-effort", "uia", "exe", "admin", "superadmin", "operator", "auditor"]);

function translitWord(w) {
  if (/^[A-Z]{2,}$/.test(w)) return w;                 // qisqartma: DLP, USB, OCR, URL
  if (KEEP.has(w.toLowerCase())) return w;
  let out = "";
  for (let i = 0; i < w.length; i++) {
    const c = w[i]; const lc = c.toLowerCase(); const up = c !== lc;
    const n = w[i + 1] || ""; const ln = n.toLowerCase();
    let r = null; let adv = 0;
    if ((lc === "o" || lc === "g") && APOS.test(n)) { r = lc === "o" ? "ў" : "ғ"; adv = 1; }
    else if (lc === "s" && ln === "h") { r = "ш"; adv = 1; }
    else if (lc === "c" && ln === "h") { r = "ч"; adv = 1; }
    else if (lc === "y" && "aue".includes(ln) && ln) { r = { a: "я", u: "ю", e: "е" }[ln]; adv = 1; }
    else if (lc === "y" && ln === "o" && !APOS.test(w[i + 2] || "")) { r = "ё"; adv = 1; }
    else if (APOS.test(c)) { r = "ъ"; }
    else if (lc === "e" && i === 0) { r = "э"; }
    else if (MAP[lc]) { r = MAP[lc]; }
    else { out += c; continue; }
    out += up ? r.toUpperCase() : r;
    i += adv;
  }
  return out;
}

export function translit(s) {
  // {placeholder}lar, URL/fayl nomlari (ichida nuqta, slash, @, raqam) o'zgarmaydi
  return s.split(/(\{[^}]+\}|\s+)/).map((chunk) => {
    if (!chunk || /^\s+$/.test(chunk) || /^\{[^}]+\}$/.test(chunk)) return chunk;
    if (/[A-Za-z][.@_][A-Za-z0-9]|:\/\/|\d/.test(chunk)) return chunk;   // URL, fayl nomi, raqam
    if (/e-?mail|webmail|best-effort/i.test(chunk)) return chunk;
    return chunk.replace(/[A-Za-zʻʼ‘’'`]+/g, (w) => {
      // so'z boshidagi apostrof (tirnoq) — translitga kirmasin
      const lead = w.match(/^['ʻʼ‘’`]+/); const body = lead ? w.slice(lead[0].length) : w;
      return (lead ? lead[0] : "") + translitWord(body);
    });
  }).join("");
}

export function t(s, vars) {
  if (s === null || s === undefined || s === "") return s;
  s = String(s);
  let out = LANG === "ru" ? (RU[s] ?? s) : LANG === "uzc" ? translit(s) : s;
  if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (vars[k] !== undefined ? vars[k] : m));
  return out;
}
