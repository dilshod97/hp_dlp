<#
HP DLP agent — o'chirishdan himoya va masofadan boshqaruv (administrator bajaradi).

1) "\HP DLP\Agent" vazifasi — har foydalanuvchi sessiyasida agentni kirishda va HAR DAQIQADA ishga tushiradi
   (ishlab turgan bo'lsa yangi nusxa ochilmaydi). Xodim agentni o'ldirsa ~1 daqiqada qayta yoqiladi va serverga
   "Agent kutilmaganda to'xtatilgan edi" ogohlantirishi boradi. Vazifani oddiy xodim o'chira olmaydi.
2) "\HP DLP\Guard" vazifasi — SYSTEM huquqli yordamchi (tarmoqdan ajratish / izolyatsiya, admin paneldan).
   Exe "C:\Program Files\HP-DLP" ga, sozlama "C:\ProgramData\HP-DLP\guard.json" ga (faqat SYSTEM/Administratorlar)
   ko'chiriladi — SYSTEM hech qachon oddiy foydalanuvchi yoza oladigan papkadagi faylni ishga tushirmaydi.

To'liq himoya (keyingi bosqich, M6): agentning o'zi SYSTEM xizmati + o'chirish paroli.

Foydalanish (administrator PowerShell):
  powershell -ExecutionPolicy Bypass -File protect.ps1 -ExePath "C:\Users\ali\AppData\Local\HP-DLP\hp-dlp-agent.exe"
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
  Get-Process hp-dlp-agent -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $GuardExe } | Stop-Process -Force
  if (Test-Path $GuardExe) { & $GuardExe --isolate-off | Out-Null }   # izolyatsiya qolib ketmasin
  Write-Host "Himoya va guard olib tashlandi"
  return
}
if (-not $ExePath -or -not (Test-Path $ExePath)) { throw "ExePath topilmadi: $ExePath" }
$src = Split-Path $ExePath

# --- 1) Agent vazifasi (foydalanuvchi sessiyasi) ---
$action = New-ScheduledTaskAction -Execute $ExePath -WorkingDirectory $src
$atLogon = New-ScheduledTaskTrigger -AtLogOn
$every = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -GroupId "S-1-5-32-545" -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -Hidden -StartWhenAvailable
Register-ScheduledTask -TaskPath $TaskPath -TaskName "Agent" -Action $action -Trigger @($atLogon, $every) `
  -Principal $principal -Settings $settings -Force | Out-Null

# --- 2) Guard (SYSTEM): himoyalangan joyga nusxa + sozlama ---
Get-Process hp-dlp-agent -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $GuardExe } | Stop-Process -Force
New-Item -ItemType Directory -Force $GuardDir, $DataDir | Out-Null
foreach ($i in 1..10) { try { Copy-Item $ExePath $GuardExe -Force; break } catch { Start-Sleep 1 } }
$cfg = Get-Content (Join-Path $src "config.json") -Raw | ConvertFrom-Json
$uid = (Get-Content (Join-Path $src ".agent_uid") -Raw).Trim()
$json = @{ server_url = $cfg.server_url; api_key = $cfg.api_key; agent_uid = $uid } | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $DataDir "guard.json"), $json, (New-Object Text.UTF8Encoding $false))   # BOM'siz
# ProgramData\HP-DLP: faqat SYSTEM va Administratorlar (kalit bor)
icacls $DataDir /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null

$gAction = New-ScheduledTaskAction -Execute $GuardExe -Argument "--guard" -WorkingDirectory $GuardDir
$gBoot = New-ScheduledTaskTrigger -AtStartup
$gEvery = New-ScheduledTaskTrigger -Once -At (Get-Date).AddSeconds(5) -RepetitionInterval (New-TimeSpan -Minutes 1)
$gPrincipal = New-ScheduledTaskPrincipal -UserId "S-1-5-18" -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskPath $TaskPath -TaskName "Guard" -Action $gAction -Trigger @($gBoot, $gEvery) `
  -Principal $gPrincipal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskPath $TaskPath -TaskName "Guard"
Write-Host "Himoya yoqildi: Agent ($ExePath) + Guard ($GuardExe, SYSTEM)"
