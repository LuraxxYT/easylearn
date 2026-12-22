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

set "INSTALL_DIR=%~dp0"
for %%I in ("%INSTALL_DIR%.") do set "INSTALL_DIR=%%~fI"
if exist "%INSTALL_DIR%\.git" (
  echo Updating existing EasyLearn checkout...
  git -C "%INSTALL_DIR%" pull --ff-only
  if errorlevel 1 (echo Git update failed. & pause & exit /b 1)
) else (
  echo ERROR: This worker.bat must be placed inside the EasyLearn project folder.
  echo Expected project files and the .git folder beside worker.bat.
  pause
  exit /b 1
)

cd /d "%INSTALL_DIR%"
if exist ".worker-venv\Scripts\python.exe" (
  echo Reusing existing Python environment...
) else (
  echo Creating Python environment...
  py -3.11 -m venv .worker-venv
  if errorlevel 1 (echo Could not create Python environment. & pause & exit /b 1)
  ".worker-venv\Scripts\python.exe" -m pip install --upgrade pip
  if errorlevel 1 (echo pip upgrade failed. & pause & exit /b 1)
  ".worker-venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (echo Dependency installation failed. & pause & exit /b 1)
)
echo.
echo Windows Android virtualization check:
powershell -NoProfile -ExecutionPolicy Bypass -Command "$f=Get-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -ErrorAction SilentlyContinue; $cs=Get-CimInstance Win32_ComputerSystem; $cpu=Get-CimInstance Win32_Processor | Select-Object -First 1; Write-Host ('WHPX: '+$(if($f){$f.State}else{'not detected'})); if($cs.HypervisorPresent){Write-Host 'CPU virtualization: YES - Hyper-V hypervisor is running.'} elseif($cpu.VirtualizationFirmwareEnabled){Write-Host 'CPU virtualization: YES - firmware virtualization is enabled.'} else {Write-Host 'CPU virtualization: UNKNOWN - firmware flag is inconclusive; not reported as FALSE.'}"
echo The setup script enables WHPX when possible and requests a restart if needed.
echo.

set /p "EL_MASTER_URL=PRIVATE Master URL via Tailscale (example http://100.x.y.z:8000): "
set /p "EL_NODE_ID=Node ID from Admin Panel: "
set /p "EL_NODE_TOKEN=One-time node token from Admin Panel: "
if not defined EL_MASTER_URL (echo Master URL is required. & pause & exit /b 1)
if not defined EL_NODE_ID (echo Node ID is required. & pause & exit /b 1)
if not defined EL_NODE_TOKEN (echo Node token is required. & pause & exit /b 1)

set "EL_VM_DRIVER=android-emulator"
set "EL_ANDROID_SDK_ROOT=%LOCALAPPDATA%\Android\Sdk"
echo.
echo EasyLearn uses the Windows Android Emulator (WHPX), not Docker or Linux.
echo On first Android boot, EasyLearn installs Aurora Store as the only extra app.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "worker\setup-android-emulator.ps1" -SdkRoot "%EL_ANDROID_SDK_ROOT%"
if errorlevel 1 (echo Android Emulator setup failed. & pause & exit /b 1)
set /p "EL_STREAM_PUBLIC_URL=Browser-accessible ws-scrcpy-web panel URL (example http://localhost:8001): "
if not defined EL_STREAM_PUBLIC_URL set "EL_STREAM_PUBLIC_URL=http://localhost:8001"
echo.
echo Browser streaming will use the separately installed ws-scrcpy-web panel.
echo No separate streaming login is needed when panel login is disabled. Keep ws-scrcpy-web running.
echo The panel URL must be reachable from each browser that uses EasyLearn.
echo Keep this window open while this worker is online.
echo.
".worker-venv\Scripts\python.exe" worker\agent.py
pause
