# Run UE 5.9 Headless Commandlet Verification for AegisForge V3.0
param(
    [string]$ChamberId = "CHM_CopperForge_01",
    [switch]$VerifyOnly
)

$ErrorActionPreference = "Stop"
$UeCmd = "D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
$Project = "D:/Workspace/AegisForge/ue5_rift_echoes/RiftEchoes.uproject"
# IMPORTANT: Use forward slashes so UE 5.9 -ExecutePythonScript does not parse '\ue5' as a Unicode escape!
$Script = "D:/Workspace/AegisForge/ue5_rift_echoes/Tools/ue59_headless_chamber_pipeline.py"
$OutFile = "D:/Workspace/AegisForge/data/ue59_headless_receipt.json"

if (-not (Test-Path $UeCmd)) {
    throw "UnrealEditor-Cmd.exe not found at $UeCmd"
}

$pyArgs = "$Script --chamber $ChamberId --out $OutFile"
if ($VerifyOnly) {
    $pyArgs = "$pyArgs --verify-only"
}

Write-Host "[AegisForge] Launching UE 5.9 headless verification..." -ForegroundColor Cyan
& $UeCmd $Project "-ExecutePythonScript=$pyArgs" -unattended -nopause -nosplash -nullrhi -stdout -FullStdOutLogOutput -SCCProvider=None
$exitCode = $LASTEXITCODE
Write-Host "[AegisForge] UnrealEditor-Cmd exited with code $exitCode" -ForegroundColor Yellow

if (Test-Path $OutFile) {
    Write-Host "[AegisForge] Receipt written to $OutFile :" -ForegroundColor Green
    Get-Content $OutFile -Raw
}
exit $exitCode
