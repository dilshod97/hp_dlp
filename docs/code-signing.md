# Kod imzolash (code signing) — exe/MSI ni ishonchli qilish

Agent klaviatura va ekranni kuzatadi. **Imzosiz** dasturni Windows Defender / antivirus bloklashi yoki
"Noma'lum ishlab chiqaruvchi" ogohlantirishi chiqishi mumkin. **Imzolangan** = ishonchli nashriyot:
ogohlantirish yo'qoladi, ommaviy tarqatishда to'siq kamayadi.

Sizning holatда (ichki, domenli davlat idorasi) eng arzon va to'g'ri yo'l — **tashkilotning o'z AD CS
sertifikati (tekin) + GPO orqali "Trusted Publishers"ga qo'shish**. Pulli tashqi sertifikat shart emas.

> Imzolash skripti: [`agent/packaging/sign.ps1`](../agent/packaging/sign.ps1) — faqat Windows PowerShell'ning
> o'zidan foydalanadi (`Set-AuthenticodeSignature`), alohida Windows SDK kerak emas.

---

## A variant — ichki AD CS sertifikati (tavsiya, tekin)

### A.1. "Code Signing" sertifikat shablonini yoqish (CA serverда, bir marta)
1. **Certification Authority** konsoli → **Certificate Templates** → **Manage**.
2. **Code Signing** shablonidan nusxa oling (Duplicate) — masalan "HP DLP Code Signing".
   - **Security** → build mashinasining foydalanuvchiga **Read + Enroll** ruxsati.
   - **Request Handling** → kalit eksport qilinmasin (xavfsizroq) yoki kerak bo'lsa eksportga ruxsat.
3. CA konsolида **Certificate Templates → New → Certificate Template to Issue** → yangi shablonni tanlang.

### A.2. Build mashinasiga sertifikat olish (enroll)
Build mashinasида (domenда), foydalanuvchi sifatида:
```
certmgr.msc  ->  Personal -> Certificates -> o'ng tugma -> All Tasks -> Request New Certificate
             ->  "HP DLP Code Signing" shablonini tanlab Enroll
```
So'ng thumbprint'ни oling:
```powershell
Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Format-List Subject, Thumbprint
```

### A.3. Imzolash (build'dan keyin)
```bat
cd agent\packaging
build_exe.bat
build_msi.bat http://SERVER_IP:8001 AGENT_API_KEY
powershell -ExecutionPolicy Bypass -File sign.ps1 -Thumbprint <THUMBPRINT> -Path ..\dist\hp-dlp-agent.exe,hp-dlp-agent.msi
```
`sign.ps1` SHA256 bilan imzolaydi va vaqt tamg'asi qo'yadi (sertifikat muddati tugasa ham imzo amal qiladi).

> **Tartib muhim:** avval `hp-dlp-agent.exe` ни imzolang, **keyin** `build_msi.bat` bilan MSI yasang (imzolangan
> exe MSI ichiga kiradi), so'ng MSI'ni ham imzolang. Yuqoridagi misolда ikkalasi ketma-ket imzolanadi —
> faqat MSI'ни exe imzolangandan **keyin** qurganingizга ishonch hosil qiling.

### A.4. Sertifikatni barcha kompyuterlarга "ishonchli" qilish (GPO)
Imzo ishonchli bo'lishi uchun sertifikatning **OCHIQ qismi** (`.cer`, maxfiy kalitsiz) har bir domen
kompyuterида **Trusted Publishers** do'koniga qo'shilishi kerak.

1. Ochiq qismни eksport qiling (build mashinасида):
   ```powershell
   $c = Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Select-Object -First 1
   Export-Certificate -Cert $c -FilePath \\dc\deploy\hpdlp-codesign.cer
   ```
2. **Group Policy Management** → kerakli GPO → **Computer Configuration → Policies → Windows Settings →
   Security Settings → Public Key Policies → Trusted Publishers** → o'ng tugma → **Import** → `hpdlp-codesign.cer`.
   - Agar sertifikat o'z ichki CA'ngizdan bo'lsa, **Trusted Root Certification Authorities**'да CA sertifikati
     allaqachon domenда tarqalган bo'ladi — qo'shimcha ish shart emas. Mustaqil (self-signed) bo'lsa, uni
     **Trusted Root**'ga ham qo'shing.
3. `gpupdate /force` yoki keyingi reboot'dan so'ng imzo barcha kompyuterда ishonchli bo'ladi.

---

## B variant — tashqi CA (pulli, Internet'да ishonchli)

DigiCert / Sectigo / GlobalSign'dan **OV** yoki **EV** kod imzolash sertifikati (PFX yoki HSM token).
```
powershell -ExecutionPolicy Bypass -File sign.ps1 -PfxPath hpdlp.pfx -PfxPassword 'parol' -Path hp-dlp-agent.msi
```
Trusted Publishers'ga qo'shish shart emas (ildiz CA Windows'да allaqachon ishonchli). EV — SmartScreen'да
darhol obro' beradi. Narx: yiliga ~$200–700.

---

## Tekshirish (mijoz kompyuterида)
```powershell
Get-AuthenticodeSignature "C:\Program Files\HP-DLP\hp-dlp-agent.exe" | Format-List Status, SignerCertificate
```
- `Status = Valid` → imzo to'g'ri va ishonchli.
- `UnknownError` / `NotTrusted` → sertifikat Trusted Publishers/Root'ga hali qo'shilmagan (A.4).

---

## Eslatmalar
- Agent **foydalanuvchi rejimида** ishlaydi — **drayver (kernel) imzosi** yoki Microsoft attestatsiyasi
  kerak EMAS. Oddiy kod imzolash yetarli.
- Yangi versiya chiqarganда har safar exe + MSI'ni qayta imzolang (sign.ps1).
- Maxfiy kalitni (PFX/token/HSM) himoyalang — u sizning "nashriyot" imzoyingiz. Repoga qo'yilmaydi.
