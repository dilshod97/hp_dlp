#!/usr/bin/env bash
# HP DLP — Parallels Windows VM'da to'liq e2e ssenariylar (foydalanuvchi harakatlari avtomatik).
# Oldin: tests/vm/start-test-server.sh ishlayapti, agent VM'da o'rnatilgan.
# Keyin:  python3 tests/vm/verify_db.py   (natija bazadan tekshiriladi)
#
# Telegram ssenariylari FAQAT "Saved Messages" chatidan foydalanadi.
set -uo pipefail
VM="${VM:-Windows 11}"
HOST="${HOST:-10.211.55.2}"
STATE="${HP_VMTEST_DIR:-$HOME/.hp-dlp-vmtest}"
DIST="$STATE/dist"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

cp "$ROOT/tests/vm/vm_auto.py" "$ROOT/tests/vm/auto.ps1" "$ROOT/tests/vm/pwtest.html" "$ROOT/tests/vm/netprobe.ps1" "$DIST/"
netprobe() { prlctl exec "$VM" --current-user powershell -NoProfile -EncodedCommand "$(iconv -f utf-8 -t utf-16le "$ROOT/tests/vm/netprobe.ps1" | base64)" 2>&1 | grep -E "OCHIQ|YOPIQ"; }

vm_user() { prlctl exec "$VM" --current-user powershell -NoProfile -ExecutionPolicy Bypass -Command "$1" 2>&1 | grep -v '^$' | tail -4; }
vm_sys()  {
  # Parallels ba'zan bir martalik xato beradi (PrlJob ...) — muhim qadam (masalan internetni qayta ochish) bajarilmay
  # qolmasligi uchun qayta urinamiz
  local out i
  for i in 1 2 3; do
    out=$(prlctl exec "$VM" powershell -NoProfile -ExecutionPolicy Bypass -Command "$1" 2>&1 | grep -v '^$' | tail -4)
    echo "$out"
    echo "$out" | grep -q "PrlJob" || break
    echo "  (Parallels xatosi — qayta urinish $i)"; sleep 3
  done
}
fw_outbound() { prlctl exec "$VM" powershell -NoProfile -Command "(Get-NetFirewallProfile -Name Public).DefaultOutboundAction" 2>/dev/null | tr -d '\r' | tail -1; }
wait_fw() {  # izolyatsiya holati haqiqatan qo'llanguncha kutish (Block / Allow)
  for i in $(seq 1 20); do [ "$(fw_outbound)" = "$1" ] && return 0; sleep 3; done
  echo "  OGOHLANTIRISH: firewall $1 holatiga o'tmadi"
}
auto()    {
  # Parallels ba'zan bir martalik xato beradi (PrlJob ... Invalid argument) — shunda 2 marta qayta urinamiz
  local args=""; for a in "$@"; do args="$args '$(printf %s "$a" | sed "s/'/''/g")'"; done
  local out i
  for i in 1 2 3; do
    out=$(vm_user "iwr http://$HOST:8051/auto.ps1 -OutFile \$env:TEMP\\auto.ps1 -UseBasicParsing; & \$env:TEMP\\auto.ps1 $args")
    echo "$out"
    echo "$out" | grep -q "PrlJob" || break
    echo "  (Parallels xatosi — qayta urinish $i)"; sleep 3
  done
}
step() { echo; echo "== $*  ($(date -u +%H:%M:%S) UTC)"; }

step "Test hujjatlari"
"$ROOT/backend/.venv/bin/python" - "$DIST" <<'EOF'
import sys
sys.path.insert(0, "tests/smoke")
import make_fixtures as mf
D = sys.argv[1]
open(f"{D}/HPDLP-S5-yuklandi.docx", "wb").write(mf.docx(["HPDLP-S5 yuklab olingan hujjat", "Maxfiy: pasport AA1234567", "karta 8600 1234 5678 9012"]))
open(f"{D}/HPDLP-S7-telegram.docx", "wb").write(mf.docx(["HPDLP-S7 Telegram orqali yuborilgan", "Maxfiy shartnoma loyihasi"]))
open(f"{D}/HPDLP-S5b-jadval.xlsx", "wb").write(mf.xlsx([["HPDLP-S5b", "maxfiy jadval"], ["karta", "8600 1234 5678 9012"]]))
open(f"{D}/HPDLP-S20-oflayn.docx", "wb").write(mf.docx(["HPDLP-S20 oflayn paytida tushgan hujjat", "Maxfiy"]))
EOF

step "S1 Klaviatura (Notepad)";      auto notepad "HPDLP-S1 maxfiy hisobot tayyor"; sleep 2; auto close_notepad
step "S2 Bufer (karta)"
# Parallels umumiy buferi Mac buferini VM'ga qayta yozib yuborishi mumkin — hodisa bazaga tushguncha qayta urinamiz
for i in 1 2 3; do
  vm_user "Set-Clipboard -Value 'HPDLP-S2 karta 8600 1234 5678 9012'"; sleep 8
  [ "$(sqlite3 "$STATE/test.db" "select count(*) from event where type='clipboard' and text like '%HPDLP-S2%'")" != "0" ] && break
  echo "  bufer qayta (umumiy bufer almashtirgan bo'lishi mumkin)"
done
step "S3 Veb-saytlar";               auto edge "https://example.com/"; sleep 8; auto edge "https://kun.uz/"; sleep 12
step "S4 Parol / SMS-kod maydoni";   auto edge "http://$HOST:8051/pwtest.html"; sleep 6
auto focus_html normal "HPDLP-S4 oddiy matn"; auto focus_html pw "HPDLP-PW-SECRET-77"
auto focus_html otp "731905"; auto focus_html normal " tugadi"

step "S5 Fayllar (yuklab olish, yaratish, nom o'zgartirish, o'chirish)"
vm_user "
\$dl = (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path
\$doc = [Environment]::GetFolderPath('MyDocuments')
iwr http://$HOST:8051/HPDLP-S5-yuklandi.docx -OutFile (Join-Path \$dl 'HPDLP-S5-yuklandi.docx') -UseBasicParsing
iwr http://$HOST:8051/HPDLP-S5b-jadval.xlsx -OutFile (Join-Path \$doc 'HPDLP-S5b-jadval.xlsx') -UseBasicParsing
iwr http://$HOST:8051/HPDLP-S7-telegram.docx -OutFile (Join-Path \$doc 'HPDLP-S7-telegram.docx') -UseBasicParsing
Start-Sleep 15
Rename-Item (Join-Path \$doc 'HPDLP-S5b-jadval.xlsx') 'HPDLP-S5b-nomi-ozgardi.xlsx'
Start-Sleep 6
Remove-Item (Join-Path \$doc 'HPDLP-S5b-nomi-ozgardi.xlsx')
'ok'"

step "S6 Telegram matn (Saved Messages)"; auto tg_text "HPDLP-S6 maxfiy shartnoma loyihasi tayyor"; sleep 6
step "S7 Telegram fayl (Saved Messages)"; vm_user "\$doc=[Environment]::GetFolderPath('MyDocuments'); & \$env:TEMP\\auto.ps1 tg_file (Join-Path \$doc 'HPDLP-S7-telegram.docx')"; sleep 12

step "S11 Jonli kuzatuv (panel)"; python3 "$ROOT/tests/vm/panel_actions.py" live

step "S13 Klaviatura: Notepad -> Telegram (Enter/kutishsiz)"
auto kb_split "HPDLP-S13-WORD birinchi qism Notepad" "HPDLP-S13-TG ikkinchi qism Telegram"; sleep 8; auto close_notepad

step "S8 Dastur o'rnatish (registr)"
vm_user "
\$k='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\HPDLP-S8-TestApp'
New-Item \$k -Force | Out-Null; Set-ItemProperty \$k DisplayName 'HPDLP-S8 Test Dastur'; Set-ItemProperty \$k DisplayVersion '1.0.8'; 'ok'"

step "S9 Printer qo'shish / olib tashlash"
vm_sys "
\$drv = (Get-PrinterDriver | Select-Object -First 1).Name
Add-PrinterPort -Name 'HPDLP-S9-PORT:' -ErrorAction SilentlyContinue
Add-Printer -Name 'HPDLP-S9-Printer' -DriverName \$drv -PortName 'HPDLP-S9-PORT:'
Start-Sleep 15
Remove-Printer -Name 'HPDLP-S9-Printer'; Remove-PrinterPort -Name 'HPDLP-S9-PORT:' -ErrorAction SilentlyContinue
'ok driver=' + \$drv"

step "S12 Oflayn navbat (server bloklanadi 45 s)"
vm_sys "New-NetFirewallRule -DisplayName 'HPDLP-S12-offline' -Direction Outbound -RemoteAddress $HOST -RemotePort 8050 -Protocol TCP -Action Block | Out-Null; 'blok'"
sleep 3
auto notepad "HPDLP-S12 oflayn paytida yozilgan matn"; sleep 2; auto close_notepad
sleep 40
vm_sys "Remove-NetFirewallRule -DisplayName 'HPDLP-S12-offline'; 'blok olindi'"
sleep 25

step "S18 Dastur ishga tushirildi / yopildi (Character Map)"
vm_user "\$p = Start-Process charmap -PassThru; Start-Sleep 9; Stop-Process -Id \$p.Id; 'ok'"; sleep 8

step "S14 O'chirishdan himoya (admin vazifasi) + xodim agentni o'ldiradi"
cp "$ROOT/agent/packaging/protect.ps1" "$DIST/"
vm_sys "iwr http://$HOST:8051/protect.ps1 -OutFile C:\\HPBuild\\protect.ps1 -UseBasicParsing; & C:\\HPBuild\\protect.ps1 -ExePath (Join-Path (Get-ChildItem C:\\Users -Directory | ? { Test-Path (Join-Path \$_.FullName 'HP-DLP-Test\\hp-dlp-agent.exe') } | Select -First 1).FullName 'HP-DLP-Test\\hp-dlp-agent.exe')"
sleep 25
vm_user "Get-Process hp-dlp-agent | Stop-Process -Force; 'oldirildi'"
for i in $(seq 1 12); do
  sleep 10
  # faqat foydalanuvchi sessiyasidagi agent (SYSTEM guard session 0 da — hisobga olinmaydi)
  n=$(prlctl exec "$VM" powershell -NoProfile -Command "@(Get-Process hp-dlp-agent -EA SilentlyContinue | ? SessionId -ne 0).Count" 2>/dev/null | tr -d '\r')
  echo "  jarayonlar: $n"; [ "$n" != "0" ] && break
done
sleep 15

step "S15 Xodim almashdi: kompyuter yangi xodimga o'tkaziladi"
python3 "$ROOT/tests/vm/panel_actions.py" transfer "HPDLP-S15 Yangi Xodim"
sleep 3
auto notepad "HPDLP-S15 yangi xodim yozgan matn"; sleep 8; auto close_notepad; sleep 8

step "S19 Chop etish (faylga yozuvchi printer) — guard SYSTEM jurnalidan o'qiydi"
vm_sys "
\$drv = (Get-PrinterDriver | Select-Object -First 1).Name
Add-PrinterPort -Name 'C:\\HPBuild\\hpdlp-print.prn' -ErrorAction SilentlyContinue
Add-Printer -Name 'HPDLP-S19-Printer' -DriverName \$drv -PortName 'C:\\HPBuild\\hpdlp-print.prn' -ErrorAction SilentlyContinue
'ok'"
vm_user "'HPDLP-S19 chop etish sinovi' | Out-Printer -Name 'HPDLP-S19-Printer'; 'chop etildi'"
sleep 30
vm_sys "Remove-Printer -Name 'HPDLP-S19-Printer' -ErrorAction SilentlyContinue; 'ok'"

step "S16 Ekranni bloklash (paneldan) -> bir martalik kod bilan ochish"
python3 "$ROOT/tests/vm/panel_actions.py" lock screen; sleep 10
python3 "$ROOT/tests/vm/panel_actions.py" live "$STATE/s16-lock.jpg"
cp "$STATE/unlock_code" "$STATE/s16_code"
auto unlock_code "$(cat "$STATE/unlock_code")"; sleep 8
python3 "$ROOT/tests/vm/panel_actions.py" status

step "S17 Tarmoqdan ajratish (paneldan) -> internet yopiq, DLP serveri ochiq -> paneldan ochish"
echo "  oldin:"; netprobe
python3 "$ROOT/tests/vm/panel_actions.py" lock isolate
wait_fw Block; sleep 3
echo "  ajratilgan:"; netprobe | tee "$STATE/s17-isolated.txt"
# izolyatsiya paytida ham agent hodisalari DLP serveriga yetib borishi (oynaga bog'liq bo'lmagan bufer hodisasi)
vm_user "Set-Clipboard -Value 'HPDLP-S17 izolyatsiya paytida nusxalangan'; 'ok'"; sleep 10
python3 "$ROOT/tests/vm/panel_actions.py" unlock
wait_fw Allow; sleep 3
echo "  ochilgandan keyin:"; netprobe | tee "$STATE/s17-restored.txt"

step "S20 Internet yo'q + fayl + agent o'ldirildi -> qayta ulanganda hammasi yetib keladi"
vm_sys "New-NetFirewallRule -DisplayName 'HPDLP-S20-offline' -Direction Outbound -RemoteAddress $HOST -RemotePort 8050 -Protocol TCP -Action Block | Out-Null; 'blok'"
sleep 3
auto notepad "HPDLP-S20 oflayn paytida yozildi keyin agent oldirildi"; sleep 3; auto close_notepad
vm_user "\$doc=[Environment]::GetFolderPath('MyDocuments'); iwr http://$HOST:8051/HPDLP-S20-oflayn.docx -OutFile (Join-Path \$doc 'HPDLP-S20-oflayn.docx') -UseBasicParsing; 'fayl'"
sleep 15
vm_user "@(Get-ChildItem \$env:USERPROFILE\\HP-DLP-Test\\queue\\*.item.json).Count"
vm_user "Get-Process hp-dlp-agent | ? SessionId -ne 0 | Stop-Process -Force; 'agent oldirildi'"
for i in $(seq 1 12); do
  sleep 10
  n=$(prlctl exec "$VM" powershell -NoProfile -Command "@(Get-Process hp-dlp-agent -EA SilentlyContinue | ? SessionId -ne 0).Count" 2>/dev/null | tr -d '\r')
  echo "  jarayonlar: $n"; [ "$n" != "0" ] && break
done
sleep 15
vm_sys "Remove-NetFirewallRule -DisplayName 'HPDLP-S20-offline'; 'blok olindi'"
sleep 40
vm_user "Remove-Item ([Environment]::GetFolderPath('MyDocuments') + '\\HPDLP-S20-oflayn.docx') -EA SilentlyContinue; 'ok'"

step "Tayyor. Tekshirish: python3 tests/vm/verify_db.py"
