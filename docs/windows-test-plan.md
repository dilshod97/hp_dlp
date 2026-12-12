# Windows'da to'liq real sinov rejasi (HP DLP agent)

Maqsad: agentni **haqiqiy Windows kompyuterda**, haqiqiy foydalanuvchi harakatlari bilan
sinash. GitHub Actions'dagi avtomatik smoke-test (`.github/workflows/ci.yml`) exe ishga
tushishi, serverga ulanishi, fayl ushlash va hujjat o'qishni tekshiradi, lekin **ekran,
klaviatura, Telegram, USB, printer**ni tekshira olmaydi — ular uchun shu reja.

Ish taqsimoti: **siz** Windows'da harakatlarni bajarasiz, **men** har qadamdan keyin server
API orqali ma'lumot kelganini tekshirib, natijani jadvalga yozaman.

---

## 0. Tayyorgarlik (≈15 daqiqa)

| Kim | Nima |
|---|---|
| Siz | Windows 10/11 kompyuter (yoki Mac'da Parallels/UTM ichida Windows 11). Mac bilan **bitta tarmoqda** |
| Siz | Telegram Desktop o'rnatilgan va kirilgan; Chrome yoki Edge; bitta USB fleshka; printer bo'lmasa "Microsoft Print to PDF" yetadi |
| Men | Backend'ni Mac'da **tarmoqqa ochiq** ishga tushiraman (`--host 0.0.0.0`) va Mac IP manzilini aytaman |
| Men | GitHub Actions'da sinovdan o'tgan exe'ni (`hp-dlp-agent-exe-tested` artifact) yoki MSI'ni beraman |
| Siz | Windows Firewall: Mac'dagi 8030-portga chiqish ruxsat (odatda ochiq) |
| Siz | `config.json` (exe yonida): `server_url = http://<Mac-IP>:8030`, `api_key` — men beraman |

Tekshirish: Windows'da brauzerda `http://<Mac-IP>:8030/health` → `{"status":"ok"}`.

### Mac'dagi Parallels VM bilan (tavsiya etilgan yo'l)
1. Mac'da: `tests/vm/start-test-server.sh`. Server faqat Parallels tarmog'iga (odatda `10.211.55.2`) ochiladi:
   backend `:8050`, VM uchun fayllar `:8051`, panel `http://localhost:5182`. Sirlar `~/.hp-dlp-vmtest/secrets.env` da.
2. Windows VM ichida PowerShell: `iwr http://10.211.55.2:8051/setup.ps1 -UseBasicParsing | iex`.
   Bu CI'da sinovdan o'tgan exe va `config.json`ni `%USERPROFILE%\HP-DLP-Test` ga qo'yib, agentni ishga tushiradi.
3. VM farqlari: Windows 11 **ARM**, exe x64 emulyatsiyada ishlaydi, shuning uchun 4.3 dagi CPU/RAM raqamlari biroz yuqori chiqadi.
   Oddiy exe avtomatik ishga tushmaydi, 1.3 uchun MSI kerak. Printer uchun "Microsoft Print to PDF" yetadi.

---

## 1. O'rnatish va ulanish

| # | Harakat (siz) | Kutilgan natija (men tekshiraman) |
|---|---|---|
| 1.1 | exe'ni ishga tushiring (yoki MSI o'rnating) | Panel → Agentlar: kompyuter nomi, IP, Windows versiyasi, agent versiyasi |
| 1.2 | Vazifalar dispetcherida `hp-dlp-agent.exe` bormi? | Jarayon ishlayapti; `agent.log` da xato yo'q |
| 1.3 | Kompyuterni qayta yoqing | Agent avtomatik qayta ishga tushadi (HKCU Run) |
| 1.4 | Antivirus/SmartScreen ogohlantirdimi? | Yozib olamiz — **kod imzolash sertifikati** kerakligining dalili |

## 2. Kanallar

| # | Harakat | Kutilgan natija |
|---|---|---|
| 2.1 | Bir necha dastur oching (Word, Excel, Chrome), 1–2 daqiqa ishlang | Faol oyna + vaqt; Tahlil → Dasturlar |
| 2.2 | Notepad'da "maxfiy hisobot tayyor" deb yozing, Enter | Klaviatura hodisasi; "maxfiy" → **Maxfiy ma'lumot** |
| 2.3 | **Parol maydoni**: biror saytda login sahifasida parol tering | Parol **YOZILMASLIGI** kerak (yangi himoya, M7) |
| 2.4 | Matnni nusxalang (Ctrl+C): "karta 8600 1234 5678 9012" | Bufer hodisasi + karta aniqlash |
| 2.5 | Explorer'da faylni Ctrl+C | Bufer orqali fayl ushlandi |
| 2.6 | Chrome'da kun.uz, gmail.com oching | Veb-saytlar: to'liq URL, vaqt |
| 2.7 | Manzil satriga `javascript:alert(1)` yozing | Panelda **bosiladigan havola emas**, oddiy matn (XSS himoyasi, H1) |
| 2.8 | Internetdan PDF/DOCX yuklab oling (Downloads) | Ushlangan fayllar; "Qayerdan (URL)"; **hujjat ichi o'qilgan** |
| 2.9 | Skanerlangan PDF (yoki telefonda rasmga olingan hujjat) | **OCR**: ichidagi matn qidiruvda topiladi |
| 2.10 | USB fleshkani ulang, unga docx ko'chiring, uzing | USB ulandi/uzildi + USB'ga ko'chirilgan fayl ushlandi |
| 2.11 | "Microsoft Print to PDF" orqali hujjat chop eting | Printer hodisasi |
| 2.12 | Yangi dastur o'rnating (masalan 7-Zip) | Dastur o'rnatildi hodisasi |
| 2.13 | Skrinshot: oynalarni almashtiring | Skrinshotlar bo'limida rasm, imzolangan havola bilan ochiladi |

## 3. Telegram Desktop (eng muhim — Datagaze bilan solishtirish)

| # | Harakat | Kutilgan natija |
|---|---|---|
| 3.1 | 2–3 ta turli chatni oching, har birida xabarlarni o'qing | Kanallar → Telegram: **chat nomlari**, kiruvchi xabarlar |
| 3.2 | Bir chatga xabar yozing (masalan "maxfiy shartnomani yubordim") | Chiquvchi xabar (o'ng tomonda), "maxfiy" → qizil ramka |
| 3.3 | Chatga docx fayl yuboring (sudrab yoki 📎) | Faylli xabar, yuklab olish tugmasi, hujjat ichi o'qilgan |
| 3.4 | Chatdan kelgan faylni yuklab oling | Qabul qilingan fayl |
| 3.5 | Xodim profili → Telegram tabi | Aynan shu xodimning chatlari |

> Telegram Qt'da chiziladi — UI Automation ba'zi versiyalarda cheklangan. Natija
> "best-effort"; nimasi ko'rinmasa — yozib olamiz va kolektorni shu versiyaga moslaymiz.

## 4. Barqarorlik va himoya

| # | Harakat | Kutilgan natija |
|---|---|---|
| 4.1 | Wi-Fi'ni 2 daqiqaga uzing, ishlashda davom eting, qayta ulang | Navbatdagi hodisalar keyin yetib keladi |
| 4.2 | Agent jarayonini oddiy foydalanuvchi sifatida o'chiring | Hozir **o'chadi** — ma'lum kamchilik (M6: Windows Service kerak). Yozib olamiz |
| 4.3 | 1 soat ishlatish: CPU/RAM | `hp-dlp-agent.exe` < 3% CPU, < 150 MB RAM bo'lishi kerak |

## 5. Natija

Har qadam uchun men: ✅ / ⚠️ / ❌ + dalil (panel skrinshoti yoki API javobi) ni
`docs/windows-test-report.md` ga yozaman. ❌ lar keyingi tuzatishlar ro'yxatiga kiradi.
