# HP DLP — xavfsizlik auditi va tuzatishlar (2026-12-11)

Mustaqil kod auditi (OWASP ASVS L2 + "axborot xavfsizligi mahsuloti" sertifikatlash
laboratoriyasi uslubida) o'tkazildi. Topilmalar va ularning holati quyida.
Har bir tuzatilgan band **avtomatik test** bilan tasdiqlangan: `backend/tests/` (46 test)
va `tests/smoke/check.py` (haqiqiy exe bilan, GitHub Actions — `.github/workflows/ci.yml`).

Holat: ✅ tuzatildi · 🟡 qisman · ❌ ochiq (ko'pincha infratuzilma talab qiladi)

## Topilmalar

| ID | Daraja | Muammo | Holat | Nima qilindi / nima qoldi |
|---|---|---|---|---|
| C1 | Kritik | Standart sirlar (`admin123`, `dev-secret`) bilan ishlash → har kim superadmin tokeni yasay olardi | ✅ | `HP_ENV=production` da standart/zaif `SECRET_KEY`, `AGENT_API_KEY`, `ADMIN_PASSWORD` bilan server **ishga tushmaydi**. Dev'da ogohlantirish |
| C2 | Kritik | Yangilanish kanali imzosiz → barcha kompyuterlarda kod ishga tushirish | ✅ kod / ❌ infra | Relizlar vendorning Ed25519 kaliti bilan oflayn imzolanadi (`tools/license_mint.py sign-release`). Agent imzoni **o'ziga joylangan** kalit bilan tekshiradi. Kalit joylanmagan bo'lsa — avtomatik yangilanish o'chiq. Begona URL rad etiladi. **Qoldi:** kalitni build'ga joylash, Authenticode sertifikati |
| C3 | Kritik | TLS yo'q — tarmoqda klaviatura matni, skrinshot, tokenlar ochiq | ❌ | Infratuzilma: ichki CA, nginx'da HTTPS + HSTS (konfiguratsiyada tayyor izoh), agentda CA pinning |
| H1 | Yuqori | `javascript:` URL orqali XSS → admin tokeni o'g'irlanishi | ✅ / 🟡 | Faqat http/https havola bosiladi (`safeHref`), qat'iy **CSP** (nginx). **Qoldi:** tokenni HttpOnly cookie'ga ko'chirish |
| H2 | Yuqori | `/media` token'siz ochiq + HTML fayl XSS | ✅ | Ochiq mount olib tashlandi. Faqat 10 daqiqalik **HMAC-imzolangan** havola. Rasm bo'lmagan fayllar `attachment` + `nosniff` + sandbox CSP |
| H3 | Yuqori | Bitta umumiy agent kaliti → soxta agent/dalil | 🟡 | Kalit doimiy vaqtda taqqoslanadi, kelajak sanalari server vaqtiga tushiriladi, kirish ma'lumoti uzunligi chegaralangan. **Qoldi:** har agentga alohida kalit/sertifikat (ro'yxatga olish + admin tasdig'i) |
| H4 | Yuqori | Har qanday rol hamma shaxsiy ma'lumotni o'qiydi | ✅ / 🟡 | Ruxsat matritsasi: **auditor** shaxsiy matn, skrinshot va fayllarni ko'rmaydi (faqat audit + umumiy statistika); operator audit va siyosatni ko'rmaydi. **Qoldi:** operatorni bo'lim/xodimlar bilan cheklash |
| H5 | Yuqori | Hajm chegarasi yo'q, PDF/OCR orqali DoS, zaif kutubxonalar | ✅ / 🟡 | Yuklama 50 MB (reliz 300 MB), OCR vaqt chegarasi 40 s, rasm/PDF sahifasi o'lchami cheklangan, zip ichidagi XML 30 MB. Kutubxonalar yangilandi. **Qoldi:** matn chiqarishni alohida izolyatsiyalangan jarayonda bajarish |
| M1 | O'rta | Token bekor qilinmaydi | ✅ | Har so'rovda foydalanuvchi DB'dan tekshiriladi: o'chirish yoki rol o'zgarishi darhol ta'sir qiladi, parol almashsa eski tokenlar bekor. Muddat 8 soat |
| M2 | O'rta | Brute-force, login nomini aniqlash, zaif parollar | ✅ | 15 daqiqada 5 xato → 429. Xato urinishlar IP bilan audit'ga yoziladi. Foydalanuvchi bo'lmasa ham bir xil vaqt. Parol ≥10 belgi + harf + raqam. PBKDF2 600k (eski xeshlar login paytida yangilanadi) |
| M3 | O'rta | Saqlash muddati orqali hamma dalilni o'chirish | ✅ | 7–3650 kun oralig'i (API va tozalash) |
| M4 | O'rta | Audit to'liq emas | 🟡 | IP, xato login, fayl ko'rish/yuklab olish, hodisa ko'rish, qidiruv, chat ko'rish yoziladi; panelda IP ustuni. **Qoldi:** zanjirli xesh/WORM, SIEM (syslog) |
| M5 | O'rta | Saqlangan ma'lumot shifrlanmagan | ❌ | Infratuzilma: disk/volume shifrlash (LUKS/BitLocker), keyin KMS bilan konvert shifrlash |
| M6 | O'rta | Xodim agentni o'chira oladi | 🟡 | **1-bosqich (2026-12-12, Windows'da sinalgan):** admin o'rnatadigan rejalashtirilgan vazifa (`agent/packaging/protect.ps1`) agentni ~1 daqiqada qayta yoqadi; bitta nusxa (mutex); o'ldirilsa serverga "Agent kutilmaganda to'xtatilgan edi" (warn) — reboot'dan ajratiladi. **Qoldi:** SYSTEM xizmati, Program Files + ACL, o'chirish paroli |
| M7 | O'rta | Klaviatura parollarni ham yozadi | ✅ | Parol maydonlari (UIA `IsPassword`) va kirish-kod maydonlari (SMS/OTP, 2FA, PIN, Telegram'ga kirish telefoni) yozilmaydi. **Windows'da avtomatik sinov bilan tasdiqlangan** (`tests/vm/`, S4) |
| M8 | O'rta | CI logida agent kaliti chiqadi | ✅ | `Get-Content config.json` olib tashlandi. **Qoldi:** kalitni MSI ichida emas, o'rnatishda berish |
| L1 | Past | `/docs`, `/openapi.json` ochiq | ✅ | production'da o'chiq |
| L2 | Past | Xavfsizlik headerlari yo'q, konteyner root | ✅ | CSP, X-Frame-Options, nosniff, Referrer-Policy, `server_tokens off`; backend konteyneri root bo'lmagan foydalanuvchida |
| L3 | Past | Litsenziya ochiq kalitini env bilan almashtirish | ✅ / 🟡 | Kodga joylangan kalit doim ustun. **Qoldi:** obfuskatsiya/kompilyatsiya (Nuitka) |
| L4 | Past | Mayda kamchiliklar | ✅ | Doimiy vaqtli taqqoslash, ichki xato matni ko'rsatilmaydi, reliz versiyasi tekshiriladi, `.agent_uid` git'dan olindi |

### Kutubxonalar (yangilandi)
fastapi 0.115.5 → **0.122.1** (starlette 0.41.3 → **0.50.0**, Range-header DoS tuzatilgan),
python-multipart 0.0.17 → **0.0.34**, pypdf 5.1.0 → **7.3.1**, requests 2.32.3 → **2.34.2**.
CI'da har push'da `pip-audit` va `npm audit` ishlaydi.

## Sertifikatlash laboratoriyasi so'rashi mumkin bo'lgan narsalar (kod emas)

> Rasmiy talablar ro'yxatini sertifikatlash organidan (O'zbekiston Kiberxavfsizlik markazi)
> olish va tasdiqlash kerak. Quyidagilar — bunday laboratoriyalar odatda so'raydigan narsalar.

- [ ] Xavfsizlik maqsadi (security target), tahdid modeli, ma'lumot oqimi diagrammasi
- [ ] Rollar va ruxsatlar matritsasi (kodda bor — hujjatlashtirish kerak)
- [ ] Administrator va foydalanuvchi qo'llanmasi, xavfsiz sozlash qo'llanmasi (hardening)
- [ ] Shaxsiy ma'lumotlar qonuniga muvofiqlik: xodimlarni xabardor qilish/rozilik, saqlash muddati, ma'lumotlarni mahalliy saqlash
- [ ] Kriptografiya tavsifi: algoritmlar (Ed25519, HMAC-SHA256, PBKDF2), kalitlar hayot sikli; milliy standartlar talab qilinadimi — aniqlash
- [ ] Audit hodisalari katalogi, loglarni saqlash va eksport, vaqt sinxronizatsiyasi (NTP)
- [ ] SBOM, zaifliklarni boshqarish jarayoni, kutubxonalar skanlash hisobotlari (CI'da bor)
- [ ] Xavfsiz ishlab chiqish dalillari: kod ko'rigi, avtomatik testlar (bor), SAST/DAST natijalari
- [ ] Yangilanish va uning butunligini tekshirish tartibi, orqaga qaytarish rejasi
- [ ] Zaxira nusxa, tiklash, hodisalarga javob berish tartibi
- [ ] Pentesterlar uchun sinov muhiti va test hisoblari

## Windows'da to'liq sinov (2026-12-12)
Parallels Windows 11 VM'da haqiqiy foydalanuvchi harakatlari avtomatlashtirilib, natija **bazadan** tekshiriladi:
`tests/vm/run_scenarios.sh` + `tests/vm/verify_db.py`. Hisobot: `docs/windows-test-report.md`.

## Keyingi ustuvor ishlar
1. **TLS (C3)** + agentda CA pinning — eng muhim qolgan kritik band.
2. **Har agentga alohida kalit (H3)** — ro'yxatga olish va admin tasdig'i.
3. **Windows Service + o'chirishdan himoya (M6)** — ertangi Windows sinovidan keyin.
4. Reliz kalitini build'ga joylash + **Authenticode kod imzolash sertifikati** (C2 infra).
5. Disk shifrlash (M5), audit loglarini SIEM'ga uzatish (M4).
