[CmdletBinding()]
param(
    [switch]$ConfirmLiveWrites,
    [switch]$Overwrite,
    [string[]]$Labels = @('A', 'B', 'C'),
    [string]$ReasonCode = 'FUTURE_DELIVERY_REQUESTED',
    [string]$Language = 'en'
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if (-not $ConfirmLiveWrites) {
    Write-Error "Refusing live TMS writes without -ConfirmLiveWrites."
    exit 2
}

. (Join-Path $PSScriptRoot 'common.ps1')
Import-RelayXEnv
Assert-RelayXTmsApiKeyPresent

$experimentsRoot = Get-RelayXExperimentsRoot
$pythonExe = Get-RelayXPython

$cliArgs = @(
    '-m', 'lib.prep_shipments',
    '--confirm-live-writes',
    '--reason-code', $ReasonCode,
    '--language', $Language,
    '--store-path', (Join-Path $experimentsRoot 'local\synthetic_shipments.json'),
    '--raw-dir', (Join-Path $experimentsRoot 'evidence\raw'),
    '--rate-limit-state', (Join-Path $experimentsRoot 'local\rate_limit_state.json')
)

if ($Overwrite) {
    $cliArgs += '--overwrite'
}
if ($Labels.Count -gt 0) {
    $cliArgs += '--labels'
    foreach ($lbl in $Labels) {
        $cliArgs += $lbl
    }
}

$prevPythonPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = $PSScriptRoot
    & $pythonExe @cliArgs
    exit $LASTEXITCODE
}
finally {
    $env:PYTHONPATH = $prevPythonPath
}
