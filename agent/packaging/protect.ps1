<#
HP DLP agent — o'chirishdan himoya va masofadan boshqaruv (administrator/SYSTEM bajaradi).

1) "\HP DLP\Agent" vazifasi — har foydalanuvchi sessiyasida agentni kirishda va HAR DAQIQADA ishga tushiradi
   (ishlab turgan bo'lsa yangi nusxa ochilmaydi). Xodim agentni o'ldirsa ~1 daqiqada qayta yoqiladi va serverga
   "Agent kutilmaganda to'xtatilgan edi" ogohlantirishi boradi. Vazifani oddiy xodim o'chira olmaydi.
2) "\HP DLP\Guard" vazifasi — SYSTEM huquqli yordamchi (tarmoqdan ajratish / izolyatsiya, admin paneldan).
   Sozlama C:\ProgramData\HP-DLP\guard.json (faqat SYSTEM/Administratorlar) — SYSTEM hech qachon oddiy
   foydalanuvchi yoza oladigan papkadagi faylni ishga tushirmaydi.

Ikki rejim:
 - perMachine/GPO (tavsiya): MSI exe'ni C:\Program Files\HP-DLP ga, config.json ni C:\ProgramData\HP-DLP ga
   qo'yadi, so'ng shu skript'ni -ExePath "C:\Program Files\HP-DLP\hp-dlp-agent.exe" bilan chaqiradi.
 - perUser (standalone exe): -ExePath "...\AppData\Local\HP-DLP\hp-dlp-agent.exe" (config.json exe yonida).

Foydalanish (administrator PowerShell):
  powershell -ExecutionPolicy Bypass -File protect.ps1 -ExePath "C:\Program Files\HP-DLP\hp-dlp-agent.exe"
  powershell -ExecutionPolicy Bypass -File protect.ps1 -Remove
#>
param(
  [string]$ExePath = "",
  [switch]$Remove
)
$ErrorActionPreference = "Stop"
$TaskPath = "\HP DLP\"
$GuardDir = Join-Path $env:ProgramFiles "HP-DLP"
$GuardExe = Join-Path $GuardDir "hp-dlp-agent.exe"
$DataDir = Join-Path $env:ProgramData "HP-DLP"

if ($Remove) {
  Unregister-ScheduledTask -TaskPath $TaskPath -TaskName "Agent" -Confirm:$false -ErrorAction SilentlyContinue
  Unregister-ScheduledTask -TaskPath $TaskPath -TaskName "Guard" -Confirm:$false -ErrorAction SilentlyContinue
  if (Test-Path $GuardExe) { & $GuardExe --isolate-off | Out-Null }   # izolyatsiya qolib ketmasin
  Get-Process hp-dlp-agent -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Write-Host "Himoya va guard olib tashlandi"
  return
}

# ExePath berilmagan bo'lsa — Program Files'dagi exe (perMachine odatiy holati)
if (-not $ExePath) { $ExePath = $GuardExe }
if (-not (Test-Path $ExePath)) { throw "ExePath topilmadi: $ExePath" }
$src = Split-Path $ExePath

New-Item -ItemType Directory -Force $DataDir | Out-Null

# --- config.json ni topish: exe yoni -> ProgramData ---
$cfgPath = $null
foreach ($p in @((Join-Path $src "config.json"), (Join-Path $DataDir "config.json"))) {
  if (Test-Path $p) { $cfgPath = $p; break }
}
if (-not $cfgPath) { throw "config.json topilmadi ($src yoki $DataDir)" }
$cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json

# --- Mashina-ID (.agent_uid): ProgramData'da barqaror; yo'q bo'lsa yaratiladi. Agent ham shuni o'qiydi. ---
$uidFile = Join-Path $DataDir ".agent_uid"
if (Test-Path $uidFile) {
  $uid = (Get-Content $uidFile -Raw).Trim()
}
if (-not $uid) {
  # perUser standalone: exe yonida uid bo'lishi mumkin
  $localUid = Join-Path $src ".agent_uid"
  if (Test-Path $localUid) { $uid = (Get-Content $localUid -Raw).Trim() }
}
if (-not $uid) {
  $uid = [guid]::NewGuid().ToString()
  [IO.File]::WriteAllText($uidFile, $uid, (New-Object Text.UTF8Encoding $false))
}

# --- 1) Agent vazifasi (foydalanuvchi sessiyasi): kirishda + har daqiqa (tamper himoyasi) ---
$action = New-ScheduledTaskAction -Execute $ExePath -WorkingDirectory $src
$atLogon = New-ScheduledTaskTrigger -AtLogOn
$every = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -GroupId "S-1-5-32-545" -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -Hidden -StartWhenAvailable
Register-ScheduledTask -TaskPath $TaskPath -TaskName "Agent" -Action $action -Trigger @($atLogon, $every) `
  -Principal $principal -Settings $settings -Force | Out-Null

# --- 2) Guard (SYSTEM): himoyalangan joyga nusxa (kerak bo'lsa) + guard.json ---
New-Item -ItemType Directory -Force $GuardDir | Out-Null
if ((Resolve-Path $ExePath).Path -ne (Join-Path $GuardDir "hp-dlp-agent.exe")) {
  Get-Process hp-dlp-agent -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $GuardExe } | Stop-Process -Force -ErrorAction SilentlyContinue
  foreach ($i in 1..10) { try { Copy-Item $ExePath $GuardExe -Force; break } catch { Start-Sleep 1 } }
}
$json = @{ server_url = $cfg.server_url; api_key = $cfg.api_key; agent_uid = $uid } | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $DataDir "guard.json"), $json, (New-Object Text.UTF8Encoding $false))   # BOM'siz
# ProgramData\HP-DLP: o'qish hammaga (config.json, .agent_uid kerak), yozish faqat SYSTEM+Administratorlar
icacls $DataDir /inheritance:r `
  /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-32-545:(OI)(CI)R" | Out-Null

$gAction = New-ScheduledTaskAction -Execute $GuardExe -Argument "--guard" -WorkingDirectory $GuardDir
$gBoot = New-ScheduledTaskTrigger -AtStartup
$gEvery = New-ScheduledTaskTrigger -Once -At (Get-Date).AddSeconds(5) -RepetitionInterval (New-TimeSpan -Minutes 1)
$gPrincipal = New-ScheduledTaskPrincipal -UserId "S-1-5-18" -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskPath $TaskPath -TaskName "Guard" -Action $gAction -Trigger @($gBoot, $gEvery) `
  -Principal $gPrincipal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskPath $TaskPath -TaskName "Guard" -ErrorAction SilentlyContinue

# Agentni darhol ishga tushirish (kirgan foydalanuvchi sessiyasida keyingi daqiqa triggeri ham ishga tushiradi)
Start-ScheduledTask -TaskPath $TaskPath -TaskName "Agent" -ErrorAction SilentlyContinue
Write-Host "Himoya yoqildi: Agent ($ExePath) + Guard ($GuardExe, SYSTEM); uid=$uid"
