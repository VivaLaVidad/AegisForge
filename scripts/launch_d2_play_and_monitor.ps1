param([string]$UeRoot = $env:UE5_ROOT, [int]$Port = 8765)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $UeRoot) { $UeRoot = "D:\Epic Games\UE_5.9" }
$editor = Join-Path $UeRoot "Engine\Binaries\Win64\UnrealEditor.exe"
if (-not (Test-Path -LiteralPath $editor)) { throw "找不到 UE 5.9，请指定 -UeRoot。" }
if (Get-Process UnrealEditor,UnrealEditor-Cmd -ErrorAction SilentlyContinue) { throw "已有 Unreal 编辑器运行，请先关闭现有编辑器，避免重复占用显存。" }
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { throw "端口 $Port 已被占用，请指定 -Port。" }
$python = (Get-Command python -ErrorAction Stop).Source
$env:AEGISFORGE_RELEASE_CHANNEL = "phase15"
$env:AEGISFORGE_STARTUP_PY_SCRIPT = Join-Path $root "ue5_rift_echoes\Tools\phase_d2_player_start.py"
Start-Process -FilePath $python -ArgumentList "-m uvicorn apps.forge_backend.main:app --host 127.0.0.1 --port $Port --lifespan off" -WorkingDirectory $root -WindowStyle Hidden
$project = Join-Path $root "ue5_rift_echoes\RiftEchoes.uproject"
Start-Process -FilePath $editor -ArgumentList "`"$project`" /Game/RiftTable/Maps/L_LanruoCourtyard_VS -d3d12 -windowed -ResX=1600 -ResY=900 -nosplash -nop4"
$ready = $false
for ($i=0; $i -lt 60; $i++) {
    try { Invoke-WebRequest "http://127.0.0.1:$Port/monitor" -UseBasicParsing -TimeoutSec 2 | Out-Null; $ready=$true; break } catch { Start-Sleep -Seconds 1 }
}
if ($ready) { Start-Process "http://127.0.0.1:$Port/monitor" } else { Write-Warning "看板未就绪，请检查端口与 Python 环境。" }
