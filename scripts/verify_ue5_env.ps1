# AegisForge V2 - 本机硬件适配与 UE5 安装状态一键体检脚本
$ErrorActionPreference = "Continue"

Write-Host "================ AegisForge V2 Local Readiness Audit ================" -ForegroundColor Cyan

$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$os = Get-CimInstance Win32_OperatingSystem
$totalRam = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
$freeRam = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
Write-Host ("CPU  : {0} ({1}C/{2}T)" -f $cpu.Name.Trim(), $cpu.NumberOfCores, $cpu.NumberOfLogicalProcessors)
Write-Host ("RAM  : Total={0} GB | Free={1} GB" -f $totalRam, $freeRam)

$gpuLine = nvidia-smi --query-gpu=name,driver_version,memory.total,memory.free --format=csv,noheader 2>$null
if ($gpuLine) { Write-Host ("GPU  : {0}" -f $gpuLine.Trim()) }

foreach ($drv in @("C", "D")) {
    $d = Get-PSDrive -Name $drv -ErrorAction SilentlyContinue
    if ($d) {
        Write-Host ("DISK : {0}:\ Free={1} GB" -f $drv, [math]::Round($d.Free / 1GB, 2))
    }
}

$ddc = [Environment]::GetEnvironmentVariable("UE-LocalDataCachePath", "User")
Write-Host ("ENV  : UE-LocalDataCachePath = {0}" -f $ddc)

$wslPath = Join-Path $env:USERPROFILE ".wslconfig"
Write-Host ("WSL2 : .wslconfig exists = {0}" -f (Test-Path $wslPath))

$launcherPaths = @(
    "D:\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe",
    "D:\EpicGames\Launcher\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe",
    "D:\EpicGames\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe",
    "C:\Program Files (x86)\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe"
)
$foundLauncher = $launcherPaths | Where-Object { Test-Path $_ } | Select-Object -First 1
Write-Host ("EPIC : Launcher = {0}" -f $(if ($foundLauncher) { $foundLauncher } else { "NOT INSTALLED YET" }))

$uePaths = @(
    "D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor.exe",
    "D:\EpicGames\UE_5.9\Engine\Binaries\Win64\UnrealEditor.exe",
    "D:\EpicGames\UE_5.5\Engine\Binaries\Win64\UnrealEditor.exe",
    "D:\EpicGames\UE_5.4\Engine\Binaries\Win64\UnrealEditor.exe"
)
$foundUE = $uePaths | Where-Object { Test-Path $_ } | Select-Object -First 1
Write-Host ("UE5  : UnrealEditor = {0}" -f $(if ($foundUE) { $foundUE } else { "PENDING EPIC LAUNCHER DOWNLOAD TO D:\Epic Games\UE_5.9" }))
Write-Host "=====================================================================" -ForegroundColor Cyan
