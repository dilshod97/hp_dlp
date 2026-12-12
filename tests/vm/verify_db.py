"""VM e2e sinovi: har ssenariy natijasini BAZANING O'ZIDAN tekshiradi (PASS/FAIL + dalil).

  python tests/vm/verify_db.py [~/.hp-dlp-vmtest/test.db] [--json out.json]

Ssenariylar tests/vm/ dagi qo'llanma bo'yicha VM ichida bajariladi; har biri noyob "HPDLP-Sx" belgisiga ega.
Shaxsiy ma'lumot chiqarilmaydi — faqat sinov belgili yozuvlar ko'rsatiladi.
"""
import json
import os
import sqlite3
import sys

DB = next((a for a in sys.argv[1:] if a.endswith(".db")), os.path.expanduser("~/.hp-dlp-vmtest/test.db"))
db = sqlite3.connect(DB)
db.row_factory = sqlite3.Row
results = []


def ev(where, *args):
    return [dict(r) for r in db.execute(f"select * from event where {where} order by id", args)]


def det(e):
    return json.loads(e["details"] or "{}") or {}


def check(sid, name, ok, evidence):
    results.append({"id": sid, "name": name, "status": "PASS" if ok else "FAIL", "evidence": evidence})


# S1 klaviatura + DLP kalit so'z
k = ev("type='keyboard' and text like '%HPDLP-S1 %'")
check("S1", "Klaviatura (Notepad) + 'maxfiy' -> crit",
      len(k) == 1 and k[0]["severity"] == "crit" and (k[0]["app"] or "").lower() == "notepad.exe",
      [(e["app"], e["severity"], e["text"][:60]) for e in k])

# S2 bufer + karta
c = ev("type='clipboard' and text like '%HPDLP-S2%'")
check("S2", "Bufer + karta raqami -> crit, maskalangan",
      len(c) >= 1 and all(e["severity"] == "crit" and any(x.get("kind") == "card" for x in det(e).get("dlp", [])) for e in c),
      [(e["severity"], det(e).get("dlp")) for e in c])

# S3 veb: to'liq URL + davomiylik
w = ev("type='web' and (details like '%example.com%' or details like '%kun.uz%')")
urls = {det(e).get("url") for e in w}
check("S3", "Veb-sayt: to'liq URL + vaqt (example.com, kun.uz)",
      any((u or "").startswith("https://example.com") for u in urls) and any("kun.uz" in (u or "") for u in urls)
      and all(det(e).get("duration_sec") for e in w),
      sorted(u for u in urls if u))

# S4 parol / SMS kod yozilmasligi, oddiy maydon yozilishi
allk = ev("type='keyboard'")
leak = [e["text"] for e in allk if "HPDLP-PW-SECRET" in (e["text"] or "") or "731905" in (e["text"] or "")]
normal = [e["text"] for e in allk if "HPDLP-S4" in (e["text"] or "")]
check("S4", "Parol va SMS-kod maydoni YOZILMAYDI, oddiy maydon yoziladi",
      not leak and normal, {"oqib_chiqdi": leak, "oddiy": normal})

# S5 yuklab olingan / yaratilgan hujjat: ushlangan, matni o'qilgan, DLP
f = [dict(r) for r in db.execute("select * from capturedfile where filename like 'HPDLP-S5%' order by id")]
docx = [x for x in f if x["filename"].endswith(".docx")]
xlsx = [x for x in f if x["filename"].endswith(".xlsx")]
check("S5a", "Downloads'ga yuklangan docx: ushlandi, matni o'qildi, crit",
      len(docx) == 1 and docx[0]["extract_method"] == "docx" and docx[0]["severity"] == "crit"
      and "HPDLP-S5" in (docx[0]["content_text"] or ""),
      [(x["filename"], x["channel"], x["extract_method"], x["severity"]) for x in docx])
check("S5b", "Documents'dagi xlsx: ushlandi, matni o'qildi, crit",
      len(xlsx) >= 1 and xlsx[0]["extract_method"] == "xlsx" and xlsx[0]["severity"] == "crit",
      [(x["filename"], x["extract_method"], x["severity"]) for x in xlsx])

# S5c fayl harakatlari: yaratildi / nomi o'zgardi / o'chirildi
fm = ev("type='file_monitor' and (title like '%HPDLP-S5b%' or text like '%HPDLP-S5b%' or details like '%HPDLP-S5b%')")
acts = {det(e).get("action") for e in fm}
check("S5c", "Fayl harakati: yaratildi + ko'chirildi(nomi) + o'chirildi", {"created", "moved", "deleted"} <= acts,
      sorted(a for a in acts if a))

# S6 Telegram matn (Saved Messages): bitta tuzilmali chiquvchi xabar, crit, panelda takrorsiz
# (oldingi sinovlardagi xabarlar ham chat tarixidan tiklanadi — har bir xabar ID bir marta bo'lishi shart)
t6 = ev("type='telegram' and text like '%HPDLP-S6%'")
ids6 = [det(e).get("msg_id") for e in t6]
check("S6", "Telegram matn: har xabar 1 marta, chiquvchi, crit, to'g'ri chat",
      t6 and len(ids6) == len(set(ids6)) and all(det(e).get("direction") == "out" and e["severity"] == "crit"
                                                  and e["title"] == "Saved Messages" for e in t6),
      [(e["title"], det(e).get("direction"), e["severity"], det(e).get("msg_id"), e["occurred_at"]) for e in t6])

# S7 Telegram fayl: xabar (vaqti to'g'ri) + faylning o'zi ushlangan (telegram_out, matn, crit)
t7 = ev("type='telegram' and details like '%HPDLP-S7%'")
f7 = [dict(r) for r in db.execute("select * from capturedfile where filename like 'HPDLP-S7%' and channel='telegram_out'")]
ids7 = [det(e).get("msg_id") for e in t7]
last6, last7 = (t6[-1] if t6 else None), (t7[-1] if t7 else None)
ok7 = (t7 and len(ids7) == len(set(ids7))
       and all(det(e).get("direction") == "out" and det(e).get("kind") == "file" and det(e).get("time") for e in t7)
       # oxirgi fayl xabari vaqti matnli xabar bilan bir soat ichida (vaqt Telegram'dan to'g'ri olingan)
       and last6 and last7 and last7["occurred_at"][:13] == last6["occurred_at"][:13]
       and f7 and all(x["extract_method"] == "docx" and x["severity"] == "crit" and x["context_title"] == "Saved Messages"
                      for x in f7))
check("S7", "Telegram fayl: xabar + faylning o'zi (yuborilgan, matni o'qilgan, crit)", ok7,
      {"xabar": [(e["occurred_at"], det(e).get("kind"), det(e).get("time")) for e in t7],
       "fayl": [(x["channel"], x["context_title"], x["extract_method"], x["severity"]) for x in f7]})

# S8 dastur o'rnatildi
s8 = ev("type='software' and title like '%HPDLP-S8%'")
check("S8", "Yangi dastur o'rnatildi hodisasi", any(det(e).get("action") == "installed" for e in s8),
      [(e["title"], det(e).get("action")) for e in s8])

# S9 printer qo'shildi / olib tashlandi
s9 = ev("type='printer' and title like '%HPDLP-S9%'")
check("S9", "Printer qo'shildi + olib tashlandi", {"added", "removed"} <= {det(e).get("action") for e in s9},
      [(e["title"][:50], det(e).get("action")) for e in s9])

# S10 skrinshotlar
n = db.execute("select count(*) from screenshot").fetchone()[0]
check("S10", "Skrinshotlar olinmoqda", n > 0, n)

# S11 jonli kuzatuv audit
lv = db.execute("select count(*) from auditlog where action='live_view'").fetchone()[0]
check("S11", "Jonli kuzatuv seansi audit'da", lv > 0, lv)

# S12 oflayn navbat
s12 = ev("text like '%HPDLP-S12%'")
check("S12", "Server o'chiqligida yozilgan hodisa keyin yetib keldi", len(s12) >= 1,
      [(e["type"], e["occurred_at"]) for e in s12])

# S13 klaviatura matni oyna/chat bo'yicha ajratiladi (Notepad -> Telegram, Enter/kutishsiz)
k13 = ev("type='keyboard' and text like '%HPDLP-S13%'")
word = [e for e in k13 if "S13-WORD" in e["text"]]
tg = [e for e in k13 if "S13-TG" in e["text"]]
check("S13", "Klaviatura: Notepad va Telegram'da yozilgan matn alohida, to'g'ri oynaga bog'langan",
      word and tg and not any("S13-WORD" in e["text"] and "S13-TG" in e["text"] for e in k13)
      and all((e["app"] or "").lower() == "notepad.exe" for e in word)
      and all("telegram" in (e["app"] or "").lower() and e["title"] == "Saved Messages" for e in tg),
      [(e["app"], e["title"][:30], e["text"][:60]) for e in k13])

# S14 o'chirishdan himoya: xodim agentni o'ldirdi -> qayta ishga tushdi + serverga tamper izi
k14 = ev("type='agent' and severity='warn'")
check("S14", "Agent o'ldirilsa: avtomatik qayta ishga tushadi + 'to'xtatilgan edi' ogohlantirishi",
      any(det(e).get("action") == "killed" for e in k14), [(e["title"], det(e).get("gap_sec")) for e in k14])

# S15 xodim almashdi: o'tkazishdan keyingi yozuv yangi xodimda, oldingilari eski xodimda
new_emp = db.execute("select id from employee where full_name='HPDLP-S15 Yangi Xodim' order by id desc").fetchone()
s15 = ev("type='keyboard' and text like '%HPDLP-S15%'")
s1 = ev("type='keyboard' and text like '%HPDLP-S1 %'")
check("S15", "Kompyuter yangi xodimga o'tdi: yangi yozuv yangi xodimda, eskisi eski xodimda",
      new_emp and s15 and s1 and all(e["employee_id"] == new_emp[0] for e in s15)
      and all(e["employee_id"] and e["employee_id"] != new_emp[0] for e in s1),
      {"yangi_xodim": new_emp and new_emp[0], "S15": [e["employee_id"] for e in s15], "S1": [e["employee_id"] for e in s1]})

# S16 ekran bloklash: agent qo'lladi, bir martalik kod bilan ochildi (server holati tozalandi, audit)
applied = ev("type='agent' and details like '%lock_applied%'")
by_code = db.execute("select count(*) from auditlog where action='agent_unlock_code'").fetchone()[0]
lk = db.execute("select lock_screen, lock_isolate from agent order by id limit 1").fetchone()
check("S16", "Ekran bloklandi (agent tasdiqladi) va bir martalik kod bilan ochildi",
      any("tarmoq" not in (e["text"] or "") for e in applied) and by_code >= 1,
      {"qollandi": len(applied), "kod_bilan_ochildi": by_code})

# S17 tarmoqdan ajratish: guard qo'lladi, ajratilganda internet yopiq / DLP serveri ochiq, hodisa yetib keldi, ochildi
STATE = os.environ.get("HP_VMTEST_DIR", os.path.expanduser("~/.hp-dlp-vmtest"))
def _rd(n):
    try:
        return open(os.path.join(STATE, n), encoding="utf-8").read()
    except OSError:
        return ""
iso, rest = _rd("s17-isolated.txt"), _rd("s17-restored.txt")
s17 = ev("text like '%HPDLP-S17%'")
check("S17", "Tarmoqdan ajratish: internet yopiq, DLP serveri ochiq, hodisalar keladi; ochilgach tiklandi",
      any("tarmoq" in (e["text"] or "") for e in applied)
      and "example.com -> YOPIQ" in iso and "telegram.org -> YOPIQ" in iso and "8050/health -> OCHIQ" in iso
      and "example.com -> OCHIQ" in rest and "telegram.org -> OCHIQ" in rest and s17 and lk and not lk[1],
      {"ajratilgan": iso.split(), "tiklangan": rest.split(), "S17_hodisa": len(s17)})
own = db.execute("select count(*) from event where type='keyboard' and app in ('hp-dlp-agent.exe','__self__')").fetchone()[0]
check("Q6", "Bloklash oynasiga kiritilgan kod klaviaturadan yozilmagan", own == 0, own)
# Q7 bloklangan paytda tugmalar orqadagi dasturlarga (Telegram va h.k.) o'tmagan — ochish kodi hech qayerda yo'q
code16 = _rd("s16_code").strip()
leak = db.execute("select count(*) from event where ? <> '' and (text like '%' || ? || '%' or title like '%' || ? || '%')",
                  (code16, code16, code16)).fetchone()[0]
check("Q7", "Bloklash paytida tugmalar orqadagi dasturga o'tmagan (kod hech qayerga yozilmagan)", code16 and leak == 0,
      {"kod_bor": bool(code16), "oqish": leak})

# S18 dastur ishga tushirildi / yopildi
pr = ev("type='process' and app like 'charmap%'")
check("S18", "Dastur ishga tushirildi va yopildi (ishlagan vaqti bilan)",
      {"started", "stopped"} <= {det(e).get("action") for e in pr}
      and any(det(e).get("duration_sec") is not None for e in pr if det(e).get("action") == "stopped"),
      [(e["title"], det(e).get("duration_sec")) for e in pr])

# S19 chop etish: hujjat, printer, sahifalar, egasi — SYSTEM jurnalidan; xodimga biriktirilgan
pj = ev("type='print' and details like '%HPDLP-S19-Printer%'")
check("S19", "Chop etilgan hujjat: nomi, printer, sahifalar, egasi; xodimga biriktirilgan",
      pj and all(det(e).get("pages") and det(e).get("owner") and e["employee_id"] for e in pj),
      [(e["title"], det(e).get("printer"), det(e).get("pages"), det(e).get("owner"), e["employee_id"]) for e in pj])

# S20 internet yo'q paytida yozilgan matn + tushgan fayl, agent o'ldirilib qayta ishga tushgan — hammasi yetib keldi
k20 = ev("type='keyboard' and text like '%HPDLP-S20%'")
f20 = [dict(r) for r in db.execute("select * from capturedfile where filename like 'HPDLP-S20%'")]
check("S20", "Oflayn + agent o'ldirilgan: matn va fayl (ichi o'qilgan) diskdagi navbatdan yetib keldi",
      k20 and f20 and all(x["extract_method"] == "docx" and x["severity"] == "crit" for x in f20),
      {"matn": [e["occurred_at"] for e in k20], "fayl": [(x["filename"], x["extract_method"]) for x in f20]})

# Umumiy sifat: tuzilmali Telegram'da bitta xabar ID'si bir martadan ortiq yo'q; telegramda chat nomi bo'sh emas
dup = db.execute("""select count(*) from (select title, json_extract(details,'$.msg_id') m, count(*) c from event
                    where type='telegram' and json_extract(details,'$.source')='weba' group by 1,2 having c>1)""").fetchone()[0]
empty_chat = db.execute("select count(*) from event where type='telegram' and coalesce(title,'')=''").fetchone()[0]
future = db.execute("select count(*) from event where occurred_at > datetime('now','+5 minutes')").fetchone()[0]
check("Q1", "Telegram: takroriy xabar yo'q, chat nomi bo'sh emas", dup == 0 and empty_chat == 0,
      {"takror_id": dup, "bosh_chat": empty_chat})
check("Q2", "Kelajak sanali hodisa yo'q", future == 0, future)
# Q4 klaviatura matni harfma-harf bo'linmagan (bitta-ikki belgili bo'laklar yo'q)
tiny = db.execute("select count(*) from event where type='keyboard' and length(trim(text)) <= 2").fetchone()[0]
check("Q4", "Klaviatura matni bo'laklanmagan (1–2 belgili yozuv yo'q)", tiny == 0, tiny)
# Q5 har yozuv xodimga muhrlangan
unst = db.execute("select (select count(*) from event where employee_id is null) + (select count(*) from capturedfile where employee_id is null)").fetchone()[0]
check("Q5", "Barcha hodisa va fayllar xodimga biriktirilgan", unst == 0, unst)
# Q8 navbatdan hech narsa yo'qolmagan (bo'shliq / qayta boshlanish ogohlantirishi yo'q), takrorlar saqlanmagan
qw = db.execute("select count(*) from event where type='agent' and (details like '%queue_gap%' or details like '%queue_reset%' or details like '%queue_dropped%')").fetchone()[0]
check("Q8", "Agent navbatidan hech bir yozuv yo'qolmagan", qw == 0, qw)
# Q9 bir xil ma'lumot qayta saqlanmagan: aynan bir xil fayl harakati, fayl nusxasi diskda, surat, bufer matni
win = (db.execute("select coalesce(dedupe_minutes, 5) from policy").fetchone() or [5])[0]
# siyosatdagi oraliq ichida aynan bir xil fayl harakati (agent, mazmun, nom, kanal, chat, manzil) ikki marta yo'q
dup_files = db.execute("""select count(*) from capturedfile e join capturedfile p on p.id < e.id and p.agent_id = e.agent_id
    and p.sha256 = e.sha256 and p.filename = e.filename and coalesce(p.channel,'') = coalesce(e.channel,'')
    and coalesce(p.context_title,'') = coalesce(e.context_title,'') and coalesce(p.source_path,'') = coalesce(e.source_path,'')
    and abs(julianday(e.occurred_at) - julianday(p.occurred_at)) * 1440 <= ?""", (win,)).fetchone()[0]
blob_copies = db.execute("select count(*) from (select sha256, count(distinct path) n from capturedfile where sha256 is not null group by 1 having n > 1)").fetchone()[0]
shot_dups = db.execute("""select count(*) from screenshot s join screenshot p on p.id = (select max(id) from screenshot x
    where x.agent_id = s.agent_id and x.id < s.id) where s.sha256 = p.sha256""").fetchone()[0]
# siyosatdagi oraliq (standart 5 daqiqa) ichida bir xil bufer matni ikki marta yo'q
clip_dups = db.execute("""select count(*) from event e join event p on p.agent_id = e.agent_id and p.type = 'clipboard'
    and p.id < e.id and p.text = e.text and abs(julianday(e.occurred_at) - julianday(p.occurred_at)) * 1440 <= ?
    where e.type = 'clipboard'""", (win,)).fetchone()[0]
check("Q9", "Bir xil ma'lumot qayta saqlanmagan (fayl harakati, fayl nusxasi, surat, bufer)",
      dup_files == 0 and blob_copies == 0 and shot_dups == 0 and clip_dups == 0,
      {"fayl_harakati": dup_files, "fayl_nusxasi": blob_copies, "surat": shot_dups, "bufer": clip_dups})
# Q10 oflayn olingan suratlar asl vaqti bilan (qabul vaqti emas): bir vaqtga tushgan suratlar yo'q
same_t = db.execute("select count(*) from (select agent_id, substr(occurred_at,1,19) t, count(*) c from screenshot group by 1,2 having c > 1)").fetchone()[0]
late_f = db.execute("""select count(*) from capturedfile where filename like 'HPDLP-S20%'
    and (julianday(created_at) - julianday(occurred_at)) * 86400 > 20""").fetchone()[0]
check("Q10", "Oflayn paytdagi surat/fayl olingan vaqti bilan (qabul vaqti emas)", same_t == 0 and late_f >= 1,
      {"bir_vaqtga_tushgan_surat": same_t, "S20_fayl_asl_vaqtli": late_f})
# Q3 sinov xabarlari/fayllari FAQAT Saved Messages'ga bog'langan (chat almashishda noto'g'ri chatga yozilmagan)
wrong_ev = db.execute("""select count(*) from event where type='telegram' and text like '%HPDLP-%'
                         and title <> 'Saved Messages'""").fetchone()[0]
wrong_f = db.execute("""select count(*) from capturedfile where filename like 'HPDLP-S7%' and channel = 'telegram_out'
                        and coalesce(context_title,'') <> 'Saved Messages'""").fetchone()[0]
check("Q3", "Telegram sinov yozuvlari boshqa chatga yozilmagan", wrong_ev == 0 and wrong_f == 0,
      {"xabar": wrong_ev, "fayl": wrong_f})

w = max(len(r["name"]) for r in results)
for r in results:
    print(f"[{r['status']}] {r['id']:4} {r['name']:<{w}}  {json.dumps(r['evidence'], ensure_ascii=False, default=str)[:160]}")
fails = [r for r in results if r["status"] == "FAIL"]
print(f"\nJami {len(results)}: {len(results) - len(fails)} PASS, {len(fails)} FAIL")
if "--json" in sys.argv:
    json.dump(results, open(sys.argv[sys.argv.index("--json") + 1], "w"), ensure_ascii=False, indent=1, default=str)
sys.exit(1 if fails else 0)
