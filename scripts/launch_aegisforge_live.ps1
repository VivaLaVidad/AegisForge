# 1-Click Live Launcher: FastAPI (:8080) + Playable 5x7 Console (/play) + UE 5.9 RiftEchoes 3D Editor!
param(
    [switch]$SkipUE5
)

$ErrorActionPreference = "Stop"
$RepoRoot = "D:\Workspace\AegisForge"
$UeEditor = "D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor.exe"
$UeProject = "D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject"

Write-Host "================ AegisForge V3.0 Live Dual-End Launcher ================" -ForegroundColor Cyan
Write-Host "  1. ForgeHub FastAPI + /play Web Console : http://127.0.0.1:8080/play" -ForegroundColor Yellow
Write-Host "  2. UE 5.9 Native MCP Server             : http://127.0.0.1:8000/mcp" -ForegroundColor Yellow
Write-Host "  3. UE 5.9 Remote Control Live Sync      : http://127.0.0.1:30010" -ForegroundColor Yellow
Write-Host "========================================================================" -ForegroundColor Cyan

# Start FastAPI on :8080 in a dedicated console window
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$RepoRoot'; python -m uvicorn apps.forge_backend.main:app --host 127.0.0.1 --port 8080"

Start-Sleep -Seconds 2
Start-Process "http://127.0.0.1:8080/play"

if (-not $SkipUE5) {
    if (Test-Path $UeEditor) {
        Write-Host "[UE 5.9] Launching RiftEchoes.uproject -> L_CopperForge_5x7..." -ForegroundColor Green
        Start-Process $UeEditor -ArgumentList "`"$UeProject`""
    } else {
        Write-Warning "UnrealEditor.exe not found at $UeEditor"
    }
}
