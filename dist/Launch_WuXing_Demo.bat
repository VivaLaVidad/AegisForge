@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul

REM ============================================================================
REM  AegisForge — 《聊斋志异·五行铸剑》 Portable 16:9 Live Demo + Brain Monitor
REM  Zero hardcoded paths: resolves repo root via %~dp0.. and auto-detects UE5_ROOT
REM ============================================================================

for %%I in ("%~dp0..") do set "REPO_ROOT=%%~fI"
set "PROJECT_FILE=%REPO_ROOT%\ue5_rift_echoes\RiftEchoes.uproject"
set "STARTUP_PY=%REPO_ROOT%\ue5_rift_echoes\Tools\phase_d2_player_start.py"
set "MONITOR_PORT=8765"

if not defined UE5_ROOT (
    if exist "D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor.exe" (
        set "UE5_ROOT=D:\Epic Games\UE_5.9"
    ) else if exist "C:\Program Files\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor.exe" (
        set "UE5_ROOT=C:\Program Files\Epic Games\UE_5.9"
    )
)

set "UE_EDITOR=%UE5_ROOT%\Engine\Binaries\Win64\UnrealEditor.exe"
if not exist "%UE_EDITOR%" (
    echo [ERROR] Unreal Engine 5.9 not found. Set UE5_ROOT before running this launcher.
    pause
    exit /b 1
)

if not exist "%PROJECT_FILE%" (
    echo [ERROR] Project file missing: "%PROJECT_FILE%"
    pause
    exit /b 1
)

tasklist /FI "IMAGENAME eq UnrealEditor.exe" 2>nul | find /I "UnrealEditor.exe" >nul
if not errorlevel 1 (
    echo [WARN] UnrealEditor.exe is already running. Close it first to preserve 6GB VRAM headroom.
    pause
    exit /b 1
)

echo [1/3] Starting AegisForge Brain Monitor on http://127.0.0.1:%MONITOR_PORT%/monitor ...
start "AegisForge Brain Monitor" /MIN cmd /c "cd /d "%REPO_ROOT%" && python -m uvicorn apps.forge_backend.main:app --host 127.0.0.1 --port %MONITOR_PORT% --lifespan off"

echo [2/3] Launching UE 5.9 16:9 Live Play (L_LanruoCourtyard_VS, channel=phase15) ...
set "AEGISFORGE_RELEASE_CHANNEL=phase15"
set "AEGISFORGE_STARTUP_PY_SCRIPT=%STARTUP_PY%"
start "" "%UE_EDITOR%" "%PROJECT_FILE%" /Game/RiftTable/Maps/L_LanruoCourtyard_VS -d3d12 -windowed -ResX=1600 -ResY=900 -nosplash -nop4

echo [3/3] Opening Brain Monitor in default browser ...
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:%MONITOR_PORT%/monitor"

echo [OK] AegisForge Live Demo launched successfully.
endlocal
