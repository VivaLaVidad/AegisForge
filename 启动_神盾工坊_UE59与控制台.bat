@echo off
title RiftEchoes UE 5.9 Launcher
echo ========================================================================
echo  RiftEchoes / Pactbreaker - UE 5.9 Native Launcher
echo ========================================================================
echo.

if not exist "D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor.exe" (
    echo [ERROR] UnrealEditor.exe not found!
    pause
    exit /b 1
)

if not exist "D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject" (
    echo [ERROR] RiftEchoes.uproject not found!
    pause
    exit /b 1
)

echo [1/2] Checking local AI Backend (http://127.0.0.1:8080/health)...
curl.exe --noproxy "*" --max-time 2 -sf http://127.0.0.1:8080/health >nul 2>&1
if errorlevel 1 (
    echo [INFO] Starting local AI Backend window...
    start "AegisForge-AI-Backend-8080" /D "D:\Workspace\AegisForge" cmd /k "python -m uvicorn apps.forge_backend.main:app --host 127.0.0.1 --port 8080"
    timeout /t 3 /nobreak >nul
) else (
    echo [OK] Local AI Backend is already running.
)

echo.
echo [2/2] Launching Unreal Engine 5.9 with RiftEchoes.uproject...
echo       (Loading takes ~15-30 seconds; please wait for the UE 5.9 splash screen.)
start "" "D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor.exe" "D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject"

echo.
echo [DONE] Launch command sent! After UE 5.9 opens, press the green [Play] button.
echo        Keep the AegisForge-AI-Backend-8080 window open while playing.
timeout /t 5 /nobreak >nul