# Windows agentni paketlash (exe / MSI)

Bu fayllar **Windows'da** (haqiqiy mashina yoki Windows 11 VM — Parallels/UTM) ishlaydi.
macOS'da `.exe`/`.msi` kompilyatsiya qilib bo'lmaydi.

## 0. Tayyorgarlik (Windows'da bir marta)
- **Python 3.11+** o'rnating (python.org), "Add to PATH" belgilang.
- MSI uchun: **WiX** — `dotnet tool install --global wix` (avval .NET SDK kerak).
- Yoki oson yo'l: **Inno Setup** (https://jrsoftware.org/isdl.php).

## 1. config.json ni sozlang
`agent\config.example.json` ni oching va serveringizga moslang:
```json
{
  "server_url": "http://SIZNING_SERVER_IP:8001",
  "api_key": "dev-agent-key-change-me",
  "enabled_collectors": ["active_window","keyboard","usb","printer","software","clipboard","file_monitor","web","screenshot"]
}
```
> `server_url` — backend manzili (agent shu yerga ulanadi). `api_key` — serverdagi `AGENT_API_KEY` bilan bir xil bo'lsin.

## 2. Exe yasash
```bat
cd agent\packaging
build_exe.bat
```
Natija: `agent\dist\hp-dlp-agent.exe` (+ yonida `config.json`).
Shu exe'ni ikki marta bosib, darhol sinab ko'rsangiz bo'ladi — u serverga ma'lumot yubora boshlaydi.

## 3a. O'rnatuvchi — Inno Setup (tavsiya, oson)
`installer.iss` ni Inno Setup'da oching va **Compile** bosing (yoki `iscc installer.iss`).
Natija: `hp-dlp-agent-setup.exe`. Uni istalgan Windows'da ishga tushirib o'rnatasiz.
- `C:\Program Files\HP-DLP\` ga o'rnatadi
- `C:\ProgramData\HP-DLP\config.json` ni qo'yadi (keyin shuni tahrirlaysiz)
- Har logonда avtomatik ishga tushadi (HKLM Run)

## 3b. O'rnatuvchi — MSI (WiX) — **GPO/SCCM bilan ommaviy tarqatish uchun**
```bat
cd agent\packaging
build_exe.bat
build_msi.bat http://SERVER_IP:8001 AGENT_API_KEY
```
Natija: `agent\packaging\hp-dlp-agent.msi` — **perMachine** (butun kompyuterга) paket:
- Exe → `C:\Program Files\HP-DLP\`, sozlama → `C:\ProgramData\HP-DLP\config.json`
- O'rnatgandan keyin vazifalarni ro'yxatdan o'tkazadi: `\HP DLP\Agent` (har foydalanuvchi sessiyasida,
  o'chirilsa ~1 daqiqada qayta yoqiladi) va `\HP DLP\Guard` (SYSTEM — bloklash/izolyatsiya).
- Agent `Program Files` dan ishlaydi, holatini `%LOCALAPPDATA%\HP-DLP` ga yozadi (xodim huquqi yetadi).

Qo'lda sinash: `msiexec /i hp-dlp-agent.msi /qn /l*v %TEMP%\hpdlp.log`

**GPO / SCCM bilan tashkilotga tarqatish:** to'liq qadamlar — [../../docs/deploy-gpo.md](../../docs/deploy-gpo.md).

## Qayerda nima (per-user o'rnatish)
- Exe: `%LOCALAPPDATA%\HP-DLP\hp-dlp-agent.exe`
- Sozlama: `%LOCALAPPDATA%\HP-DLP\config.json`
- agent_uid (barqaror ID): `%LOCALAPPDATA%\HP-DLP\.agent_uid`

> Foydalanuvchi yoza oladigan papka — shuning uchun **avtomatik yangilanish** (panelдан yangi exe)
> ishlaydi va o'rnatish uchun admin shart emas.

## Avtomatik yangilanish (bir marta o'rnatib, keyin avtomatik)

Agent bir marta o'rnatilgach, yangi versiyalarni serverdan o'zi oladi:

1. `agent/core/version.py` da `VERSION` ni oshiring (masalan `0.5.0`).
2. `build_exe.bat` bilan yangi `hp-dlp-agent.exe` yasang.
3. Panelга kiring → **Agent yangilash** (superadmin) → versiya raqami + exe'ni yuklang.
4. O'rnatilgan agentlar har ishga tushganda va ~1 daqiqада tekshiradi, yangiroq bo'lsa
   yuklab oladi, **SHA256 + vendor imzosini (Ed25519)** tekshiradi, o'zini almashtiradi va qayta ishga tushadi.

Bu **perUser** (standalone) o'rnatishда ishlaydi (exe `%LOCALAPPDATA%` da — yoza oladi).

**perMachine (GPO) o'rnatishда** exe `Program Files` da bo'lgani uchun agent o'zini almashtirmaydi —
yangilanish markazdan **GPO/MSI** orqali boshqariladi (yangi versiyali MSI'ni redeploy qilasiz).
Qarang: [../../docs/deploy-gpo.md](../../docs/deploy-gpo.md).

## Eslatmalar
- Birinchi testda `--console` yoqilgan (loglarni ko'rasiz). Ishlab chiqarishда `build_exe.bat` dagi `--console` ni `--noconsole` ga almashtiring.
- Antivirus PyInstaller exe'sini shubhali deb belgilashi mumkin — ishlab chiqarishда **kod imzolash sertifikati** bilan imzolang.
- Haqiqiy "xizmat" (Windows Service) va himoya (tamper protection) — keyingi bosqich.
- Keylogger va ekran kuzatuvi — xodimlarning **yozma roziligi** bilan ishlating (huquqiy talab).
