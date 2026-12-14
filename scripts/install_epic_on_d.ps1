# AegisForge V2 - Epic Games Launcher & UE 5.5 D盘安全一键安装助手
# 用法: 右键使用 PowerShell 运行，或在终端执行:
#   powershell -ExecutionPolicy Bypass -File "D:\Workspace\AegisForge\scripts\install_epic_on_d.ps1"

$ErrorActionPreference = "Stop"

$officialUrl = "https://launcher-public-service-prod06.ol.epicgames.com/launcher/api/installer/download/EpicGamesLauncherInstaller.msi"
$installerDir = "D:\DevTools\Installers"
$targetMsi = Join-Path $installerDir "EpicGamesLauncherInstaller.msi"
$launcherInstallDir = "D:\EpicGames\Launcher"

if (-not (Test-Path $installerDir)) { New-Item -ItemType Directory -Path $installerDir -Force | Out-Null }
if (-not (Test-Path $launcherInstallDir)) { New-Item -ItemType Directory -Path $launcherInstallDir -Force | Out-Null }

# 1. 确保 D 盘环境变量已锁定（防 C 盘 11.8GB 爆盘）
& "D:\Workspace\AegisForge\scripts\setup_d_drive_env.ps1"

# 2. 自动搜索本地是否已下好官方 Epic MSI（支持迅雷/浏览器下载目录）
$searchDirs = @(
    $installerDir,
    "D:\迅雷下载",
    (Join-Path $env:USERPROFILE "Downloads")
)
$foundMsi = $null
foreach ($dir in $searchDirs) {
    if (Test-Path $dir) {
        $cand = Get-ChildItem -Path $dir -Filter "*Epic*.msi" -ErrorAction SilentlyContinue |
            Where-Object { $_.Length -ge 150MB } |
            Sort-Object LastWriteTime -Descending |
            Select-Object -First 1
        if ($cand) {
            $foundMsi = $cand.FullName
            break
        }
    }
}

# 3. 若未找到完整安装包，则检测代理是否开启；有代理则断点直下，无代理则拉起迅雷/浏览器高速下载
if (-not $foundMsi) {
    $proxyPortOpen = $false
    try {
        $tcp = New-Object System.Net.Sockets.TcpClient
        $iar = $tcp.BeginConnect("127.0.0.1", 10793, $null, $null)
        if ($iar.AsyncWaitHandle.WaitOne(800, $false) -and $tcp.Connected) {
            $proxyPortOpen = $true
        }
        $tcp.Close()
    } catch {}

    if ($proxyPortOpen -or $env:HTTPS_PROXY) {
        $proxyArg = if ($env:HTTPS_PROXY) { $env:HTTPS_PROXY } else { "http://127.0.0.1:10793" }
        Write-Host "[INFO] 检测到本地代理 ($proxyArg) 已就绪，正在高速断点下载官方 Epic 安装包至 D 盘..." -ForegroundColor Green
        curl.exe -x $proxyArg -L -C - --retry 3 -o $targetMsi $officialUrl
        if ($LASTEXITCODE -eq 0 -and (Test-Path $targetMsi) -and (Get-Item $targetMsi).Length -ge 150MB) {
            $foundMsi = $targetMsi
        }
    } else {
        Write-Host "[NOTICE] 当前未检测到本地代理 (127.0.0.1:10793)，国内直连 Epic 海外 Akamai CDN 限速约 20KB/s。" -ForegroundColor Yellow
        Write-Host "[ACTION] 建议二选一完成 251MB 官方安装包下载：" -ForegroundColor Cyan
        Write-Host "  方式 A: 打开你的代理/加速器后重新运行本脚本，将自动高速下载并装入 D:\EpicGames\Launcher"
        Write-Host "  方式 B: 使用迅雷/浏览器下载官方链接到 D:\DevTools\Installers\ 或 D:\迅雷下载\ 后再运行本脚本"
        Write-Host "  官方直链: $officialUrl" -ForegroundColor White

        $thunderExe = "D:\Thunder\Program\Thunder.exe"
        if (Test-Path $thunderExe) {
            Write-Host "[INFO] 正在为你唤起迅雷下载官方签名 MSI..." -ForegroundColor Green
            Start-Process $thunderExe -ArgumentList $officialUrl
        } else {
            Write-Host "[INFO] 正在为你用默认浏览器打开官方下载链接..." -ForegroundColor Green
            Start-Process $officialUrl
        }
        exit 0
    }
}

# 4. 校验 Epic Games 官方数字签名，严防非官方篡改包
Write-Host "[INFO] 检测到安装包: $foundMsi" -ForegroundColor Cyan
$sig = Get-AuthenticodeSignature -FilePath $foundMsi
if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "Epic Games") {
    Write-Host ("[WARN] 数字签名校验状态: {0} | 签署方: {1}" -f $sig.Status, $sig.SignerCertificate.Subject) -ForegroundColor Yellow
    Write-Host "请确认安装包来自 store.epicgames.com 官方渠道再继续。" -ForegroundColor Red
    exit 1
}
Write-Host "[OK] Epic Games 官方数字签名校验通过！" -ForegroundColor Green

# 5. 提权安装至 D:\EpicGames\Launcher（零侵占 C 盘）
$logFile = Join-Path $installerDir "epic_install.log"
Write-Host "[INFO] 正在启动 Windows 提权安装至 $launcherInstallDir ..." -ForegroundColor Green
Start-Process msiexec.exe -Verb RunAs -Wait -ArgumentList "/i `"$foundMsi`" TARGETDIR=`"$launcherInstallDir`" INSTALLDIR=`"$launcherInstallDir`" /passive /norestart /L*v `"$logFile`""

$exeCandidates = @(
    "D:\EpicGames\Launcher\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe",
    "D:\EpicGames\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe"
)
$launcherExe = $exeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($launcherExe) {
    Write-Host "[OK] Epic Games Launcher 已安装至 D 盘: $launcherExe" -ForegroundColor Green
    Write-Host ""
    Write-Host "=== 接下来在弹出的 Epic Launcher 中安装 UE 5.5（34GB 精简三步清单）===" -ForegroundColor Cyan
    Write-Host "1. 登录你的 Epic 账号并同意 Unreal Engine EULA；"
    Write-Host "2. 左侧点击 [虚幻引擎] -> [库] -> 点击引擎版本旁 [+] -> 选择 5.5 -> [安装]；"
    Write-Host "3. 安装路径务必改为: D:\EpicGames\UE_5.5"
    Write-Host "4. 点击 [选项]: 保留核心组件与模板，【取消勾选】Android / iOS / Linux 与 用于调试的编辑器符号 (省 75GB!)。"
    Start-Process $launcherExe
} else {
    Write-Host "[WARN] 未在预期 D 盘路径检测到 EpicGamesLauncher.exe，请查看安装日志: $logFile" -ForegroundColor Yellow
}
