# HP DLP agentini GPO / SCCM bilan tarqatish (perMachine MSI)

Bu hujjat HP DLP agentini tashkilotning barcha Windows kompyuterlariga **markazdan** o'rnatishni
tushuntiradi — Active Directory **Group Policy (GPO)** yoki **SCCM** orqali. Eski DLP (`app_log.exe`)
o'rnatilgan kompyuterlarni yangisiga o'tkazish tartibi ham shu yerda.

> Qisqacha: `hp-dlp-agent.msi` — **perMachine** (butun kompyuterga) o'rnatiladigan paket. GPO uni
> kompyuter yoqilganda jimgina o'rnatadi; agent har foydalanuvchi sessiyasida ishga tushadi va
> o'chirilsa ~1 daqiqada qayta yoqiladi.

---

## 1. Nima o'rnatiladi

| Joy | Nima |
|-----|------|
| `C:\Program Files\HP-DLP\hp-dlp-agent.exe` | Agent (faqat admin o'zgartira oladi) |
| `C:\Program Files\HP-DLP\setup.ps1` | O'rnatish skripti (MSI o'zi chaqiradi) |
| `C:\ProgramData\HP-DLP\config.json` | Server manzili + kalit (admin boshqaradi) |
| `C:\ProgramData\HP-DLP\.agent_uid` | Kompyuterning barqaror ID'si |
| `C:\ProgramData\HP-DLP\guard.json` | SYSTEM yordamchi sozlamasi (faqat admin o'qiydi) |
| `%LOCALAPPDATA%\HP-DLP\` | Har foydalanuvchi uchun: log, navbat (queue), vaqtinchalik holat |
| Rejalashtirilgan vazifa `\HP DLP\Agent` | Agentni kirishda va har daqiqada ishga tushiradi (xodim o'chira olmaydi) |
| Rejalashtirilgan vazifa `\HP DLP\Guard` | SYSTEM yordamchi (tarmoqdan ajratish/bloklash, admin paneldan) |

**Muhim:** agent `Program Files` (faqat o'qiladigan) papkadan ishga tushadi, lekin o'z holatini
foydalanuvchi papkasiga (`%LOCALAPPDATA%`) yozadi — shuning uchun oddiy xodim huquqi bilan ham ishlaydi,
ma'lumot yo'qolmaydi. Bu Windows VM'da sinovdan o'tgan.

---

## 2. Oldindan kerak bo'ladi

1. **On-premise server.** Yangi backend (FastAPI) tashkilot serverida ishlab turishi kerak
   (eski Django server o'rniga yoki yonida). Agent `config.json` dagi `server_url` shu manzilga ishora qiladi.
2. **MSI tayyorlangan.** `server_url` va `api_key` ichiga joylangan `hp-dlp-agent.msi` (3-bo'lim).
3. **Kompyuterlar domenga ulangan** (GPO uchun). SCCM ishlatilsa — SCCM mijozi o'rnatilgan.
4. **Tavsiya:** exe'ni **kod imzolash sertifikati** bilan imzolang — aks holda Defender/antivirus
   agentni (klaviatura/ekran kuzatuvi borligi uchun) bloklashi mumkin.
5. **Huquqiy:** xodimlar yozma rozilik bilan ogohlantirilган bo'lishi kerak.

---

## 3. MSI'ni qurish (Windows build mashinasida, bir marta)

WiX kerak (ARM yoki x64 Windows farqi yo'q — MSI x64 exe'ni ichiga oladi):

```bat
dotnet tool install --global wix --version 5.0.2
```

So'ng (`agent\packaging` ichida):

```bat
build_exe.bat
build_msi.bat http://SERVER_IP:8001 AGENT_API_KEY
```

- `build_exe.bat` → `agent\dist\hp-dlp-agent.exe` (reliz ochiq kaliti bo'lsa ichiga joylanadi).
- `build_msi.bat` 1-argument `server_url`, 2-argument `api_key` — ulardan `config.json` yasaladi va MSI ichiga
  joylanadi. Natija: `agent\packaging\hp-dlp-agent.msi`.

> `api_key` serverdagi `AGENT_API_KEY` bilan bir xil bo'lsin. Har tashkilot uchun bitta MSI.

MSI'ni domen kontrollerda **hamma o'qiy oladigan** umumiy papkaga qo'ying (masalan
`\\dc\deploy\hp-dlp-agent.msi`) — GPO shu UNC yo'ldan o'rnatadi.

---

## 4. GPO bilan tarqatish (kompyuterга biriktirib)

1. **Group Policy Management** → yangi GPO yarating (masalan "HP DLP Agent") va kerakli OU'ga bog'lang.
2. GPO'ni tahrirlang: **Computer Configuration → Policies → Software Settings → Software installation**.
3. O'ng tugma → **New → Package** → `\\dc\deploy\hp-dlp-agent.msi` (UNC yo'l bilan!) → **Assigned**.
4. Kompyuterlar keyingi **qayta yuklanishda** MSI'ni jimgina o'rnatadi (kompyuterга biriktirilgan dastur
   logon'dan oldin, SYSTEM huquqi bilan o'rnatiladi — shuning uchun vazifalar to'g'ri ro'yxatdan o'tadi).
5. Tekshirish: `gpupdate /force` + reboot, so'ng 6-bo'lim.

**Yangilash:** yangi versiya chiqarilsa — `version.py` ni oshiring, yangi MSI quring (UpgradeCode o'zgarmaydi),
uni GPO paketida **Redeploy** qiling (yoki eski paketni yangisi bilan almashtiring). Kompyuterlar qayta
yuklanganda yangi versiyaga o'tadi. (Oddiy foydalanuvchi huquqi bilan agent o'zini `Program Files` da
almashtira olmaydi — shuning uchun yangilanish markazdan, GPO orqali boshqariladi.)

---

## 5. SCCM bilan (muqobil)

SCCM'da `hp-dlp-agent.msi` uchun **Application** yoki **Package** yarating:
- O'rnatish: `msiexec /i hp-dlp-agent.msi /qn`
- O'chirish: `msiexec /x hp-dlp-agent.msi /qn`
- Detection: `C:\Program Files\HP-DLP\hp-dlp-agent.exe` mavjudligi.
Device collection'ga tarqating.

Qo'lda sinash uchun (admin cmd):
```bat
msiexec /i hp-dlp-agent.msi /qn /l*v %TEMP%\hpdlp-install.log
```

---

## 6. O'rnatilganini tekshirish

Kompyuterда (admin PowerShell):

```powershell
Get-ScheduledTask -TaskPath '\HP DLP\' | Select TaskName, State      # Agent + Guard = Running
Get-Process hp-dlp-agent | Select Id, Path                           # Program Files'dan ishlayapti
Get-Content "$env:LOCALAPPDATA\HP-DLP\agent.log" -Tail 15            # "Serverga ulanish muvaffaqiyatli"
```

Admin panelда: **Agentlar** sahifasida kompyuter "Faol" bo'lib, versiya va "Qurilma" ustuni ko'rinadi.

---

## 7. Eski DLP (`app_log.exe`) dan o'tkazish tartibi

Ikkala tizim bir vaqtda ishlashi mumkin (turli server, turli papka) — shuning uchun bosqichma-bosqich:

1. **Yangi serverni** ishga tushiring va bir nechta sinov kompyuterida yangi MSI'ni tekshiring.
2. Yangi MSI'ni GPO bilan hamma kompyuterга tarqating (4-bo'lim). Yangi agent ishlay boshlaydi.
3. Panelда hamma kompyuter ko'ringanига ishonch hosil qiling.
4. **So'ngra** eski `app_log.exe` ni olib tashlang:
   - Agar eski MSI bo'lsa — uni GPO'dan **Remove** qiling (yoki SCCM uninstall).
   - Eski Django serverni o'chiring (ma'lumotni arxivlab).

> Ikki agentni ortiqcha vaqt birga ishlatmang (ikki marta klaviatura/ekran = ortiqcha yuk). Sinovdan
> keyin eskisini tez olib tashlang.

---

## 8. O'chirish (uninstall)

```bat
msiexec /x hp-dlp-agent.msi /qn
```

MSI o'chirishdан oldin `setup.ps1 -Remove` ni chaqiradi: `\HP DLP\Agent` va `\HP DLP\Guard` vazifalarini
o'chiradi, tarmoqdan ajratish (izolyatsiya) qolgan bo'lsa bekor qiladi. `C:\ProgramData\HP-DLP` va
foydalanuvchi `%LOCALAPPDATA%\HP-DLP` papkalarini qo'lda tozalash mumkin.

---

## 9. Hozircha cheklovlar (reja)

- **Exe imzosi** — ommaviy tarqatishdan oldin exe + MSI'ni imzolang (aks holda Defender/antivirus bloklashi
  mumkin). Tekin ichki yo'l (AD CS + GPO Trusted Publishers) va `sign.ps1`: [code-signing.md](code-signing.md).
- **TLS yo'q** — agent↔server aloqasi hozir HTTPS'siz; ichki tarmoqда ishlaydi, lekin sertifikat uchun
  nginx + ichki CA qo'shilishi kerak (`docs/security-audit.md`, C3).
- **Avtomatik yangilanish** perMachine'да GPO orqali (MSI redeploy) boshqariladi, agent o'zini
  `Program Files` da almashtirmaydi. Zarur bo'lsa SYSTEM guard orqali avtoyangilanish keyingi bosqichда
  qo'shilishi mumkin.
