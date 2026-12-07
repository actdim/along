# run.ps1 - Launch dual-mode interactive Along Dashboard HUD demo (interactive --headed by default, or -Headless / -Simulate).
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-interactive-hud/run.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-interactive-hud/run.ps1 -Simulate
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-interactive-hud/run.ps1 -Headless

param(
    [switch]$Headless,
    [switch]$Simulate,
    [string]$KeepEvidence = ""
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$AlongExec = Join-Path $RepoRoot "scripts\along_exec.py"
$ScenarioFile = Join-Path $PSScriptRoot "scenario.yaml"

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

Push-Location $RepoRoot
try {
    Invoke-AlongCli -CliArgs @("webdev", "validate", $ScenarioFile, "--strict")
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    $runArgs = @("webdev", "run", $ScenarioFile)
    if (-not $Headless) { $runArgs += "--headed" }
    if ($Simulate) { $runArgs += "--simulate" }
    if ($KeepEvidence) { $runArgs += @("--keep-evidence", $KeepEvidence) }

    Invoke-AlongCli -CliArgs $runArgs
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
