#!/usr/bin/env bash
# VM sinov holatini tozalash: agent holati, himoya/guard (izolyatsiya bekor), sinov fayllari, registr, printer.
VM="${VM:-Windows 11}"
rm -f ~/Downloads/HPDLP-S5-yuklandi.docx ~/Documents/HPDLP-S7-telegram.docx \
      ~/.hp-dlp-vmtest/s16_code ~/.hp-dlp-vmtest/s17-isolated.txt ~/.hp-dlp-vmtest/s17-restored.txt
prlctl exec "$VM" --current-user powershell -NoProfile -Command \
  "Remove-Item 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\HPDLP-S8-TestApp' -EA SilentlyContinue; Get-Process msedge,notepad,charmap -EA SilentlyContinue | Stop-Process -Force -EA SilentlyContinue; 'ok'" | tail -1
prlctl exec "$VM" powershell -NoProfile -ExecutionPolicy Bypass -Command "
if (Test-Path C:\HPBuild\protect.ps1) { & C:\HPBuild\protect.ps1 -Remove }
Remove-Printer -Name 'HPDLP-S19-Printer' -EA SilentlyContinue
Get-NetFirewallRule -DisplayName 'HPDLP-*' -EA SilentlyContinue | Remove-NetFirewallRule   # qolib ketgan sinov bloklari
Get-Process hp-dlp-agent -EA SilentlyContinue | Stop-Process -Force; Start-Sleep 2
Get-ChildItem C:\Users -Directory | % { Remove-Item (Join-Path \$_.FullName 'HP-DLP-Test\*') -Include '.tg_seen*','.running*','.lock.json*','agent.log*' -Force -EA SilentlyContinue; Remove-Item (Join-Path \$_.FullName 'HP-DLP-Test\queue') -Recurse -Force -EA SilentlyContinue }
Remove-Item C:\ProgramData\HP-DLP\print.json -Force -EA SilentlyContinue
(Get-NetFirewallProfile | % { \$_.Name + '=' + \$_.DefaultOutboundAction }) -join ' '" 2>&1 | tail -2
