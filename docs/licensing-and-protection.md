# Litsenziyalash, himoya va sotish modeli

Maqsad: HP DLP ni tashkilotlarga **sotish**, **har qurilma (agent) uchun alohida**
to'lov olish, va mijoz tizimni **buzib litsenziyani chetlab o'ta olmasligi**.

---

## 0. Bitta muhim haqiqat (buni bilib qo'yish shart)

Agar server **mijozning o'z infratuzilmasida** (on-premise) tursa — bu DLP uchun
deyarli muqarrar, chunki davlat tashkiloti maxfiy ma'lumotni tashqariga chiqarmaydi —
unda mijozning IT-admini texnik jihatdan **hamma narsaga ega**. Shuning uchun:

> **100% buzib bo'lmaydigan on-premise litsenziya mavjud emas.** Kim serverni
> boshqarsa, yetarli vaqt va bilim bilan tekshiruvlarni chetlab o'tishi *mumkin*.

To'g'ri maqsad — **"imkonsiz" emas, balki "iqtisodiy/texnik jihatdan foydasiz va
aniqlanadigan"** qilish. Bunga quyidagilar birgalikda erishadi: kriptografik
litsenziya + kompilyatsiya + apparatga bog'lash + onlayn heartbeat + shartnoma/huquq.

### Ikki xil tahdidni ajratish shart (ular boshqa yechim talab qiladi)

| Tahdid | Kim | Yechim | Erishsa bo'ladimi? |
|---|---|---|---|
| **A. Xodim** agentni o'chirmoqchi/chetlab o'tmoqchi | mijoz ichidagi oddiy foydalanuvchi | Agent anti-tamper (Service, watchdog, PPL, imzo) | **Ha, to'liq** |
| **B. Mijoz tashkiloti** to'lamay ko'proq qurilmaga o'rnatmoqchi yoki litsenziyani buzmoqchi | mijozning IT-admini | Kriptografik litsenziya + onlayn heartbeat + apparatga bog'lash + shartnoma | **Qisman** (qiyin + aniqlanadigan qilinadi) |

Ko'p odam bu ikkisini aralashtiradi. "Agent'ni himoya qilish" (A) mijozning
seat'ni aldashini (B) to'xtatmaydi — B uchun **markaziy litsenziya hisobi** kerak.

---

## 1. Litsenziya modeli

Litsenziya — **sizning maxfiy kalitingiz bilan imzolangan** ma'lumot. Mijoz uni
o'qiy oladi, lekin **soxtalashtira olmaydi** (sizda — maxfiy kalit, unda — faqat ochiq kalit).

```jsonc
// license.key (imzolangan)
{
  "license_id": "ACH-2026-0007",
  "org_name":   "Hisob palatasi",
  "max_agents": 200,              // nechta qurilmaga ruxsat (= 151/200 gauge)
  "features":   ["dlp","ocr","web","telegram","enforcement"],  // modullar
  "issued_at":  "2026-01-01",
  "expires_at": "2027-01-01",     // obuna muddati
  "grace_days": 14,               // muddatdan keyin "imtiyozli" davr
  "hw_fingerprint": "sha256:ab12…", // shu serverga bog'lash (ixtiyoriy, qattiq)
  "sig": "ed25519:…"              // IMZO — siz qo'yasiz
}
```

- **Imzo algoritmi:** Ed25519 (kichik, tez, stdlib `cryptography` bilan).
- **Maxfiy kalit — faqat sizда** (offline sейфда / HSM / alohida kompyuter). Hech
  qachon repo'ga yoki serverga tushmaydi.
- **Ochiq kalit — backend ichiga** kompilyatsiya qilib joylashtiriladi.
- Litsenziya mintaqasi: **bitta tashkilot = bitta litsenziya fayli**.

---

## 2. Enforcement — qayerda va qanday tekshiriladi

### 2.1 Server ishga tushganda
1. `license.key` ni o'qiydi → **imzoni ochiq kalit bilan tekshiradi**. Noto'g'ri → ishga tushmaydi.
2. `expires_at` tekshiradi. O'tgan bo'lsa: `grace_days` ichida — ogohlantirish bilan ishlaydi; undan keyin — **faqat o'qish** rejimiga o'tadi (yangi hodisa qabul qilmaydi) yoki to'xtaydi.
3. `hw_fingerprint` ni joriy server fingerprintiga solishtiradi (bog'langan bo'lsa) → mos kelmasa ishlamaydi (litsenziyani boshqa serverga ko'chirib bo'lmaydi).

### 2.2 Har bir agent ro'yxatdan o'tganda (seat limiti — eng muhim)
`hello` endpointida:
```
faol_agentlar = count(Agent: last_seen > 30 kun)
agar yangi agent_uid VA faol_agentlar >= max_agents:
    -> 403 "Litsenziya limiti to'ldi (200/200). Qo'shimcha qurilma uchun litsenziya kengaytiring."
```
Bu aynan Datagaze'dagi **"Litsenziyadan foydalanish 151/200"** gauge'ining mantig'i.
Natija: mijoz **pul to'lamagan qurilmaga agent o'rnata olmaydi** — server rad etadi.

### 2.3 Panelда ko'rsatish
- Litsenziya holati: kim uchun, muddati, `N/max` qurilma (gauge).
- Muddat tugashiga yaqin — ogohlantirish (obunani uzaytirish uchun).

### 2.4 Per-agent kalit + enrollment (seat'ni mustahkamlaydi)
Hozir hamma agent bitta umumiy kalitdan foydalanadi → bittasini ko'chirib cheksiz
soxta agent yasash mumkin. Yechim (xavfsizlik ko'rigida ham bor):
- Har tashkilotga **enrollment token**. Agent birinchi marta shu token bilan ro'yxatdan o'tadi.
- Server unga **noyob agent kaliti** beradi (seat band qilinadi).
- Shunda "bitta kalit = ko'p agent" aldovi yopiladi, seat hisobi aniq bo'ladi.

---

## 3. Server'ni mijoz boshqargani uchun — 3 darajali himoya

Mijoz serverni o'zi boshqargani uchun (0-bo'lim), enforcement'ni chetlab o'tishni
**qiyin va aniqlanadigan** qilamiz:

### Daraja 1 — Kodni yopiq yetkazish (majburiy)
- Mijozga **manba kod berilmaydi**. Faqat **Docker image** (yoki kompilyatsiya qilingan).
- Litsenziyani tekshiruvchi modulni **Nuitka/Cython** bilan native binary'ga aylantirish
  → `license.py` ni oddiy tahrir qilib bo'lmaydi.
- Integrity self-check: muhim fayllar hash'i buzilsa — ishlamaydi.

### Daraja 2 — Onlayn aktivatsiya / heartbeat (eng kuchli, internet bo'lsa)
- Mijoz serveri **sizning litsenziya serveringizga** (`lic.yourcompany.uz`) davriy
  heartbeat yuboradi: `{license_id, hw_fp, agent_count, version}`.
- **Haqiqiy seat hisobi markazda — sizda** turadi. Mijoz mahalliy kodni patch qilsa ham,
  siz markazда haqiqiy sonni ko'rasiz → **over-deployment aniqlanadi**, litsenziyani
  **revoke** qila olasiz (keyingi heartbeat'da server bloklanadi).
- Bu — on-premise'да B tahdidiga qarshi **yagona haqiqiy** nazorat.
- **Kamchilik:** internet kerak. Agar mijoz **air-gap** (internetsiz) bo'lsa — bu ishlamaydi,
  faqat 1 va 3-darajaga tayaniladi.

### Daraja 3 — Shartnoma + huquqiy (B2G'da kuchli)
- Litsenziya shartnomasi: ruxsat etilgan qurilma soni, **audit huquqi**, jarima.
- Davlat tashkiloti bilan ishda shartnoma buzilishi jiddiy oqibat — bu real to'siq.
- Litsenziya faylida org nomi + ID → "kim qaysi litsenziyani buzgani" izlanadi.

> **Natijaviy tavsiya:** 1-daraja (kompilyatsiya) + 2-daraja (heartbeat, internet bo'lsa)
> + 3-daraja (shartnoma) birgalikda. Air-gap mijoz uchun: 1 + 3 + apparatga qattiq
> bog'langan qisqa muddatli (masalan 1 yillik) offline litsenziya, har yili yangilab beriladi.

---

## 4. Agent anti-tamper (A tahdid — xodimga qarshi)

Xodim DLP agentni o'chira olmasligi uchun (bu to'liq hal qilinadi):
- **Windows Service** sifatida ishlaydi + **recovery** (yiqilsa avtomatik qayta ishga tushadi).
- **Watchdog juftlik:** ikki jarayon bir-birini kuzatadi; biri o'ldirilsa — ikkinchisi tiklaydi.
- **Imzolangan yangilanish** (code signing sertifikati) — exe'ni soxta bilan almashtirib bo'lmaydi.
- O'chirish/uninstall faqat **admin + litsenziya tokeni** bilan.
- Antivirus "false positive" bermasligi uchun kod imzolash sertifikati.
- (Ixtiyoriy, kuchli) **PPL / drayver** — lekin bu sertifikat va murakkablik talab qiladi.

> Eslatma: mijozning **IT-admini** baribir o'chira oladi (uning huquqi bor) — bu A emas,
> B tahdid, u 2-3 daraja bilan hal bo'ladi. Agent anti-tamper **oddiy xodimga** qarshi.

---

## 5. Sotish / yetkazish modeli

### Variant 1 — On-premise (davlat uchun asosiy)
- Mijozga: `docker-compose` to'plami (backend + PostgreSQL + frontend) + `license.key`.
- Agent **MSI** — ichida mijoz server URL + enrollment token (per-org konfiguratsiya).
- Mijoz o'z serverida ko'taradi, agentlarni tarqatadi (GPO/SCCM orqali).
- Siz: litsenziya berasiz, yangilanish kanalini ta'minlaysiz, heartbeat'ni kuzatasiz.

### Variant 2 — SaaS / vendor-hosted (agar mijoz ruxsat bersa)
- Siz serverni o'zingiz hostlaysiz → enforcement **to'liq sizда**, buzib bo'lmaydi.
- Lekin DLP maxfiy ma'lumotni yig'adi → davlat tashkiloti buni tashqarida saqlashga
  deyarli rozi bo'lmaydi. **Shuning uchun asosan Variant 1.**

### Litsenziyani mint qilish (siz uchun asbob)
- Alohida **CLI asbob** (`license_mint.py`) — faqat sizда, maxfiy kalit bilan:
  `python license_mint.py --org "Hisob palatasi" --max-agents 200 --expires 2027-01-01 --bind-hw <fp>`
  → imzolangan `license.key` chiqaradi. Maxfiy kalit internetga ulanmagan mashinada turadi.

---

## 6. Implementatsiya rejasi (mavjud FastAPI kodiga)

### Bosqich L1 — Offline imzolangan litsenziya + seat limiti (asosiy, ~1 hafta)
1. `backend/app/license.py` — Ed25519 imzo tekshirish, ochiq kalit embed, `load_license()`.
2. Startup'da (`main.py` lifespan) litsenziya tekshiruvi; yaroqsiz → refuse/read-only.
3. `ingest.hello` — seat limiti enforcement (`max_agents`).
4. `License` holati + gauge panelда (`/stats/license`).
5. `license_mint.py` — sizning mint asbobingiz (maxfiy kalit bilan).
6. Server hardware fingerprint (`machine-id`+MAC hash) → litsenziyaga bog'lash.

### Bosqich L2 — Per-agent kalit + enrollment (~3-5 kun)
1. `EnrollmentToken` model (per-org).
2. `hello` → token tekshirib, noyob agent kaliti beradi; seat band qiladi.
3. Agentда kalitni xavfsiz saqlash.

### Bosqich L3 — Onlayn heartbeat + revoke (internet mijozlar uchun, ~1 hafta)
1. Mijoz serveri → vendor litsenziya serveriga davriy heartbeat.
2. Vendor paneli: litsenziyalar, haqiqiy seat, over-deployment ogohlantirish, **revoke**.
3. Server revoke'ni oladi → bloklanadi.

### Bosqich L4 — Anti-tamper + yopiq yetkazish (~2 hafta)
1. Agent: Windows Service + watchdog + imzolangan update + code signing sertifikati.
2. Backend: Nuitka/Cython bilan litsenziya moduli native binary; integrity check.
3. Docker image sifatida yetkazish (manba yopiq).

---

## 6a. L1 — BAJARILDI (offline imzolangan litsenziya + seat limiti) ✅

Kodda amalga oshirildi va Mac'da sinovdan o'tdi:
- `backend/app/licensing.py` — Ed25519 imzo tekshirish, apparat fingerprint, grace, DEV rejimi
- `backend/app/main.py` — startup'da litsenziya tekshiruvi (yo'q bo'lsa DEV, crash yo'q)
- `backend/app/routers/ingest.py` — `hello` da **seat limiti** (limitdan oshsa yangi agent → 403)
- `backend/app/routers/dashboard.py` — `GET /api/v1/license` (gauge) + `POST /api/v1/license` (superadmin yuklaydi)
- `tools/license_mint.py` — **vendor** asbobi: kalit juftlik + litsenziya imzolash

Sinov natijasi: valid→`licensed`, soxtalashtirish→`invalid` (imzo rad), muddat→`expired`,
faylsiz→`unlicensed` (DEV max 5), seat limiti: a1/a2 ok, a3 **403**.

### Ishlatish (vendor — siz)
```bash
# 1) Bir marta: kalit juftlik (MAXFIY kalitni internetsiz saqlang)
python tools/license_mint.py genkey --out-dir ./_vendor_keys
# -> public.b64 ni backend'ga: LICENSE_PUBKEY=<public.b64 mazmuni>

# 2) Har mijozga litsenziya (ixtiyoriy: --bind-hw bilan serverга bog'lash)
python tools/license_mint.py issue --key ./_vendor_keys/private.key \
  --org "Hisob palatasi" --license-id ACH-2026-0007 \
  --max-agents 200 --expires 2027-01-01 --features dlp,ocr,web,enforcement \
  --out ./license.key
# -> license.key ni mijoz serveriga qo'yasiz (docker: ./license/license.key)
```

### Mijoz serveriga apparatга bog'lash fingerprint olish
```bash
# mijoz backend muhitida:
python -c "from app.licensing import hardware_fingerprint as h; print(h())"
# chiqqan qiymatni --bind-hw ga berasiz -> litsenziya faqat shu serverда ishlaydi
```

> **Muhim:** `LICENSE_PUBKEY` bo'sh qolsa yoki `license.key` bo'lmasa — server DEV
> rejimida (maks 5 agent) ishlayveradi, yiqilmaydi. Sotuvда albatta pubkey o'rnatiб,
> imzolangan litsenziya bering.

### Keyingi (hali qilinmagan)
- **Frontend gauge** — "Litsenziyadan foydalanish N/200" (Datagaze uslubida). `GET /api/v1/license` tayyor.
- **L4 — yopiq yetkazish:** `licensing.py` ni Nuitka/Cython bilan native binary qilish
  (hozir Python manbasi tahrir qilinsa tekshiruvni chetlab o'tish mumkin — buni yopadi).

---

## 7. Ustuvor tavsiya

1. **L1 (offline imzolangan litsenziya + seat limiti)** — bu "har qurilma uchun pul"
   talabini to'g'ridan-to'g'ri hal qiladi va Datagaze'dagi 151/200 gauge'ni beradi.
2. **L4 kod imzolash + yopiq yetkazish** — buzishni jiddiy qiyinlashtiradi.
3. Internet bor mijozlar uchun **L3 heartbeat** — yagona haqiqiy anti-crack nazorati.
4. Har doim **shartnoma** bilan mustahkamlash.

### Hal qiluvchi savol
Mijozlaringizning serverlari **internetga ulanadimi** yoki **air-gap** (yopiq tarmoq)?
Bu javob L3 (onlayn heartbeat) mumkinligini — ya'ni eng kuchli himoya bo'ladimi yoki
faqat offline litsenziyaga tayanamizmi — hal qiladi.
