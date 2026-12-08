# compile.ps1 - Compile Dashboard Markdown checklist into a strictly validated WebDev scenario via universal pipeline orchestrator.
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-visual-smoke/compile.ps1 -DryRun
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-visual-smoke/compile.ps1 -Model provider/model
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-visual-smoke/compile.ps1 -OutFile tests/webdev/dashboard-visual-smoke/scenario.yaml -Run

param(
    [string]$Runtime = "",
    [string]$Model = "",
    [string]$Effort = "",
    [string]$OutFile = "",
    [switch]$DryRun,
    [switch]$Run
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$AlongExec = Join-Path $RepoRoot "scripts\along_exec.py"
$PipelineFile = Join-Path $PSScriptRoot "pipeline.yaml"

function Invoke-AlongCli {
    param([string[]]$CliArgs)
    if (Test-Path $AlongExec) {
        $py = Get-Command python -ErrorAction SilentlyContinue
        if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
        if ($py) {
            & $py.Source $AlongExec @CliArgs
            return
        }
        $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
        if ($pyLauncher) {
            & $pyLauncher.Source -3 $AlongExec @CliArgs
            return
        }
    }
    $alongCmd = Get-Command along -ErrorAction SilentlyContinue
    if ($alongCmd) {
        & $alongCmd.Source @CliArgs
        return
    }
    throw "Could not locate Python with scripts/along_exec.py or global 'along' on PATH."
}

$targetScenario = if ($OutFile) { $OutFile } else { "testing/dashboard-visual-smoke/scenario.yaml" }

$pipeArgs = @("orchestrate", "pipeline", $PipelineFile)
if ($Runtime) { $pipeArgs += @("--runtime", $Runtime) }
if ($Model) { $pipeArgs += @("--model", $Model) }
if ($Effort) { $pipeArgs += @("--effort", $Effort) }
if ($OutFile) { $pipeArgs += @("--set", "out_scenario=$OutFile") }
if ($DryRun) { $pipeArgs += "--dry-run" }

Push-Location $RepoRoot
try {
    Invoke-AlongCli -CliArgs $pipeArgs
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    if ($Run) {
        if ($DryRun) {
            Write-Host "-> [DryRun] Would execute: along webdev run $targetScenario"
        } else {
            Invoke-AlongCli -CliArgs @("webdev", "run", $targetScenario)
            exit $LASTEXITCODE
        }
    }
} finally {
    Pop-Location
}

exit 0
