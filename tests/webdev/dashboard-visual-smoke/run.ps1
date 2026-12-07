# run.ps1 - Validate and execute the deterministic Along Dashboard visual smoke scenario.
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-visual-smoke/run.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-visual-smoke/run.ps1 -Headed -Check C1
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/webdev/dashboard-visual-smoke/run.ps1 -KeepEvidence testing/smoke-evidence

param(
    [switch]$Headed,
    [switch]$Simulate,
    [string[]]$Check = @(),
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
    if ($Headed) { $runArgs += "--headed" }
    if ($Simulate) { $runArgs += "--simulate" }
    foreach ($chk in $Check) {
        if ($chk -and $chk.Trim()) {
            $runArgs += @("--check", $chk.Trim())
        }
    }
    if ($KeepEvidence) { $runArgs += @("--keep-evidence", $KeepEvidence) }

    Invoke-AlongCli -CliArgs $runArgs
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
