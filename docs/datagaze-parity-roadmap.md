# Datagaze DLP bilan parity + undan ortiq imkoniyatlar

Bu hujjat — O'zbekistonda litsenziyalangan **Datagaze DLP** tijoriy tizimining
imkoniyatlarini (ikki skrinshotdan dekodlangan) HP DLP bilan taqqoslab, teng
kelish (parity) va undan ortiq bo'lish uchun bosqichli reja.

> Maqsad: davlat tashkiloti uchun sertifikatlanadigan, Datagaze darajasidagi
> (va bir qancha joyda undan kuchliroq) DLP mahsulot.

---

## 1. Qisqa xulosa — hozir qayerdamiz

HP DLP **yadro** (agent ↔ server ↔ panel, ushlash kanallari, DLP skanlash, OCR,
rollar, auto-update) jihatidan allaqachon ishlaydi. Datagaze'dan asosiy farq —
**mahsulot qatlami**: guruhlarga asoslangan siyosat, qoida dvigateli, hodisani
**baholash jarayoni** (triage), boy **hisobotlar**, **eksport**, **global qidiruv**
va **real bloklash** (enforcement). Yadro bor; ustki "SOC mahsuloti" qatlami yetishmaydi.

Taxminiy qamrov: **Datagaze ko'rinadigan imkoniyatlarining ~45%** bor, ~55% —
qisman yoki yo'q. Quyida aniq ro'yxat.

---

## 2. Datagaze imkoniyatlari (skrinshotlardan)

### 2.1 Tizim monitoringi (bosh sahifa)
- **Server holati** gauge'lari: protsessor %, xotira (GB), disk (GB), **litsenziya** (151/200)
- **Jami kompyuterlar**: Nazoratda / Nazoratda emas (donut)
- **Jami xodimlar**: Onlayn / Oflayn (real-time presence)
- **Muhimlik darajasi bo'yicha hodisalar** (severity breakdown)
- **Toifalar bo'yicha hodisalar** (category breakdown)

### 2.2 Inventarizatsiya
- **Nazoratdagi xodimlar** — xodimlar reyestri
- **Nazoratdagi kompyuterlar** — kompyuterlar reyestri, holati

### 2.3 Xavfsizlik siyosati (guruhlar + qoidalar modeli)
- **Xavfsizlik qoidalari** — shart→amal qoida dvigateli
- **Xodimlar guruhlari** — qayta ishlatiladigan guruhlar
- **Dasturlar guruhlari** — ilovalar ro'yxatlari
- **Veb saytlar guruhlari** — domen ro'yxatlari
- **USB qurilmalar guruhlari** — qurilma oq/qora ro'yxati
- **Kalit so'zlar guruhlari** — lug'atlar
- **Andozali qidiruv** — tayyor andoza (passport, karta, STIR...) kutubxonasi

### 2.4 Hodisalar
- **Aniqlangan hodisalar** (5659) — sana, xodim, **Baholanganligi** (baholangan/baholanmagan),
  kompyuter, **Hujjat turi** (masalan "Shaxsiy ma'lumotlar"), **Tarkibi** (ushlangan hujjat)
- Panel: **Jadval ko'rinishi**, **Amal** (ommaviy), **Filtrlar**, **Eksport**, sana oralig'i, qidiruv
- Sahifalash: 100/sahifa, 2016 yozuv → 21 sahifa
- **Andozali qidiruv natijalari** — andoza bo'yicha topilmalar

### 2.5 Tizim hisobotlari
- **Ekspress hisobotlar** — tez shablon hisobotlar
- **Xavf bo'yicha hisobotlar** — risk reports
- **Samaradorlik hisobotlari** — xodim produktivligi
- **Xodimlar hisobotlari** — har xodim kesimi
- **Hodisalar** / **TOP-hisobotlar** — reytinglar

### 2.6 Boshqa
- **Global qidiruv** — barcha ma'lumot bo'yicha
- **Hisoblar** — foydalanuvchi/rol boshqaruvi
- **Markaziy server** tanlash — ko'p serverli / markazlashgan arxitektura

---

## 3. Parity jadvali (Datagaze ↔ HP DLP)

Holat: ✅ bor · 🟡 qisman · ❌ yo'q

| # | Datagaze imkoniyati | HP DLP holati | Izoh / ish |
|---|---|---|---|
| 1 | Monitoring dashboard | 🟡 | KPI bor; **server holati (CPU/RAM/disk)** va **litsenziya** yo'q |
| 2 | Xodim onlayn/oflayn | 🟡 | `last_seen` bor; "onlayn" ko'rsatkichini aniq ajratish kerak |
| 3 | Kompyuterlar reyestri | ✅ | `Agent` jadvali |
| 4 | Xodimlar reyestri | 🟡 | agent=kompyuter; **xodim** alohida obyekt emas (1 xodim ↔ N kompyuter) |
| 5 | **Qoida dvigateli** | ❌ | Hozir bitta flat `Policy`; shart→amal qoidalari yo'q |
| 6 | **Xodimlar guruhlari** | ❌ | Guruh modeli yo'q |
| 7 | **Dasturlar guruhlari** | ❌ | — |
| 8 | **Veb-saytlar guruhlari** | ❌ | — |
| 9 | **USB guruhlari (oq/qora ro'yxat)** | 🟡 | USB hodisasi bor; oq/qora ro'yxat + enforcement yo'q |
| 10 | **Kalit so'zlar guruhlari (lug'at)** | 🟡 | Bitta `keywords` qatori; nomli lug'atlar emas |
| 11 | **Andoza kutubxonasi** | 🟡 | Karta+passport bor; STIR/PINFL/IBAN... yo'q, saqlanadigan andoza yo'q |
| 12 | Hodisalar ro'yxati + filtr | ✅ | `/events`, filtrlar, sahifalash |
| 13 | **Hodisani baholash (triage)** | ❌ | "Baholanganligi" / status / mas'ul / izoh yo'q |
| 14 | **Hujjat turi tasnifi** | ❌ | Auto-kategoriya ("Shaxsiy ma'lumotlar"...) yo'q |
| 15 | **Ommaviy amallar** (Amal) | ❌ | Tanlab bir nechta hodisaga amal yo'q |
| 16 | **Eksport (Excel/PDF/CSV)** | ❌ | Hech qayerda eksport yo'q |
| 17 | **Hisobotlar to'plami** | ❌ | 5 tur hisobot — hech biri yo'q |
| 18 | **Global qidiruv** | 🟡 | Ro'yxatlarda qidiruv bor; yagona global qidiruv yo'q |
| 19 | Rollar / hisoblar | ✅ | superadmin/admin/operator/auditor |
| 20 | **Ko'p serverli (markaziy server)** | ❌ | Bitta server |
| 21 | Audit jurnali | ✅ | `AuditLog` (Datagaze'da ko'rinmaydi, bizda bor — ortiqcha) |
| 22 | Auto-update agent | ✅ | SHA256 bilan (Datagaze'da ko'rinmaydi) |

**Kanallar bo'yicha** (Datagaze menyusida yashirin, lekin DLP uchun asosiy):

| Kanal | Datagaze (odatiy) | HP DLP |
|---|---|---|
| Faol oyna / vaqt | ✅ | ✅ |
| Klaviatura | ✅ | ✅ |
| Skrinshot | ✅ | ✅ |
| USB fayl | ✅ | ✅ (ushlash) / ❌ (blok) |
| Printer | ✅ | 🟡 (hodisa; mazmun yo'q) |
| Clipboard | ✅ | ✅ |
| Fayl monitoringi | ✅ | ✅ |
| Veb (URL) | ✅ | ✅ (URL) / ❌ (mazmun, upload) |
| E-mail | ✅ | 🟡 (webmail URL orqali) |
| Messenjer (Telegram) | ✅ | 🟡 (best-effort UIAutomation) |
| Bulut (Drive/OneDrive) | ✅ | ❌ |
| Chop etish mazmuni | ✅ | ❌ |

---

## 4. "Undan ortiq" — Datagaze'da bo'lmagan / zaif bo'lgan imkoniyatlar

Bular sizni raqobatda ustun qiladi (zamonaviy DLP + UEBA yo'nalishi):

1. **Real-time enforcement + izoh so'rash** — USB yozuvni, yuklashni, paste'ni,
   chop etishni **bloklash**; foydalanuvchidan sabab so'rab, ruxsat/rad qilish (justification).
2. **Raqamli barmoq izi (fingerprinting)** — maxfiy hujjatning aniq va **qisman**
   (tahrirlangan/nomi o'zgargan) nusxasini aniqlash. Kalit so'zdan kuchliroq.
3. **Data-at-rest discovery** — fayl-serverlar va endpointlarni skanerlab, **qayerda**
   maxfiy ma'lumot "yotganini" topish (crawler).
4. **UEBA / risk skoring** — har xodimga **risk ball**, anomaliya aniqlash (odatdan
   ortiq eksfiltratsiya, ish vaqtidan tashqari, ommaviy nusxa) — ML asosida.
5. **Aloqa grafi (link analysis)** — kim-kim bilan, ma'lumot oqimi xaritasi.
6. **SIEM/SOAR integ.** — syslog/webhook orqali ArcSight/Splunk/Wazuh'ga uzatish.
7. **Shifrlash at-rest** — ushlangan media va maxfiy maydonlar shifrlanadi.
8. **Browser kengaytmasi** — webmail **matni**, upload mazmuni, bulutga yuklashni to'liq ko'rish.
9. **Policy simulation (monitor-only)** — qoidani bloklamasdan "agar yoqilsa nima bo'lardi" rejimida sinash.
10. **Rejali hisobot + rahbarga digest** — har kuni/hafta e-mail/Telegram orqali avtomatik.
11. **e-Discovery / legal hold** — ish (case) bo'yicha dalillarni zanjir bilan eksport.
12. **O'zbekiston detektorlari** — STIR (9 raqam), PINFL/JSHSHIR (14 raqam), IBAN (UZ),
    mahalliy pasport, "Shaxsiy ma'lumotlar to'g'risida"gi qonun toifalari.
13. **Ekran suv belgisi + sessiya yozuvi** (hodisa paytida) — huquqiy dalil.
14. **Agent tamper-protection + Windows Service + imzolangan yangilanish** (xavfsizlik sharti).
15. **Shaffoflik portali** — xodim o'zi haqida yig'ilgan ma'lumotni ko'radi (huquqiy rozilik).

---

## 5. Bosqichli reja (ustuvorlik bilan)

### Bosqich A — Mahsulot qatlami (Datagaze parity yadrosi) · ~3-5 hafta
Eng ko'p "ko'rinadigan" farqni yopadi.

- **A1. Ma'lumot modeli: Xodim ↔ Kompyuter ajratish.** `Employee` obyekti, 1↔N agent.
- **A2. Guruhlar modeli.** `Group(kind, name)` + a'zolar: xodim/ilova/sayt/USB/kalit so'z.
- **A3. Qoida dvigateli.** `Rule`: shartlar (kanal + guruh + andoza/kalit so'z + shiddat)
  → amal (log / ogohlantirish / **blok**). Ingest shu qoidalarni qo'llaydi.
- **A4. Hodisani baholash (triage).** `status` (yangi/baholanmagan/baholangan/yopilgan),
  mas'ul, izoh, qaror; "Amal" ommaviy tugmasi.
- **A5. Hujjat turi tasnifi.** Andoza/qoida natijasidan avtomatik kategoriya.
- **A6. Eksport.** Hodisa/hisobot → **Excel (xlsx)** va **PDF**.
- **A7. Monitoring dashboard to'ldirish.** Server holati (CPU/RAM/disk — `psutil`),
  litsenziya, severity/category breakdown, onlayn/oflayn.

### Bosqich B — Hisobotlar + global qidiruv · ~2-3 hafta
- **B1. Hisobot dvigateli:** Ekspress, Xavf, Samaradorlik, Xodimlar, TOP.
- **B2. Rejali hisobot** + rahbarga avtomatik yuborish (e-mail/Telegram).
- **B3. Global qidiruv** — barcha hodisa/fayl/aniqlash bo'yicha yagona qidiruv (FTS).
- **B4. Andoza kutubxonasi** — STIR/PINFL/IBAN/UZ passport + saqlanadigan andozalar.

### Bosqich C — Enforcement + kuchli deteksiya ("undan ortiq") · ~4-6 hafta
- **C1. Real bloklash** (USB-yozuv, upload, clipboard, print) + izoh so'rash.
- **C2. Raqamli barmoq izi** (exact + partial match).
- **C3. Browser kengaytmasi** — webmail/upload mazmuni.
- **C4. UEBA / risk skoring** + anomaliya.

### Bosqich D — Korxona darajasi · davomiy
- **D1. Xavfsizlik:** TLS, per-agent kalit, media auth, at-rest shifrlash,
  tamper-protection, Windows Service (xavfsizlik ko'rigidagi topilmalar).
- **D2. Ko'p serverli (markaziy server) arxitektura.**
- **D3. SIEM integ., data-at-rest discovery, e-Discovery.**

---

## 6. Keyingi qadam uchun tavsiya

Datagaze bilan **ko'rinadigan** tenglik eng tez A1→A2→A3→A4 orqali keladi
(xodim/guruh/qoida/baholash) — chunki butun UI shu modelga tayanadi. Shundan
so'ng eksport va hisobotlar (A6, B1). Parallelda xavfsizlik (D1) prod uchun shart.

> Eslatma (huquqiy): bloklash, klaviatura, ekran yozuvi — yozma rozilik va ichki
> siyosat talab qiladi. Ishga tushirishdan oldin HR/yurist bilan kelishilsin.

---

## 7. Yangi ko'rilgan Datagaze imkoniyatlari (2-to'plam skrinshotlar)

### 7.1 Global to'liq-matn qidiruv — ✅ BAJARILDI
Barcha ushlangan matn (klaviatura, clipboard, Telegram, e-mail, veb) va fayllar
bo'yicha yagona qidiruv; topilgan so'z sariq bilan belgilanadi; sana oralig'i filtri.
- Backend: `GET /api/v1/search?q=&from=&to=` ([dashboard.py](../backend/app/routers/dashboard.py))
- Panel: "Global qidiruv" bo'limi ([views.jsx](../frontend/src/views.jsx) `GlobalSearch`)
- Sinovdan o'tdi: "maxfiy" bo'yicha 31459 natija, barcha kanaldan, katta-kichik harfsiz.

### 7.2 Yozishma (messenjer) qayta tiklash — ❌ (keyingi, katta)
Datagaze Telegram yozishmasini **chat ko'rinishida** qayta tiklaydi: kontaktlar ro'yxati,
har kontakt bilan xabarlar, fayl biriktirmalar (nomi+hajmi), vaqt. **Bu skrindan emas** —
tizimli ma'lumotdan (sender, chat, matn, fayl, vaqt). Bizда buning uchun kerak:
- Agent: Telegram'dan **tizimli** ma'lumot yig'ish (hozir faqat xom matn) — sender/chat/fayl ajratilgan.
- Model: `Message(agent_id, platform, chat, sender, direction, text, file_ref, sent_at)`.
- Panel: chat-uslubidagi ko'rinish (kontakt ro'yxati + xabarlar oqimi).

### 7.3 Boy xodim profili (tablar bilan) — ❌ (keyingi)
Har xodim sahifasida tablar: Aniqlangan hodisalar, Ekran nazorati, Tarmoq,
**Ijtimoiy tarmoqlar** (Telegram/WhatsApp/Facebook/Twitter/Instagram/Discord/Slack/
MS Teams/VK — har biri alohida), Fayl serverlari, Fayl tizimi, USB.
- Xodim obyekti kerak (A1 — xodim≠kompyuter), har kanal bo'yicha filtrlangan ko'rinish.

### 7.4 Ijtimoiy tarmoq kontaktlari — ❌ (keyingi)
Har platforma bo'yicha xodim **kim bilan** aloqa qilgani: ism, telefon, username.
- Agent kontakt ro'yxatini yig'adi; `Contact(agent_id, platform, name, phone, username)`.

### 7.5 Hujjat turi tasnifi + guruhlash — ❌ (A5 bilan birga)
Har hodisaga avtomatik toifa: "Shaxsiy ma'lumotlar", "Maxfiy ma'lumotlar".
Guruh ustuni (Default). Bu — Bosqich A5 (tasnif) va A2 (guruhlar) bilan keladi.

> Keyingi ustuvorlik: 7.3 (xodim profili) uchun avval A1 (xodim≠kompyuter) kerak;
> 7.2 (yozishma qayta tiklash) eng ko'p "wow" beradi, lekin agent tomoni ish talab qiladi.
