# Cross-Machine Portable Launcher for 《聊斋志异·五行铸剑》 (UE 5.9 + rel_p15)
param(
    [string]$Channel = "phase15",
    [switch]$SkipUE5
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$UeProject = Join-Path $RepoRoot "ue5_rift_echoes\RiftEchoes.uproject"

$UeCandidates = @(
    $env:UE5_ROOT,
    "D:\Epic Games\UE_5.9",
    "C:\Program Files\Epic Games\UE_5.9"
) | Where-Object { $_ -and (Test-Path (Join-Path $_ "Engine\Binaries\Win64\UnrealEditor.exe")) }

$UeEditor = if ($UeCandidates) { Join-Path $UeCandidates[0] "Engine\Binaries\Win64\UnrealEditor.exe" } else { $null }
$env:AEGISFORGE_RELEASE_CHANNEL = $Channel

Write-Host "=== 《聊斋志异·五行铸剑》 UE 5.9 Launcher (Channel=$Channel) ===" -ForegroundColor Cyan
if (-not $SkipUE5) {
    if ($UeEditor) {
        Start-Process $UeEditor -ArgumentList "`"$UeProject`" /Game/RiftTable/Maps/L_LanruoCourtyard_VS -ResX=1600 -ResY=900 -windowed -nosplash -nop4"
    } else {
        Write-Warning "UnrealEditor.exe not found. Set `$env:UE5_ROOT to your UE 5.9 installation directory."
    }
}
