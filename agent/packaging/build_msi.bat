@echo off
REM HP DLP agent -> perMachine MSI (WiX v4/v5), GPO/SCCM bilan tarqatish uchun.
REM Avval build_exe.bat ishlatilган bo'lishi kerak (..\dist\hp-dlp-agent.exe).
REM WiX kerak:  dotnet tool install --global wix --version 5.0.2
REM
REM Foydalanish:
REM   build_msi.bat http://SERVER_IP:8001 AGENT_API_KEY
REM     1-arg: server_url (agent shu backendga ulanadi)
REM     2-arg: api_key   (serverdagi AGENT_API_KEY bilan bir xil)
REM   Argsiz: ..\dist\config.json mavjud bo'lsa o'sha ishlatiladi.
REM Natija: agent\packaging\hp-dlp-agent.msi

cd /d %~dp0
setlocal

where wix >nul 2>nul || (
  echo WiX topilmadi. O'rnating:  dotnet tool install --global wix --version 5.0.2
  exit /b 1
)
if not exist ..\dist\hp-dlp-agent.exe (
  echo ..\dist\hp-dlp-agent.exe yo'q. Avval build_exe.bat ni ishlating.
  exit /b 1
)

REM --- config.json: argumentlardan yoki mavjudidan ---
if not "%~1"=="" (
  if "%~2"=="" ( echo Ikkinchi argument api_key kerak. & exit /b 1 )
  echo config.json yasalmoqda: server_url=%~1
  > ..\dist\config.json echo {
  >> ..\dist\config.json echo   "server_url": "%~1",
  >> ..\dist\config.json echo   "api_key": "%~2",
  >> ..\dist\config.json echo   "enabled_collectors": ["active_window","keyboard","usb","printer","software","clipboard","file_monitor","web","telegram","files","screenshot","process","session"]
  >> ..\dist\config.json echo }
) else (
  if not exist ..\dist\config.json (
    echo ..\dist\config.json yo'q va argument berilmadi.
    echo Foydalanish: build_msi.bat http://SERVER_IP:8001 AGENT_API_KEY
    exit /b 1
  )
  echo Mavjud ..\dist\config.json ishlatiladi.
)

wix build product.wxs -o hp-dlp-agent.msi || exit /b 1
echo TAYYOR: %cd%\hp-dlp-agent.msi
echo GPO: Computer Configuration ^> Software Settings ^> Software installation ^> shu .msi
endlocal
