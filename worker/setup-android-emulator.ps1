param(
  [string]$SdkRoot = "$env:LOCALAPPDATA\Android\Sdk"
)
$ErrorActionPreference = "Stop"
Write-Host "EasyLearn: Windows Android Emulator setup" -ForegroundColor Cyan
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "winget fehlt. Installiere zuerst Microsoft App Installer." }
if (-not (Test-Path $SdkRoot)) { New-Item -ItemType Directory -Force -Path $SdkRoot | Out-Null }
$sdkmanager = Join-Path $SdkRoot "cmdline-tools\latest\bin\sdkmanager.bat"
if (-not (Test-Path $sdkmanager)) {
  Write-Host "Android Studio wird installiert. Danach im SDK Manager die Android SDK Command-line Tools (latest) installieren." -ForegroundColor Yellow
  winget install --id Google.AndroidStudio -e --accept-package-agreements --accept-source-agreements
  if ($LASTEXITCODE -ne 0) { throw "Android Studio Installation fehlgeschlagen." }
}
if (-not (Test-Path $sdkmanager)) {
  throw "sdkmanager.bat fehlt: $sdkmanager. Starte Android Studio einmal, öffne More Actions > SDK Manager > SDK Tools und installiere Android SDK Command-line Tools (latest). Danach dieses Skript erneut starten."
}
$env:ANDROID_SDK_ROOT = $SdkRoot
$env:ANDROID_HOME = $SdkRoot
Write-Host "Akzeptiere Android SDK-Lizenzen..."
1..80 | ForEach-Object { "y" } | & $sdkmanager "--sdk_root=$SdkRoot" --licenses
if ($LASTEXITCODE -ne 0) { throw "Android SDK-Lizenzen konnten nicht bestätigt werden." }
Write-Host "Installiere Emulator, ADB und Android 35 Play Store System-Image..."
& $sdkmanager "--sdk_root=$SdkRoot" "platform-tools" "emulator" "system-images;android-35;google_apis_playstore;x86_64"
if ($LASTEXITCODE -ne 0) { throw "Android SDK-Pakete konnten nicht installiert werden." }
Write-Host "Android SDK ist bereit: $SdkRoot" -ForegroundColor Green
