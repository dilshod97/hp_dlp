#!/usr/bin/env bash
# HP DLP — Mac'dagi Parallels Windows VM bilan to'liq sinov uchun server.
#
#   tests/vm/start-test-server.sh [VM_HOST_IP]
#
# Nima qiladi:
#   1. Parallels tarmog'idagi Mac manzilini topadi (odatda 10.211.55.2). Server FAQAT shu
#      manzilga bog'lanadi — ofis/uy Wi-Fi tarmog'iga ochilmaydi (VM'dagi Telegram yozishmalari
#      tashqariga chiqmasin).
#   2. Kuchli tasodifiy sirlarni bir marta yaratadi: ~/.hp-dlp-vmtest/secrets.env (repoda emas).
#   3. Toza sinov bazasi bilan backend'ni :8050 da ishga tushiradi.
#   4. :8051 da VM uchun fayllar: hp-dlp-agent.exe, config.json, setup.ps1.
#   5. Panelni :5182 da ochadi (http://localhost:5182).
# Ctrl+C — hammasi to'xtaydi. Baza saqlanadi; tozalash uchun: KEEP_DB=0.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
STATE="${HP_VMTEST_DIR:-$HOME/.hp-dlp-vmtest}"
DIST="$STATE/dist"
RUN_ID="${RUN_ID:-48828534516}"          # sinovdan o'tgan exe shu CI run'dan olinadi
mkdir -p "$DIST" "$STATE/media"
chmod 700 "$STATE"

# --- 1. Parallels tarmog'idagi Mac IP ---
IP="${1:-}"
if [ -z "$IP" ]; then
  IP="$(ifconfig | awk '/inet (10\.211\.55|10\.37\.129)\./{print $2; exit}')"
fi
if [ -z "$IP" ]; then
  echo "Parallels tarmog'i topilmadi. Windows VM'ni ishga tushiring va qayta urinib ko'ring"
  echo "yoki IP'ni qo'lda bering: $0 10.211.55.2"
  exit 1
fi

# --- 2. Sirlar ---
if [ ! -f "$STATE/secrets.env" ]; then
  umask 077
  cat > "$STATE/secrets.env" <<EOF
SECRET_KEY=$(openssl rand -hex 32)
AGENT_API_KEY=$(openssl rand -hex 24)
ADMIN_PASSWORD=Vm$(openssl rand -hex 6)Test1
EOF
fi
# shellcheck disable=SC1091
source "$STATE/secrets.env"

# --- 3. Exe (GitHub Actions'da haqiqiy Windows'da sinovdan o'tgan) ---
if [ ! -f "$DIST/hp-dlp-agent.exe" ]; then
  echo "Exe yuklanmoqda (CI run $RUN_ID)..."
  if ! gh run download "$RUN_ID" -R dilshod97/hp_dlp -n hp-dlp-agent-exe-tested -D "$DIST"; then
    echo "GitHub'dan exe olinmadi — VM ichida qurish uchun manba tayyorlanadi (tests/vm/build-in-vm.ps1)."
  fi
fi
# VM ichida qurish uchun: ishchi nusxadagi agent kodi (commit qilinmagan tuzatishlar ham) + build skripti
rm -f "$DIST/agent-src.zip"
(cd "$ROOT/agent" && zip -qr "$DIST/agent-src.zip" . -x '*.log' '*.log.*' '.agent_uid' '*__pycache__*' 'tests/*' '.tg_seen*' 'config.json' '.venv/*' 'dist/*' 'build/*' '*.spec' '.running*' '.lock.json*' 'queue/*')
cp "$ROOT/tests/vm/build-in-vm.ps1" "$DIST/"
# Sinov vendor reliz kaliti (bo'lsa): ochiq qismi exe ichiga joylanadi, server reliz imzosini tekshiradi
if [ -f "$STATE/vendor_keys/public.b64" ]; then
  cp "$STATE/vendor_keys/public.b64" "$STATE/release_pubkey.txt"
  (cd "$STATE" && zip -qj "$DIST/agent-src.zip" release_pubkey.txt)
  export RELEASE_PUBKEY="$(cat "$STATE/vendor_keys/public.b64")"
fi

cat > "$DIST/config.json" <<EOF
{
  "server_url": "http://$IP:8050",
  "api_key": "$AGENT_API_KEY",
  "full_name": "Sinov xodim (Windows VM)",
  "poll_interval_sec": 5,
  "screenshot_interval_sec": 60,
  "enabled_collectors": ["active_window", "keyboard", "usb", "printer", "software", "clipboard",
                         "file_monitor", "web", "telegram", "files", "screenshot", "process", "session"]
}
EOF

cat > "$DIST/setup.ps1" <<EOF
# HP DLP sinov agenti — Windows VM ichida PowerShell'da:
#   iwr http://$IP:8051/setup.ps1 -UseBasicParsing | iex
\$ErrorActionPreference = 'Stop'
\$d = "\$env:USERPROFILE\\HP-DLP-Test"
New-Item -ItemType Directory -Force \$d | Out-Null
# faqat shu papkadagi agent (SYSTEM guard'ni oddiy foydalanuvchi to'xtata olmaydi — skript yiqilmasin)
Get-Process hp-dlp-agent -ErrorAction SilentlyContinue | ? { \$_.Path -like "\$d*" } | Stop-Process -Force -ErrorAction SilentlyContinue
# Jarayon o'chgach Windows exe faylini bir zum band ushlab turadi — qayta urinamiz
# Himoya vazifasi agentni darhol qayta yoqib exe'ni qulflashi mumkin — avtoyangilagich kabi: ishlab turgan exe
# nomini o'zgartirib (Windows bunga ruxsat beradi), yangisini joyiga qo'yamiz
\$exe = "\$d\\hp-dlp-agent.exe"
if (Test-Path \$exe) { Remove-Item "\$exe.old-*" -Force -EA SilentlyContinue; Rename-Item \$exe ("hp-dlp-agent.exe.old-" + (Get-Date -Format HHmmss)) -EA SilentlyContinue }
if (Test-Path C:\\HPBuild\\hp-dlp-agent.exe) {   # VM ichida qurilgan (build-in-vm.ps1)
  Copy-Item C:\\HPBuild\\hp-dlp-agent.exe \$exe -Force
} else {
  Invoke-WebRequest http://$IP:8051/hp-dlp-agent.exe -OutFile \$exe -UseBasicParsing
}
Get-Process hp-dlp-agent -ErrorAction SilentlyContinue | ? { \$_.Path -like "\$d*" } | Stop-Process -Force -ErrorAction SilentlyContinue
Invoke-WebRequest http://$IP:8051/config.json      -OutFile "\$d\\config.json"      -UseBasicParsing
Start-Process "\$d\\hp-dlp-agent.exe" -WorkingDirectory \$d
Start-Sleep 5
if (Get-Process hp-dlp-agent -ErrorAction SilentlyContinue) {
  Write-Host "HP DLP agent ishga tushdi: \$d" -ForegroundColor Green
} else {
  Write-Host "Agent ishga tushmadi. Antivirus (Defender) to'xtatgan bo'lishi mumkin — bu ham sinov natijasi." -ForegroundColor Yellow
}
EOF

# --- 4. Ishga tushirish ---
[ "${KEEP_DB:-1}" = "0" ] && rm -rf "$STATE/test.db" "$STATE/media"
mkdir -p "$STATE/media"
pids=()
cleanup() { kill "${pids[@]}" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

(cd "$ROOT/backend" && source .venv/bin/activate && \
  HP_ENV=dev DATABASE_URL="sqlite:///$STATE/test.db" MEDIA_DIR="$STATE/media" RELEASE_PUBKEY="${RELEASE_PUBKEY:-}" \
  SECRET_KEY="$SECRET_KEY" AGENT_API_KEY="$AGENT_API_KEY" \
  ADMIN_USERNAME=admin ADMIN_PASSWORD="$ADMIN_PASSWORD" LICENSE_FILE=/nonexistent \
  CORS_ORIGINS="http://localhost:5182,http://127.0.0.1:5182" \
  exec uvicorn app.main:app --host "$IP" --port 8050 --log-level warning) &
pids+=($!)

(cd "$DIST" && exec python3 -m http.server 8051 --bind "$IP") >/dev/null 2>&1 &
pids+=($!)

(cd "$ROOT/frontend" && VITE_API_BASE="http://$IP:8050" exec npm run dev -- --port 5182 --strictPort) >/dev/null 2>&1 &
pids+=($!)

echo
echo "=== HP DLP VM sinov serveri ==="
echo "Backend:  http://$IP:8050   (faqat Parallels tarmog'ida)"
echo "Panel:    http://localhost:5182   login: admin   parol: $STATE/secrets.env dagi ADMIN_PASSWORD"
echo "Windows VM ichida PowerShell:"
echo "  iwr http://$IP:8051/setup.ps1 -UseBasicParsing | iex"
echo
wait
