$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$StockPath = Join-Path $Root "backup\DPKB_ONIONITE_87_ANSI_V28_stock.bin"
$StockUrl = "https://fwupdate.darkproject.eu/GSKY/bin/DPKB_ONIONITE_87_ANSI_V28_20250429_171132.bin"
$StockSha = "730AB85AAFF79E3DB5829A3D6156C36C6BB9253ABF2DD94E698D8CE8EF46FFB8"

New-Item -ItemType Directory -Force -Path (Split-Path -Parent $StockPath) | Out-Null

function Get-Sha256Hex([string]$Path) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $fs = [System.IO.File]::OpenRead($Path)
        try {
            $hashBytes = $sha.ComputeHash($fs)
        } finally {
            $fs.Dispose()
        }
        return ([System.BitConverter]::ToString($hashBytes) -replace "-", "").ToUpperInvariant()
    } finally {
        $sha.Dispose()
    }
}

$NeedDownload = $true
if (Test-Path $StockPath) {
    $ActualSha = Get-Sha256Hex $StockPath
    if ($ActualSha -eq $StockSha) {
        $NeedDownload = $false
        Write-Host "Stock V28 firmware verified ($ActualSha)"
    }
}

if ($NeedDownload) {
    Write-Host "Downloading official Dark Project Onionite V28 stock firmware..."
    Invoke-WebRequest -Uri $StockUrl -OutFile $StockPath -UseBasicParsing
    $ActualSha = Get-Sha256Hex $StockPath
    if ($ActualSha -ne $StockSha) {
        throw "Downloaded stock firmware SHA-256 mismatch: expected $StockSha, got $ActualSha"
    }
}

Write-Host "Building RAM-direct RGB patch..."
python firmware/build_patch.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Verifying patch invariants (0 Flash writes)..."
python firmware/verify_patch.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Stop-Process -Name "OnioniteRGB" -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 300

Write-Host "Building standalone OnioniteRGB.exe with PyInstaller..."
python -m PyInstaller --noconfirm --clean OnioniteRGB.spec
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$BuiltExe = Join-Path $Root "dist\OnioniteRGB.exe"
$TargetExe = Join-Path $Root "OnioniteRGB.exe"
Copy-Item -Path $BuiltExe -Destination $TargetExe -Force

$ArchiveList = python -m PyInstaller.utils.cliutils.archive_viewer -r -b $TargetExe 2>&1 | Out-String
if ($LASTEXITCODE -ne 0) {
    throw "Failed to inspect built OnioniteRGB.exe archive"
}
if ($ArchiveList -match "keyboard_state_backup\.json") {
    throw "Privacy guard failed: keyboard_state_backup.json was unexpectedly bundled into OnioniteRGB.exe"
}
if (($ArchiveList -notmatch "DPKB_ONIONITE_87_ANSI_V28_stock\.bin") -or ($ArchiveList -notmatch "onionite_v28_ram_direct\.bin")) {
    throw "Missing required firmware binaries inside OnioniteRGB.exe"
}

Write-Host "Build completed and archive verified clean: $TargetExe"
