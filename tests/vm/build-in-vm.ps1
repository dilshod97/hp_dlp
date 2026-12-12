# HP DLP agent exe'ni Windows VM ICHIDA qurish — GitHub Actions'dagi build bilan bir xil sozlamalar.
# GitHub artifact'ini olib bo'lmaganda ishlatiladi (tests/vm/start-test-server.sh fayllarni :8051 da tarqatadi).
#
#   powershell -ExecutionPolicy Bypass -File build-in-vm.ps1 -Src http://10.211.55.2:8051/agent-src.zip
param(
  [string]$Src = "http://10.211.55.2:8051/agent-src.zip",
  [string]$Out = "C:\HPBuild"
)
# "Continue": PowerShell 5 native dasturning stderr'ini (PyInstaller INFO loglari) xato deb hisoblamasin.
# Xatolar $LASTEXITCODE orqali tekshiriladi.
$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
New-Item -ItemType Directory -Force $Out | Out-Null
Set-Location $Out

# 1. Python 3.11 x64 (CI bilan bir xil). ARM64 Windows'da x64 emulyatsiyada ishlaydi.
$py = "C:\Py311\python.exe"
if (-not (Test-Path $py)) {
  Write-Host "Python 3.11 o'rnatilmoqda..."
  Invoke-WebRequest https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe -OutFile python-setup.exe
  Start-Process .\python-setup.exe -Wait -ArgumentList "/quiet InstallAllUsers=1 TargetDir=C:\Py311 PrependPath=0 Include_test=0 Include_launcher=0"
}
& $py --version

# 2. Manba kodi (Mac'dagi commit qilingan HEAD)
Remove-Item -Recurse -Force "$Out\agent" -ErrorAction SilentlyContinue
Invoke-WebRequest $Src -OutFile agent-src.zip
Expand-Archive agent-src.zip -DestinationPath "$Out\agent" -Force
Set-Location "$Out\agent"

# 3. Kutubxonalar + PyInstaller
& $py -m venv "$Out\venv"
$vpy = "$Out\venv\Scripts\python.exe"
& $vpy -m pip install --upgrade pip -q
& $vpy -m pip install -q -r requirements.txt -r requirements-windows.txt pyinstaller
if ($LASTEXITCODE -ne 0) { throw "pip install xato" }

# 4. Exe — .github/workflows/ci.yml dagi bilan aynan bir xil bayroqlar.
#    release_pubkey.txt bo'lsa (vendor reliz kaliti, ochiq qismi) — exe ichiga joylanadi: avtomatik yangilanish yoqiladi
$extra = @()
if (Test-Path "release_pubkey.txt") { $extra += @("--add-data", "release_pubkey.txt;."); Write-Host "Reliz ochiq kaliti joylanadi" }
& $vpy -m PyInstaller --onefile --name hp-dlp-agent --noconsole `
  --hidden-import win32timezone `
  --collect-submodules pynput `
  --collect-submodules watchdog `
  --collect-submodules uiautomation `
  --collect-all comtypes `
  --add-data "config.example.json;." `
  @extra `
  main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller xato" }
Copy-Item "$Out\agent\dist\hp-dlp-agent.exe" "$Out\hp-dlp-agent.exe" -Force
Get-Item "$Out\hp-dlp-agent.exe" | Select-Object FullName, Length
Write-Host "TAYYOR"
