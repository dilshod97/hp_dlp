# HP DLP — tashkilotni to'liq nazorat qilish uchun takliflar (2026-12-12)

Bu ro'yxat 2026-12-12 dagi Windows sinovida ko'rilgan narsalarga va Datagaze bilan solishtirishga asoslangan.
Holat belgilari: ✅ bugun qilindi · 🔜 tavsiya etiladi (ustuvorlik tartibida).

## Bugun qilinganlar (sinovdan o'tgan)

| Nima | Nega muhim |
|---|---|
| ✅ **Xodim ≠ kompyuter.** Har yozuv kelgan paytdagi xodimga muhrlanadi. Kompyuterni boshqa xodimga o'tkazish faqat yangi yozuvlarga ta'sir qiladi. Yangi Windows akkaunti avtomatik alohida xodim bo'ladi | Xodim ishdan ketsa, uning ishlari yangi xodim zimmasiga tushmaydi. Dalil o'zgarmaydi |
| ✅ **Telegram (Telegram Air / Web A) tuzilmali o'qish:** xabar ID, kiruvchi/chiquvchi, yuboruvchi, fayl, vaqt. Takrorlar yo'q. Chat almashganda xabar noto'g'ri chatga yozilmaydi | Ilgari interfeys "shovqini", takrorlar va noto'g'ri chatlar bor edi |
| ✅ **Telegram'da yuborilgan faylning o'zi** ushlanadi, ichi o'qiladi va DLP tekshiruvidan o'tadi | Ilgari faqat yuklab olingan fayllar ushlanardi |
| ✅ **Klaviatura matni oyna/chat bo'yicha ajratiladi** (Word / Telegram chati) | Ilgari tez almashganda matn boshqa oynaga yozilardi |
| ✅ **Parol, SMS-kod, 2FA, PIN maydonlari yozilmaydi** | Xodim akkauntlari xavfsizligi, qonunchilik |
| ✅ **Jonli kuzatuv** (ekran ~1 kadr/s, saqlanmaydi, audit'ga yoziladi) | Datagaze'dagi "Kuzatuv" |
| ✅ **O'chirishdan himoya (1-bosqich):** admin vazifasi agentni ~1 daqiqada qayta yoqadi. Bitta nusxa. "Agent to'xtatilgan edi" ogohlantirishi | Xodim agentni o'chirib qo'ya olmaydi, urinish iz qoldiradi |
| ✅ **Masofadan bloklash (admin paneldan):** **ekranni bloklash** (to'liq ekran, Win/Alt+Tab/Alt+F4 to'siladi, qayta yuklashdan keyin ham saqlanadi) va **tarmoqdan ajratish** (SYSTEM yordamchi Windows Firewall orqali: internet, Telegram, pochta yopiladi, faqat DLP serveri ochiq). Ochish — paneldan yoki bir martalik 8 raqamli kod bilan (oflayn). Sabab majburiy, hammasi auditda | Intsident paytida ma'lumot chiqib ketishini darhol to'xtatish |
| ✅ **Iz yo'qolmaydi (diskdagi navbat):** internet/server yo'q, agent o'ldirilgan, kompyuter qayta yoqilgan bo'lsa ham hodisa, fayl va skrinshotlar diskda saqlanib, ulanishda yuboriladi; navbat o'chirilsa yoki yozuv yo'qolsa — serverda ogohlantirish | Ma'lumot chiqarishning keng tarqalgan usuli: "internetni uzib, ko'chirib, kompyuterni o'chirish" |
| ✅ **Faoliyat tasmasi** (xodimning barcha izlari bitta vaqt chizig'ida), dastur ochish/yopish, chop etilgan hujjatlar, qulf/faolsizlik | "Xodim nima qilsa — izi bo'lsin" |
| ✅ **Yo'naltirilgan papkalar** (OneDrive, tarmoq profili, VM): Desktop/Documents/Downloads haqiqiy manzili kuzatiladi | Ilgari bunday kompyuterlarda fayl harakati umuman ko'rinmasdi |

## Keyingi qadamlar — ustuvorlik bo'yicha

### 1. 🔜 Active Directory / LDAP bilan sinxronlash (identifikatsiya)
- Xodimlar, bo'limlar va lavozimlar AD'dan avtomatik olinadi. Windows akkaunti (`DOMEN\login`) xodimga to'g'ridan-to'g'ri bog'lanadi.
- AD'da akkaunt o'chirilsa, xodim avtomatik "ishdan ketgan" bo'ladi.
- Natija: xodim almashinuvi qo'lda emas, kadrlar tizimi bo'yicha. Operatorlarni bo'lim bilan cheklash ham shundan kelib chiqadi.

### 2. 🔜 Real vaqt ogohlantirishlari + intsidentlar bilan ishlash
- **Ogohlantirish:** crit hodisa bo'lganda xavfsizlik xodimiga Telegram bot yoki e-mail orqali darhol xabar boradi. Masalan: maxfiy hujjat USB'ga ko'chirildi, Telegram'da karta raqami yuborildi.
- **Intsident:** "yangi → ko'rib chiqilmoqda → hal qilindi" bosqichlari, mas'ul xodim, izohlar.
- **Dalil to'plami:** PDF yoki ZIP eksport (hodisalar, skrinshotlar, fayllar) xesh bilan. Kadrlar bo'limi va sud uchun.

### 3. 🔜 USB va qurilmalarni boshqarish (bloklash)
- Hozir faqat **kuzatiladi**: ulandi, nima ko'chirildi.
- Taklif: siyosat bo'yicha USB xotirani **bloklash** yoki **faqat o'qish**. Ruxsat etilgan fleshkalar seriya raqami bo'yicha oq ro'yxatda.

### 4. 🔜 Brauzer kengaytmasi (Chrome / Edge)
- To'liq URL (sxema bilan), saytga **yuklangan fayllar** (webmail biriktirmasi, Google Drive, ChatGPT), forma yuborish. Fon oynalari ham.
- UI Automation'dagi cheklovlar yo'qoladi. Bugun ko'rildi: Edge `http://` sxemasini yashiradi, fondagi oyna sezilmaydi.

### 5. 🔜 Chop etishni kuzatish
- Hujjat nomi, sahifalar soni, printer, foydalanuvchi va iloji bo'lsa mazmun (spooler).
- Hozir faqat printer qo'shilgani yoki olib tashlangani ko'rinadi. Datagaze'da bu bor.

### 6. 🔜 O'chirishdan to'liq himoya (2-bosqich, M6)
- SYSTEM xizmati + har foydalanuvchi sessiyasida yordamchi. Dastur `Program Files` ichida, ACL bilan himoyalangan.
- O'chirish uchun parol so'raladi. Agent o'chirilsa yoki uzoq vaqt jim tursa, serverda ogohlantirish chiqadi.

### 7. 🔜 Xavf bahosi (UEBA) va "ketayotgan xodim" rejimi
- **Xavf bahosi:** g'ayritabiiy faollik aniqlanadi. Masalan: tunda ishlash, USB'ga ommaviy ko'chirish, ishdan ketishdan oldin ko'p hujjat yuklab olish.
- **"Ketayotgan xodim" rejimi:** xodim belgilanganda kuzatuv kuchayadi (tez-tez skrinshot, barcha fayllar ushlanadi).

### 8. 🔜 Qo'shimcha kanallar
- **Messenjerlar:** WhatsApp Desktop, Viber, Telegram Desktop (Qt — UI Automation cheklangan, alohida usul kerak).
- **Bulut papkalari:** Google Drive, Dropbox va OneDrive sinxron papkalari. Bu fayl chiqib ketishining asosiy yo'li.
- **Pochta:** Outlook (biriktirmalar).

### 9. 🔜 Kontent tahlili
- **Hujjat izlari:** maxfiy hujjatlar xeshi yoki "barmoq izi". Qismi nusxalansa ham aniqlanadi.
- **Tasnif yorliqlari:** "Maxfiy" va "DSP" belgilari.
- **Skrinshot OCR:** ekranda ochilgan maxfiy hujjat ham qidiruvda topiladi.
- **Lug'atlar:** o'zbek va rus tillari uchun (lotin va kirill).

### 10. 🔜 Infratuzilma va sertifikatlash
- **Tarmoq:** TLS va agentda sertifikatni mahkamlash (C3), har agentga alohida kalit (H3).
- **Saqlash:** disk shifrlash, audit WORM/SIEM (syslog/CEF).
- **Rejalashtirilgan:** Mac/Linux agentlari.

## Huquqiy eslatma
Klaviatura, skrinshot, jonli kuzatuv va yozishmalarni kuzatish uchun xodimlar **oldindan yozma xabardor qilinishi va rozilik berishi** shart. Ichki nizomda kuzatish maqsadi va saqlash muddati yozilishi kerak. Panelda har bir ko'rish audit jurnaliga yoziladi.
