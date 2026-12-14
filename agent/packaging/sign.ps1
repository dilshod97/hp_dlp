<#
HP DLP — exe va MSI'ni kod imzolash sertifikati bilan imzolash.

Nega: agent klaviatura/ekran kuzatadi; imzosiz dasturni Defender/antivirus bloklashi yoki
"Noma'lum ishlab chiqaruvchi" ogohlantirishi chiqishi mumkin. Imzolangan = ishonchli nashriyot.

Bu skript faqat Windows'ning o'z PowerShell'idan foydalanadi (Set-AuthenticodeSignature) —
alohida Windows SDK (signtool) kerak EMAS.

Sertifikatni qayerdan olish:
  - Ishlab chiqarish (tavsiya, tekin): tashkilot AD CS'si "Code Signing" shabloni bo'yicha chiqaradi;
    build mashinasining "Shaxsiy" (Cert:\CurrentUser\My) do'konida turadi. -Thumbprint bilan tanlanadi.
    So'ng GPO bilan sertifikatning OCHIQ qismi barcha domen kompyuterlarida "Trusted Publishers"ga
    qo'shiladi (docs/deploy-gpo.md). Shunda imzo hamma yerda ishonchli bo'ladi.
  - Tashqi CA (DigiCert/Sectigo...): PFX fayl -> -PfxPath, -PfxPassword.
  - Sinov uchun: -MakeTest o'z-o'zini imzolaydigan sertifikat yaratib imzolaydi (mexanizmni tekshirish uchun;
    holat "UnknownError" bo'ladi — ildiz ishonchli emas, bu normal. "Valid" faqat AD CS+GPO bilan).

Foydalanish:
  # Sinov sertifikati yaratib, imzolab, tekshirish:
  powershell -ExecutionPolicy Bypass -File sign.ps1 -MakeTest -Path ..\dist\hp-dlp-agent.exe
  # Ishlab chiqarish (AD CS sertifikati do'konda):
  powershell -ExecutionPolicy Bypass -File sign.ps1 -Thumbprint <THUMBPRINT> -Path ..\dist\hp-dlp-agent.exe,hp-dlp-agent.msi
  # PFX bilan:
  powershell -ExecutionPolicy Bypass -File sign.ps1 -PfxPath hpdlp.pfx -PfxPassword 'parol' -Path hp-dlp-agent.msi
#>
param(
  [string[]]$Path,                                   # imzolanadigan fayl(lar)
  [string]$Thumbprint,                               # do'kondagi sertifikat (AD CS yoki import qilingan)
  [string]$PfxPath,                                  # yoki PFX fayl
  [string]$PfxPassword,
  [switch]$MakeTest,                                 # sinov: o'z-o'zini imzolaydigan sertifikat yaratish
  [string]$TimestampUrl = "http://timestamp.digicert.com"   # vaqt tamg'asi (muddat tugasa ham imzo amal qiladi)
)
$ErrorActionPreference = "Stop"

if (-not $Path -or $Path.Count -eq 0) { throw "-Path bilan imzolanadigan fayl(lar)ni bering" }

# --- Sertifikatni olish ---
$cert = $null
if ($MakeTest) {
  Write-Host "SINOV sertifikati yaratilmoqda (faqat shu mashinada ishonchli)..."
  $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject "CN=HP DLP Test Code Signing" `
    -CertStoreLocation Cert:\CurrentUser\My -KeyUsage DigitalSignature `
    -KeyExportPolicy Exportable -NotAfter (Get-Date).AddYears(3)
  # DIQQAT: o'z-o'zini imzolaган sertifikat ishonchli ILDIZда bo'lmagani uchun imzo holati "UnknownError"
  # ko'rinadi — bu NORMAL (imzoning o'zi qo'yilган, faqat ildiz ishonchli emas). Ildiz do'koniga qo'shish
  # Windows'да tasdiq OYNASINI chiqaradi (avtomatikani tiqadi), shuning uchun bu yerда qilinmaydi.
  # Haqiqiy ishда "Valid" bo'lishi: AD CS sertifikati (ildizi domenда ishonchli) + GPO Trusted Publishers
  # (docs/code-signing.md). Sinovда shu mashinада tekshirmoqchi bo'lsangiz, sertifikatni qo'lда
  # certlm.msc -> Trusted Root'ga qo'shing.
  Write-Host "SINOV: self-signed -> imzo qo'yiladi, lekin holat 'UnknownError' bo'ladi (ildiz ishonchli emas — normal)."
} elseif ($PfxPath) {
  $sec = if ($PfxPassword) { ConvertTo-SecureString $PfxPassword -AsPlainText -Force } else { $null }
  $cert = Get-PfxCertificate -FilePath $PfxPath -Password $sec
} elseif ($Thumbprint) {
  $cert = Get-Item "Cert:\CurrentUser\My\$Thumbprint" -EA SilentlyContinue
  if (-not $cert) { $cert = Get-Item "Cert:\LocalMachine\My\$Thumbprint" -EA SilentlyContinue }
  if (-not $cert) { throw "Thumbprint bo'yicha sertifikat topilmadi: $Thumbprint" }
} else {
  throw "Sertifikat manbasini bering: -Thumbprint, -PfxPath yoki -MakeTest"
}
Write-Host "Sertifikat: $($cert.Subject)  (thumbprint $($cert.Thumbprint))"

# --- Imzolash + tekshirish ---
foreach ($f in $Path) {
  if (-not (Test-Path $f)) { Write-Warning "Fayl yo'q: $f"; continue }
  $r = Set-AuthenticodeSignature -FilePath $f -Certificate $cert -HashAlgorithm SHA256 `
       -TimestampServer $TimestampUrl -EA Continue
  if (-not $r -or $r.Status -ne "Valid") {
    # Vaqt tamg'asi serveriga chiqa olmasa (internetsiz) — tamg'asiz imzolaymiz
    Write-Warning "Vaqt tamg'asi bilan imzo '$($r.Status)'. Tamg'asiz qayta urinamiz..."
    $r = Set-AuthenticodeSignature -FilePath $f -Certificate $cert -HashAlgorithm SHA256 -EA Continue
  }
  $v = Get-AuthenticodeSignature -FilePath $f
  Write-Host ("Imzolandi: {0}  -> Status: {1}  ({2})" -f (Split-Path $f -Leaf), $v.Status, $v.SignerCertificate.Subject)
}
Write-Host "Tugadi."
