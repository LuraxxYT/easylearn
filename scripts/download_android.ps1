$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$base = "https://downloads.sourceforge.net/project/blissos-dev/Official/BlissOS20/Vanilla/BlissOS-v20.2-x86_64_tablet-OFFICIAL-vanilla-DesktopAlpha-2026120418"
$file = "BlissOS-v20.2-x86_64_tablet-OFFICIAL-vanilla-DesktopAlpha-2026120418.iso"
$sidecar = "$file.sha256sum"
$expectedSidecarHash = "23f497261ba8278c7ce494afe68e7b54eab93a849777d58a5836a999d6e1dde0"
$targetDir = "E:\EasyLearn\VMs\images"
$target = Join-Path $targetDir $file
$tmpSidecar = Join-Path $targetDir "$sidecar.download"
$tmpIso = "$target.download"

New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
$statusPath = Join-Path $targetDir "android-image-status.json"
function Set-Status($state, $message) {
    @{ state=$state; message=$message; updated=(Get-Date).ToString("o") } |
        ConvertTo-Json | Set-Content -Encoding UTF8 $statusPath
}

try {
    Set-Status "downloading-checksum" "Lade und prüfe die veröffentlichte SHA-256-Prüfsummendatei."
    Invoke-WebRequest -Uri "$base/$sidecar/download" -OutFile $tmpSidecar -UseBasicParsing
    $sidecarHash = (Get-FileHash -Algorithm SHA256 $tmpSidecar).Hash.ToLowerInvariant()
    if ($sidecarHash -ne $expectedSidecarHash) { throw "Die Prüfsummendatei stimmt nicht mit dem fest hinterlegten Hash überein." }
    $line = Get-Content $tmpSidecar | Where-Object { $_ -match '^[0-9a-fA-F]{64}\s+\*?.+\.iso$' } | Select-Object -First 1
    if (-not $line) { throw "Die Prüfsummendatei enthält keinen gültigen ISO-SHA-256-Eintrag." }
    $expectedIsoHash = ($line -split '\s+')[0].ToLowerInvariant()

    if (Test-Path $target) {
        $existingHash = (Get-FileHash -Algorithm SHA256 $target).Hash.ToLowerInvariant()
        if ($existingHash -eq $expectedIsoHash) {
            Set-Status "ready" "Das vorhandene BlissOS-Testimage wurde erfolgreich verifiziert."
            exit 0
        }
        Remove-Item $target -Force
    }

    Set-Status "downloading" "Lade das BlissOS 20.2 Desktop Alpha ISO herunter (mehrere GB)."
    Invoke-WebRequest -Uri "$base/$file/download" -OutFile $tmpIso -UseBasicParsing
    Set-Status "verifying" "Prüfe SHA-256 der heruntergeladenen ISO."
    $actualIsoHash = (Get-FileHash -Algorithm SHA256 $tmpIso).Hash.ToLowerInvariant()
    if ($actualIsoHash -ne $expectedIsoHash) { throw "ISO SHA-256 stimmt nicht. Die Datei wird verworfen." }
    Move-Item $tmpIso $target -Force
    Set-Status "ready" "ISO erfolgreich heruntergeladen und SHA-256 geprüft: $target"
}
catch {
    if (Test-Path $tmpIso) { Remove-Item $tmpIso -Force -ErrorAction SilentlyContinue }
    Set-Status "error" $_.Exception.Message
    throw
}
finally {
    if (Test-Path $tmpSidecar) { Remove-Item $tmpSidecar -Force -ErrorAction SilentlyContinue }
}
