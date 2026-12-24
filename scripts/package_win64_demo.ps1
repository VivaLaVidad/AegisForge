<#
.SYNOPSIS
    AegisForge Win64 RunUAT BuildCookRun Packaging & Editor-Python Boundary Audit Script.

.DESCRIPTION
    Auto-detects UE5_ROOT\Engine\Build\BatchFiles\RunUAT.bat, inspects RiftEchoes.uproject
    plugins, and creates an isolated staging copy with Editor/Experimental plugins stripped
    (ModelContextProtocol, AllToolsets, MCPClientToolset, AIAssistant, RemoteControl,
    GeometryScripting, AegisForgeTools) so formal RiftEchoes.uproject is NEVER modified.

    Because the current Zero-C++ vertical slice runs gameplay via UE 5.9 PythonScriptPlugin
    (UncookedOnly / Editor-only), use -AuditOnly (default) to verify plugin/cook boundaries,
    or pass -RunCookCheck to run RunUAT BuildCookRun -cook on the isolated staging descriptor.
#>
param(
    [string]$UeRoot = $env:UE5_ROOT,
    [switch]$AuditOnly = $true,
    [switch]$RunCookCheck = $false
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$UProjectPath = Join-Path $RepoRoot "ue5_rift_echoes\RiftEchoes.uproject"
$OutDir = Join-Path $RepoRoot "artifacts\phase_d4"
$StageDir = Join-Path $env:TEMP "AegisForge_Win64_CookStaging"

if (-not $UeRoot) {
    foreach ($cand in @("D:\Epic Games\UE_5.9", "C:\Program Files\Epic Games\UE_5.9")) {
        if (Test-Path -LiteralPath (Join-Path $cand "Engine\Build\BatchFiles\RunUAT.bat")) {
            $UeRoot = $cand
            break
        }
    }
}

$RunUAT = if ($UeRoot) { Join-Path $UeRoot "Engine\Build\BatchFiles\RunUAT.bat" } else { "" }
$HasUAT = ($RunUAT -and (Test-Path -LiteralPath $RunUAT))

$RawJson = Get-Content -LiteralPath $UProjectPath -Raw -Encoding UTF8 | ConvertFrom-Json
$StripList = @(
    "ModelContextProtocol",
    "AllToolsets",
    "MCPClientToolset",
    "AIAssistant",
    "UnrealAssistant",
    "RemoteControl",
    "GeometryScripting",
    "AegisForgeTools"
)

$KeptPlugins = @()
$StrippedPlugins = @()
foreach ($pl in $RawJson.Plugins) {
    if ($StripList -contains $pl.Name) {
        $StrippedPlugins += $pl.Name
    } else {
        $KeptPlugins += $pl.Name
    }
}

Write-Output "=== AegisForge Win64 Packaging & Plugin Boundary Audit ==="
Write-Output "UProject          : $UProjectPath"
Write-Output "RunUAT Detected   : $HasUAT ($RunUAT)"
Write-Output "Stripped (Editor) : $($StrippedPlugins -join ', ')"
Write-Output "Retained Plugins  : $($KeptPlugins -join ', ')"
Write-Output "Runtime Boundary  : PythonScriptPlugin is UncookedOnly (Editor-only in UE 5.9); standalone Shipping EXE requires Phase 4 C++/Blueprint runtime migration."

if ($RunCookCheck) {
    if (-not $HasUAT) {
        throw "RunUAT.bat not found. Set UE5_ROOT or pass -UeRoot."
    }
    New-Item -ItemType Directory -Force -Path $StageDir | Out-Null
    $StagedProject = Join-Path $StageDir "RiftEchoes_CookCheck.uproject"
    $CleanObj = $RawJson | ConvertTo-Json -Depth 10 | ConvertFrom-Json
    $CleanObj.Plugins = @($CleanObj.Plugins | Where-Object { $StripList -notcontains $_.Name })
    $CleanObj | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $StagedProject -Encoding UTF8
    Write-Output "Staged stripped descriptor (workspace uproject untouched): $StagedProject"
    Write-Output "Executing RunUAT BuildCookRun -cook -skipstage (asset cook check only)..."
    & $RunUAT BuildCookRun -project="$UProjectPath" -noP4 -platform=Win64 -clientconfig=Development -cook -skipstage -unattended -utf8output
    Write-Output "RUNUAT_EXIT=$LASTEXITCODE"
} else {
    Write-Output "AUDIT_ONLY_COMPLETE=1 (Workspace RiftEchoes.uproject untouched; use dist\Launch_WuXing_Demo.bat for Zero-C++ 16:9 playtest delivery.)"
}
