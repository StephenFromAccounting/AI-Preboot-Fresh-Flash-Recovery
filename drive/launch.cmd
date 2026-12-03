@echo off
rem AI Preboot Fresh Flash Recovery - Windows / WinPE launcher.
rem Lives at <USB>\FreshFlash\launch.cmd. Started by startnet.cmd in WinPE, or double-click on
rem a working Windows PC (opens the browser interface there).
setlocal
set "FF=%~dp0"

rem 1. Extra drivers dropped into <USB>\Drivers\windows (network, Wi-Fi, NVMe/RAID).
if exist "%FF%..\Drivers\windows" (
  echo [boot] Loading drivers...
  for /r "%FF%..\Drivers\windows" %%i in (*.inf) do drvload "%%i" >nul 2>&1
)

rem 2. Optional Wi-Fi (image built with -WiFi). Exported profile in config\wifi.xml,
rem    its profile name in config\wifi_name.txt.
if exist "%FF%config\wifi.xml" (
  netsh wlan add profile filename="%FF%config\wifi.xml" >nul 2>&1
  if exist "%FF%config\wifi_name.txt" (
    set /p WIFI=<"%FF%config\wifi_name.txt"
    call netsh wlan connect name="%%WIFI%%" >nul 2>&1
  )
)

rem 3. Start with the drive's own Python.
set "PY=%FF%runtime\python-windows\python.exe"
if not exist "%PY%" (
  echo [boot] Python runtime missing: %PY%
  echo [boot] Run prepare_drive.py again - see docs\SETUP.md
  goto :eof
)
"%PY%" "%FF%app\freshflash.py" %*
if errorlevel 1 pause
