# HP DLP — Windows'da to'liq sinov hisoboti (2026-12-12)

**Muhit:** Mac (Apple M4 Max) ichidagi Parallels Desktop. Windows 11 Pro ARM64, build 26100. Agent v0.6.3:
CI bilan bir xil PyInstaller sozlamalari, VM ichida qurilgan, x64 emulyatsiyada ishlaydi.
Server Mac'da, faqat Parallels ichki tarmog'iga ochiq.

**Usul:** foydalanuvchi harakatlari VM ichida avtomatik bajarildi: `prlctl exec --current-user` + UI Automation.
Bular klaviaturada yozish, Edge, Telegram Air'da (faqat **Saved Messages**) xabar va fayl yuborish, fayllar,
registr, printer, firewall va jarayonni o'ldirish. Har ssenariy natijasi **bazaning o'zidan** tekshirildi.
Qayta ishga tushirish:

```bash
tests/vm/start-test-server.sh            # server (Parallels tarmog'ida)
tests/vm/run_scenarios.sh                # VM'da 15 ssenariy
python3 tests/vm/verify_db.py            # bazadan PASS/FAIL
```

## Yakuniy natija

**32/32 PASS.** Toza baza, noldan to'liq o'tkazilgan (10:09–10:17 UTC). S15 qayta o'tkazildi: birinchi urinishda aynan shu paytda paneldan qo'lda "test" bloklashi qilingan edi (bloklangan ekranda yozilgan matn — to'g'ri ravishda — hech qayerga o'tmadi). Avtomatikaning xavfsizlik to'xtatishlari: 0.

| # | Tekshiruv | Natija |
|---|---|---|
| S1 | Klaviatura (Notepad) + 'maxfiy' -> crit | ✅ PASS |
| S2 | Bufer + karta raqami -> crit, maskalangan | ✅ PASS |
| S3 | Veb-sayt: to'liq URL + vaqt (example.com, kun.uz) | ✅ PASS |
| S4 | Parol va SMS-kod maydoni YOZILMAYDI, oddiy maydon yoziladi | ✅ PASS |
| S5a | Downloads'ga yuklangan docx: ushlandi, matni o'qildi, crit | ✅ PASS |
| S5b | Documents'dagi xlsx: ushlandi, matni o'qildi, crit | ✅ PASS |
| S5c | Fayl harakati: yaratildi + ko'chirildi(nomi) + o'chirildi | ✅ PASS |
| S6 | Telegram matn: har xabar 1 marta, chiquvchi, crit, to'g'ri chat | ✅ PASS |
| S7 | Telegram fayl: xabar + faylning o'zi (yuborilgan, matni o'qilgan, crit) | ✅ PASS |
| S8 | Yangi dastur o'rnatildi hodisasi | ✅ PASS |
| S9 | Printer qo'shildi + olib tashlandi | ✅ PASS |
| S10 | Skrinshotlar olinmoqda | ✅ PASS |
| S11 | Jonli kuzatuv seansi audit'da | ✅ PASS |
| S12 | Server o'chiqligida yozilgan hodisa keyin yetib keldi | ✅ PASS |
| S13 | Klaviatura: Notepad va Telegram'da yozilgan matn alohida, to'g'ri oynaga bog'langan | ✅ PASS |
| S14 | Agent o'ldirilsa: avtomatik qayta ishga tushadi + 'to'xtatilgan edi' ogohlantirishi | ✅ PASS |
| S15 | Kompyuter yangi xodimga o'tdi: yangi yozuv yangi xodimda, eskisi eski xodimda | ✅ PASS |
| S16 | Ekran bloklandi (agent tasdiqladi) va bir martalik kod bilan ochildi | ✅ PASS |
| S17 | Tarmoqdan ajratish: internet yopiq, DLP serveri ochiq, hodisalar keladi; ochilgach tiklandi | ✅ PASS |
| S18 | Dastur ishga tushirildi va yopildi (ishlagan vaqti bilan) | ✅ PASS |
| S19 | Chop etilgan hujjat: nomi, printer, sahifalar, egasi; xodimga biriktirilgan | ✅ PASS |
| S20 | Oflayn + agent o'ldirilgan: matn va fayl (ichi o'qilgan) diskdagi navbatdan yetib keldi | ✅ PASS |
| Q1 | Telegram: takroriy xabar yo'q, chat nomi bo'sh emas | ✅ PASS |
| Q2 | Kelajak sanali hodisa yo'q | ✅ PASS |
| Q3 | Telegram sinov yozuvlari boshqa chatga yozilmagan | ✅ PASS |
| Q4 | Klaviatura matni bo'laklanmagan (1–2 belgili yozuv yo'q) | ✅ PASS |
| Q5 | Barcha hodisa va fayllar xodimga biriktirilgan | ✅ PASS |
| Q6 | Bloklash oynasiga kiritilgan kod klaviaturadan yozilmagan | ✅ PASS |
| Q7 | Bloklash paytida tugmalar orqadagi dasturga o'tmagan (kod hech qayerga yozilmagan) | ✅ PASS |
| Q8 | Agent navbatidan hech bir yozuv yo'qolmagan | ✅ PASS |
| Q9 | Bir xil ma'lumot qayta saqlanmagan (fayl harakati, fayl nusxasi, surat, bufer) | ✅ PASS |
| Q10 | Oflayn paytdagi surat/fayl olingan vaqti bilan (qabul vaqti emas) | ✅ PASS |

## Sinov davomida topilib tuzatilgan xatolar

| # | Xato | Qanday topildi | Tuzatish |
|---|---|---|---|
| 1 | Telegram'da interfeys yozuvlari ("BLOCK USER", "Red Heart", "41.4 KB") xabar sifatida yozilardi; chatlar ro'yxati ochiq chatga tegishli deb yozilardi; xabarlar 3–4 marta takrorlanardi; kiruvchi/chiquvchi ajratilmasdi | Foydalanuvchi + baza tahlili | Telegram Air (Web A) uchun **tuzilmali parser** (`agent/collectors/tg_weba.py`): xabar ID, yo'nalish, yuboruvchi, fayl, vaqt. Takrorlanmaslik kalitlari diskda saqlanadi |
| 2 | Chat almashayotganda (animatsiya) eski chat xabarlari yangi chat nomi bilan yozildi: fayl boshqa (begona) kanalga tushdi | Foydalanuvchi skrinshoti | Xabar faqat **ketma-ket ikki skanerda bir xil chatda** ko'rinsa yoziladi. Regress-test bor |
| 3 | Telegram orqali **yuborilgan fayl** umuman ushlanmasdi | Foydalanuvchi | Chiquvchi fayl xabaridan fayl diskdan topilib yuboriladi (`telegram_out`), ichi o'qiladi va DLP tekshiruvidan o'tadi |
| 4 | Fayl xabarining vaqti noto'g'ri edi (kun 00:00), shu sabab "yangi fayl" deb hisoblanmadi | Baza tekshiruvi | Fayl/rasm xabaridagi vaqt o'qiladi. Topilmasa — oldingi xabar vaqti olinadi |
| 5 | Mac/VM umumiy buferidagi matn "Noma'lum chat" bo'lib Telegram'ga yozildi | Foydalanuvchi skrinshoti | Bufer hodisasi chat xabari hisoblanmaydi |
| 6 | **Fayl harakatlari: 0 ta** | Baza tekshiruvi | Papkalar yo'naltirilgan (OneDrive / tarmoq profili / VM). Endi papkalarning haqiqiy manzili (`SHGetKnownFolderPath`) kuzatiladi. Nom o'zgartirish ("o'chirildi + yaratildi") "ko'chirildi" deb birlashtiriladi |
| 7 | Word → Telegram tez almashganda Word matni Telegram'ga yozilardi | Foydalanuvchi talabi, S13 (eski agentda FAIL tasdiqlandi) | Har tugma o'sha paytdagi oyna/chatga bog'lanadi |
| 8 | Windows 11 Notepad'da matn harfma-harf bo'linib yozildi (sarlavha har harfda o'zgaradi) | Q4 tekshiruvi | Oddiy dasturlarda bo'lak kaliti — oyna. Sarlavha faqat messenjerlarda hisobga olinadi |
| 9 | Telegram'ga kirishdagi telefon raqami va SMS kod klaviaturadan yozildi | Baza tahlili | Kirish-kod/OTP/2FA/PIN/telefon maydonlari yozilmaydi (S4 bilan tasdiqlandi) |
| 10 | Edge'da `http://` sayt `https://` deb yozilardi | Baza tekshiruvi | Sxema to'qib chiqarilmaydi |
| 11 | Edge'da URL umuman olinmasdi (manzil satri chuqurroqda) | Baza tekshiruvi | Qidiruv chuqurligi 6 → 12 |
| 12 | OS "Windows 10" deb ko'rsatilardi | Panel | Build raqami bo'yicha: "Windows 11 (build 26100)" |
| 13 | Xodim ishdan ketsa, kompyuterning yangi egasi eski tarixni "meros" olardi | Foydalanuvchi talabi | **Xodim ≠ qurilma**: har yozuv kelgan paytdagi xodimga muhrlanadi, sanali biriktirish (S15) |
| 15 | Bloklash ekrani ustidan Windows paneli eskizlari chiqib turardi | S16 skrinshoti | Bloklash paytida Windows paneli yashiriladi (Explorer qayta ishga tushsa ham) |
| 16 | Bloklash oynasiga kiritilgan ochish kodi klaviatura kolektori tomonidan yozilardi | Baza tekshiruvi (Q6) | Agentning o'z oynalari yozilmaydi |
| 17 | Guard `guard.json`ni o'qiy olmadi (PowerShell 5 BOM bilan yozadi) | Guard logi | Fayl BOM'siz yoziladi; agent ham BOM'li config'ni o'qiydi |
| 18 | **Bloklash paytida tugmalar orqadagi dasturga o'tardi** — sinov avtomatikasi ochish kodini haqiqiy kontaktga (Telegram) yuborib yubordi | Foydalanuvchi | Bloklash oynasi fokusda bo'lmasa barcha tugmalar to'siladi, fokus qaytariladi (Q7). Avtomatika har yozishdan oldin oyna va chat Saved Messages ekanini tekshiradi |
| 19 | **Bufer fayli ochiq chatga "yuborildi" deb ko'rsatilardi** — nohaq ayblov xavfi | Foydalanuvchi skrinshoti | Chatda faqat tasdiqlangan dalil; terilgan matn va bufer — faqat "Barcha izlar"da, "tasdiqlanmagan" belgisi bilan. Har xabarda dalil manbai |
| 20 | Dastur ochish/yopish, chop etilgan hujjat, qulf/faolsizlik izi yo'q edi | Foydalanuvchi talabi | Jarayonlar va seans kolektorlari, guard chop etish jurnalini o'qiydi (S18, S19). Xodimning "Faoliyat tasmasi" |
| 21 | **Oflayn navbat faqat xotirada edi:** internet yo'q paytda kompyuter o'chirilsa yoki agent o'ldirilsa, yig'ilgan hodisalar yo'qolardi. Fayl va skrinshotlar umuman navbatga tushmasdi. Agent server bo'lmagan holda ishga tushsa, hodisalar yozilmasdi | Foydalanuvchi savoli + kod tahlili | **Diskdagi navbat** (`agent/core/queue.py`): hamma narsa avval diskka yoziladi, server qabul qilgandan keyingina o'chiriladi. Tartib raqami: takror saqlanmaydi; bo'shliq yoki navbat o'chirilsa — ogohlantirish (S20, Q8) |
| 22 | **Bir xil ma'lumot qayta saqlanardi** (bitta hujjat 5 marta, o'zgarmagan ekran, bufer qayta sinxronlanishi); oflayn suratlar qabul vaqti bilan yozilardi | Foydalanuvchi | Fayl mazmuni (SHA-256) bir marta saqlanadi; siyosatdagi oraliq (standart 5 daqiqa) ichida aynan bir xil fayl harakati, bufer, surat qayta saqlanmaydi; Telegram xabari ID bo'yicha bir marta; oyna/sayt vaqti birlashtiriladi; surat va fayl olingan vaqti bilan (Q9, Q10) |
| 14 | Agentni xodim o'chirib qo'ya olardi, iz qolmasdi | S14 | Admin vazifasi agentni ~1 daqiqada qayta yoqadi. Bitta nusxa. "Agent to'xtatilgan edi" ogohlantirishi (S14) |

## Resurs sarfi (x64 emulyatsiyada, ARM VM)
- RAM: ~104 MB (2 jarayon: PyInstaller bootloader + agent).
- CPU: o'rtacha ~1.8% (4 yadro, 60 soniya, emulyatsiya bilan). Haqiqiy x64 kompyuterda kamroq bo'ladi.
- Jonli kuzatuv: ~1 kadr/s, kadr 65–75 KB (1280 px, JPEG 55).

## Avtomatik sinov qila olmaydiganlar (qo'lda)
- **USB fleshka:** Parallels'da fizik fleshkani ulash kerak. Kod S5 dagi fayl ushlash bilan bir xil yo'ldan o'tadi.
- **Chop etilgan hujjat mazmuni:** agentda hali yo'q (takliflar, 5-band).
- **Telegram Desktop (Qt):** sinov Telegram Air'da o'tdi. Qt versiyasi uchun eski best-effort usul qoldi.

## Qo'shimcha testlar (CI)
- Backend: 59 test, jumladan xodim almashinuvi, jonli kuzatuv, Telegram dedup va xavfsizlik.
- Agent mantiqi: 17 test — Telegram parser, chat almashish poygasi, klaviatura bo'laklari, himoya izi, bloklash, faoliyat, diskdagi navbat.
