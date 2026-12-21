@echo off
setlocal EnableExtensions EnableDelayedExpansion
title EasyLearn Master Installer
cd /d "%~dp0"

echo.
echo ==========================================
echo          EasyLearn Master Setup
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
  echo Git was installed or updated. Close this window and run master.bat again.
  pause
  exit /b 1
)

where py >nul 2>nul
if errorlevel 1 (
  echo Python was installed or updated. Close this window and run master.bat again.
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
if not exist "E:\" (
  echo ERROR: The master requires drive E: for VM storage.
  echo Connect or create the E: drive, then run this file again.
  pause
  exit /b 1
)
if not exist "E:\EasyLearn\VMs" mkdir "E:\EasyLearn\VMs"

echo Creating Python environment...
py -3.11 -m venv .venv
if errorlevel 1 (echo Could not create Python environment. & pause & exit /b 1)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (echo pip upgrade failed. & pause & exit /b 1)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (echo Dependency installation failed. & pause & exit /b 1)

echo.
echo Checking Windows virtualization support...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$cs=Get-CimInstance Win32_ComputerSystem; $cpu=Get-CimInstance Win32_Processor | Select-Object -First 1; $hv=Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All -ErrorAction SilentlyContinue; Write-Host ('Hyper-V feature: '+$(if($hv){$hv.State}else{'not detected'})); if($cs.HypervisorPresent){Write-Host 'CPU virtualization: YES - Hyper-V hypervisor is running.'} elseif($cpu.VirtualizationFirmwareEnabled){Write-Host 'CPU virtualization: YES - firmware virtualization is enabled.'} else {Write-Host 'CPU virtualization: UNKNOWN - Windows did not confirm it; this is not reported as FALSE.'}"
echo.
echo Configuring Tailscale access to the master API...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$r=Get-NetFirewallRule -DisplayName 'EasyLearn Tailscale Master' -ErrorAction SilentlyContinue; if(-not $r){$a='advfirewall firewall add rule name="EasyLearn Tailscale Master" dir=in action=allow protocol=TCP localport=8000 remoteip=100.64.0.0/10'; $p=Start-Process -FilePath netsh.exe -ArgumentList $a -Verb RunAs -Wait -PassThru; if($p.ExitCode -ne 0){Write-Host 'ERROR: Could not create the Tailscale firewall rule.'; exit 1}}; Write-Host 'Tailscale firewall rule is ready.'; if(Get-Command tailscale -ErrorAction SilentlyContinue){$ip=(& tailscale ip -4 | Select-Object -First 1); if($ip){Write-Host ('Open EasyLearn at http://'+$ip+':8000/')}} else {Write-Host 'Tailscale CLI not found; use this PC Tailscale IPv4 address with port 8000.'}"
if errorlevel 1 (echo Tailscale firewall setup failed. & pause & exit /b 1)
echo.
echo The master API listens on all network interfaces. Access is allowed from your Tailscale network only.
echo The local Windows worker uses worker.bat and the Hyper-V adapter.
echo.

if not exist "data" mkdir "data"
if not exist "data\app_secret.txt" (
  echo Generating a new application secret...
  for /f %%S in ('powershell -NoProfile -Command "[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(48))"') do set "EL_APP_SECRET=%%S"
  if not defined EL_APP_SECRET (echo ERROR: Could not generate EL_APP_SECRET. & pause & exit /b 1)
  >"data\app_secret.txt" echo !EL_APP_SECRET!
) else (
  for /f "usebackq delims=" %%S in ("data\app_secret.txt") do set "EL_APP_SECRET=%%S"
)
if not defined EL_APP_SECRET (
  echo ERROR: data\app_secret.txt is empty or could not be read.
  pause
  exit /b 1
)
if not "!EL_APP_SECRET:~31,1!"=="" (
  echo Application secret loaded successfully.
) else (
  echo ERROR: EL_APP_SECRET is shorter than 32 characters.
  pause
  exit /b 1
)
if not exist "data\easylearn.db" (
  set /p "EL_ADMIN_PASSWORD=Create the initial EasyLearn admin password: "
  if not defined EL_ADMIN_PASSWORD (
    echo Admin password cannot be empty.
    pause
    exit /b 1
  )
)
set "EL_VM_DRIVER=none"
set "EL_MASTER_URL=http://127.0.0.1:8000"

echo.
echo Starting EasyLearn master at http://127.0.0.1:8000
echo Keep this window open while the master is running.
echo After opening the admin panel, register the master node.
echo Then run worker.bat on this same machine using its master node token.
echo.
".venv\Scripts\python.exe" -m uvicorn easylearn.main:app --host 0.0.0.0 --port 8000
pause
