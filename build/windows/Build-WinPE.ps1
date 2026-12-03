<#
.SYNOPSIS
  Builds FreshFlash-PE.iso (AI Preboot Fresh Flash Recovery, WinPE side) from Microsoft's free Windows ADK + WinPE add-on.

.DESCRIPTION
  The ISO is only a small bootstrapper: WinPE plus the optional components FreshFlash
  needs, and a startnet.cmd that finds the USB drive and runs <USB>\FreshFlash\launch.cmd.
  The agent, model and tools stay on the USB drive, so updating them never needs a rebuild.

.EXAMPLE
  # From an elevated PowerShell:
  .\Build-WinPE.ps1
  .\Build-WinPE.ps1 -DriversDir C:\Drivers\NIC -WiFi
#>
[CmdletBinding()]
param(
    [string]$WorkDir   = "C:\FF_Build",
    [string]$IsoPath   = "C:\FF_Build\FreshFlash-PE.iso",
    [string]$Language  = "en-us",
    [string]$DriversDir,          # optional folder of .inf drivers to bake in
    [switch]$WiFi,                # add WinPE-WiFi-Package (untested combination)
    [string]$AdkRoot   = "${env:ProgramFiles(x86)}\Windows Kits\10\Assessment and Deployment Kit"
)

$ErrorActionPreference = "Stop"

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# --- Preconditions ------------------------------------------------------------
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run this script from an elevated (Administrator) PowerShell."
}
$envBat = Join-Path $AdkRoot "Deployment Tools\DandISetEnv.bat"
$ocDir  = Join-Path $AdkRoot "Windows Preinstallation Environment\amd64\WinPE_OCs"
if (-not (Test-Path $envBat)) { throw "Windows ADK not found at $AdkRoot (install ADK + Deployment Tools)." }
if (-not (Test-Path $ocDir))  { throw "WinPE add-on not found ($ocDir). Install the WinPE add-on for your ADK." }

$peDir = Join-Path $WorkDir "pe"
$mount = Join-Path $peDir "mount"
$wim   = Join-Path $peDir "media\sources\boot.wim"

# --- 1. Fresh WinPE working copy ------------------------------------------------
Step "Creating WinPE working copy in $peDir"
if (Test-Path $mount) { & dism.exe /Unmount-Image /MountDir:$mount /Discard 2>$null | Out-Null }
if (Test-Path $peDir) { Remove-Item $peDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null
cmd.exe /c "call `"$envBat`" && copype amd64 `"$peDir`"" | Out-Host
if (-not (Test-Path $wim)) { throw "copype did not produce $wim" }

# --- 2. Mount -------------------------------------------------------------------
Step "Mounting boot.wim"
& dism.exe /Mount-Image /ImageFile:$wim /Index:1 /MountDir:$mount | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Mount failed ($LASTEXITCODE)" }

try {
    # --- 3. Optional components, in dependency order ------------------------------
    # WMI -> NetFX -> Scripting -> PowerShell -> StorageWMI / DismCmdlets
    $ocs = @("WinPE-WMI", "WinPE-NetFX", "WinPE-Scripting", "WinPE-PowerShell",
             "WinPE-StorageWMI", "WinPE-DismCmdlets", "WinPE-SecureStartup", "WinPE-EnhancedStorage")
    if ($WiFi) { $ocs += "WinPE-WiFi-Package" }

    foreach ($oc in $ocs) {
        Step "Adding $oc"
        $cab  = Join-Path $ocDir "$oc.cab"
        $lang = Join-Path $ocDir "$Language\$($oc)_$Language.cab"
        if (-not (Test-Path $cab)) { Write-Warning "$oc not in this ADK, skipping"; continue }
        & dism.exe /Image:$mount /Add-Package /PackagePath:$cab | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Failed adding $oc ($LASTEXITCODE)" }
        if (Test-Path $lang) { & dism.exe /Image:$mount /Add-Package /PackagePath:$lang | Out-Null }
    }

    # --- 4. Drivers ------------------------------------------------------------------
    if ($DriversDir) {
        Step "Injecting drivers from $DriversDir"
        & dism.exe /Image:$mount /Add-Driver /Driver:$DriversDir /Recurse | Out-Host
    }

    # --- 5. Startup script -------------------------------------------------------------
    Step "Writing startnet.cmd"
    $startnet = @'
@echo off
wpeinit
rem High performance power plan so the model runs at full CPU speed
powercfg /s 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c >nul 2>&1
title AI Preboot Fresh Flash Recovery
echo Searching for the FreshFlash drive...
for %%d in (C D E F G H I J K L M N O P Q R S T U V W Y Z) do (
  if exist %%d:\FreshFlash\launch.cmd (
    %%d:
    cd \FreshFlash
    call %%d:\FreshFlash\launch.cmd
    goto :done
  )
)
echo FreshFlash drive not found. Plug it in, then run  ^<letter^>:\FreshFlash\launch.cmd
:done
'@
    Set-Content -Path (Join-Path $mount "Windows\System32\startnet.cmd") -Value $startnet -Encoding ASCII

    $commit = $true
}
catch {
    Write-Warning $_
    $commit = $false
}
finally {
    Step "Unmounting ($(if ($commit) {'commit'} else {'discard'}))"
    $mode = if ($commit) { "/Commit" } else { "/Discard" }
    & dism.exe /Unmount-Image /MountDir:$mount $mode | Out-Host
}
if (-not $commit) { throw "Build failed; image discarded." }

# --- 6. ISO --------------------------------------------------------------------------
Step "Creating ISO $IsoPath"
if (Test-Path $IsoPath) { Remove-Item $IsoPath -Force }
cmd.exe /c "call `"$envBat`" && MakeWinPEMedia /ISO `"$peDir`" `"$IsoPath`"" | Out-Host
if (-not (Test-Path $IsoPath)) { throw "MakeWinPEMedia did not create the ISO." }

Write-Host "`nDone: $IsoPath" -ForegroundColor Green
Write-Host "Copy it to the USB stick's Boot folder (or pass it to prepare_drive.py --iso-pe)."
