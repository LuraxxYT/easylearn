param(
  [string]$SdkRoot = "$env:LOCALAPPDATA\Android\Sdk"
)
$ErrorActionPreference = "Stop"
$ToolsVersion = "15859902"
$ToolsUrl = "https://dl.google.com/android/repository/commandlinetools-win-$($ToolsVersion)_latest.zip"
$ToolsSha256 = "90AE805D20434428BFFCB699C290860F19BB5F66A67E6B330067E3DE801FB04A"
Write-Host "EasyLearn: Windows Android Emulator setup" -ForegroundColor Cyan
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "winget fehlt. Installiere zuerst Microsoft App Installer." }
New-Item -ItemType Directory -Force -Path $SdkRoot | Out-Null
$sdkmanager = Join-Path $SdkRoot "cmdline-tools\latest\bin\sdkmanager.bat"
if (-not (Test-Path $sdkmanager)) {
  $zip = Join-Path $env:TEMP "easylearn-commandlinetools-$ToolsVersion.zip"
  $extract = Join-Path $env:TEMP "easylearn-commandlinetools-$ToolsVersion"
  Write-Host "Lade offizielle Android Command-line Tools herunter..."
  Invoke-WebRequest -Uri $ToolsUrl -OutFile $zip
  $actual = (Get-FileHash -Path $zip -Algorithm SHA256).Hash
  if ($actual -ne $ToolsSha256) { Remove-Item $zip -Force; throw "SHA-256-Prüfung der Android Command-line Tools fehlgeschlagen." }
  if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }
  Expand-Archive -Path $zip -DestinationPath $extract -Force
  $source = Join-Path $extract "cmdline-tools"
  $destination = Join-Path $SdkRoot "cmdline-tools\latest"
  New-Item -ItemType Directory -Force -Path $destination | Out-Null
  Copy-Item -Path (Join-Path $source "*") -Destination $destination -Recurse -Force
  Remove-Item $zip -Force
}
if (-not (Test-Path $sdkmanager)) { throw "sdkmanager konnte nicht eingerichtet werden: $sdkmanager" }
$env:ANDROID_SDK_ROOT = $SdkRoot
$env:ANDROID_HOME = $SdkRoot
Write-Host "Akzeptiere Android SDK-Lizenzen..."
1..100 | ForEach-Object { "y" } | & $sdkmanager "--sdk_root=$SdkRoot" --licenses
if ($LASTEXITCODE -ne 0) { throw "Android SDK-Lizenzen konnten nicht bestätigt werden." }
Write-Host "Installiere Emulator, ADB, Build-Tools und Android 35 Google APIs..."
& $sdkmanager "--sdk_root=$SdkRoot" "platform-tools" "emulator" "build-tools;35.0.0" "system-images;android-35;google_apis;x86_64"
if ($LASTEXITCODE -ne 0) { throw "Android SDK-Pakete konnten nicht installiert werden." }
$feature = Get-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -ErrorAction SilentlyContinue
if ($feature -and $feature.State -ne "Enabled") {
  $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
  $principal = [Security.Principal.WindowsPrincipal]::new($identity)
  if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All -NoRestart | Out-Null
    throw "Windows-Hypervisorplattform wurde aktiviert. Starte Windows jetzt neu und führe worker.bat danach erneut aus."
  } else {
    throw "Windows-Hypervisorplattform fehlt. Starte worker.bat als Administrator, damit EasyLearn sie aktivieren kann, und starte Windows danach neu."
  }
}
$accel = Join-Path $SdkRoot "emulator\emulator.exe"
if (Test-Path $accel) {
  Write-Host "Prüfe Hardwarebeschleunigung..."
  & $accel -accel-check
  if ($LASTEXITCODE -ne 0) {
    throw "WHPX ist nicht einsatzbereit. Aktiviere CPU-Virtualisierung im BIOS, starte Windows neu und prüfe emulator -accel-check."
  }
}
try {
  $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
  $principal = [Security.Principal.WindowsPrincipal]::new($identity)
  if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    foreach ($rule in @(
      @{Name="EasyLearn Android WebRTC TCP"; Protocol="TCP"; Port="8081"},
      @{Name="EasyLearn Android WebRTC UDP"; Protocol="UDP"; Port="51200-51210"}
    )) {
      if (-not (Get-NetFirewallRule -DisplayName $rule.Name -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName $rule.Name -Direction Inbound -Action Allow -Protocol $rule.Protocol -LocalPort $rule.Port -Profile Private,Domain | Out-Null
      }
    }
  } else {
    Write-Warning "Worker nicht als Administrator gestartet. Falls andere Geräte nicht verbinden können, Firewall-Regeln für TCP 8081 und UDP 51200-51210 hinzufügen."
  }
} catch { Write-Warning "Firewall-Regeln konnten nicht automatisch gesetzt werden: $($_.Exception.Message)" }
Write-Host "Android SDK ist bereit: $SdkRoot" -ForegroundColor Green
