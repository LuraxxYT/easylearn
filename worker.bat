@echo off
setlocal EnableExtensions
title EasyLearn Worker Installer
cd /d "%~dp0"

echo.
echo ==========================================
echo          EasyLearn Worker Setup
echo ==========================================
echo.

where winget >nul 2>nul
if errorlevel 1 (
  echo ERROR: winget is missing. Install Microsoft App Installer first.
  pause
  exit /b 1
)

where py >nul 2>nul
if errorlevel 1 (
  echo Installing Python 3.11...
  winget install --id Python.Python.3.11 -e --source winget --accept-package-agreements --accept-source-agreements
  if errorlevel 1 (echo Python installation failed. & pause & exit /b 1)
)
where git >nul 2>nul
if errorlevel 1 (
  echo Installing Git...
  winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements
  if exist "%ProgramFiles%\Git\cmd\git.exe" set "PATH=%ProgramFiles%\Git\cmd;%PATH%"
)
where git >nul 2>nul
if errorlevel 1 (
  echo Git was installed or updated. Close this window and run worker.bat again.
  pause
  exit /b 1
)
where py >nul 2>nul
if errorlevel 1 (
  echo Python was installed or updated. Close this window and run worker.bat again.
  pause
  exit /b 1
)

set "INSTALL_DIR=%USERPROFILE%\EasyLearn"
if exist "%INSTALL_DIR%\.git" (
  echo Updating existing EasyLearn checkout...
  git -C "%INSTALL_DIR%" pull --ff-only
  if errorlevel 1 (echo Git update failed. & pause & exit /b 1)
) else (
  echo Downloading EasyLearn from GitHub...
  git clone https://github.com/LuraxxYT/easylearn.git "%INSTALL_DIR%"
  if errorlevel 1 (echo Git clone failed. & pause & exit /b 1)
)

cd /d "%INSTALL_DIR%"
echo Creating Python environment...
py -3.11 -m venv .venv
if errorlevel 1 (echo Could not create Python environment. & pause & exit /b 1)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (echo pip upgrade failed. & pause & exit /b 1)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (echo Dependency installation failed. & pause & exit /b 1)

echo.
echo Windows virtualization check:
powershell -NoProfile -ExecutionPolicy Bypass -Command "$f=Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All -ErrorAction SilentlyContinue; if($f){Write-Host ('Hyper-V: '+$f.State)}else{Write-Host 'Hyper-V is not available on this Windows edition.'}; Get-CimInstance Win32_Processor | Select-Object -ExpandProperty VirtualizationFirmwareEnabled"
echo.
echo Note: the current EasyLearn worker has telemetry and stop hooks only.
echo The Android VM create/boot driver is not implemented yet.
echo.

set /p "EL_MASTER_URL=Master URL (example http://100.93.177.6:8000): "
set /p "EL_NODE_ID=Node ID from Admin Panel: "
set /p "EL_NODE_TOKEN=One-time node token from Admin Panel: "
if not defined EL_MASTER_URL (echo Master URL is required. & pause & exit /b 1)
if not defined EL_NODE_ID (echo Node ID is required. & pause & exit /b 1)
if not defined EL_NODE_TOKEN (echo Node token is required. & pause & exit /b 1)

set "EL_VM_DRIVER=none"
echo.
echo Driver is set to none because no tested VM provisioning adapter exists yet.
echo Do not set hyperv until the matching VM adapter has been implemented and tested.
echo Starting worker. Keep this window open.
echo.
".venv\Scripts\python.exe" worker\agent.py
pause
