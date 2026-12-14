# AegisForge V2 - D盘防爆环境加固脚本
$ErrorActionPreference = "Stop"

$dirs = @(
    "D:\EpicGames\Launcher",
    "D:\EpicGames\UE_5.5",
    "D:\DevCaches\UE5_DDC",
    "D:\DevCaches\UE5_SharedDDC",
    "D:\DevCaches\HuggingFace",
    "D:\DevCaches\ONNX_Models",
    "D:\DevData\OllamaModels",
    "D:\DevTools\Installers"
)

foreach ($d in $dirs) {
    if (-not (Test-Path $d)) {
        New-Item -ItemType Directory -Path $d -Force | Out-Null
        Write-Host "[CREATED] $d" -ForegroundColor Green
    } else {
        Write-Host "[OK] $d" -ForegroundColor Cyan
    }
}

[Environment]::SetEnvironmentVariable("UE-LocalDataCachePath", "D:\DevCaches\UE5_DDC", "User")
[Environment]::SetEnvironmentVariable("UE-SharedDataCachePath", "D:\DevCaches\UE5_SharedDDC", "User")
[Environment]::SetEnvironmentVariable("HF_HOME", "D:\DevCaches\HuggingFace", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_MODELS", "D:\DevData\OllamaModels", "User")

Write-Host "[OK] User environment variables pinned to D:\DevCaches and D:\DevData" -ForegroundColor Green
