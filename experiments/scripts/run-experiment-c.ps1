[CmdletBinding()]
param(
    [switch]$ConfirmLiveWrites,
    [string]$Date = '',
    [ValidateSet('morning', 'afternoon', 'evening')]
    [string]$Slot = 'afternoon',
    [string]$IdempotencyKey = '',
    [string]$Label = 'C',
    [double]$BarrierTimeoutSec = 30.0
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
    '-m', 'lib.exp_c',
    '--confirm-live-writes',
    '--evidence-dir', (Join-Path $experimentsRoot 'evidence\experiment-c'),
    '--store-path', (Join-Path $experimentsRoot 'local\synthetic_shipments.json'),
    '--raw-dir', (Join-Path $experimentsRoot 'evidence\raw'),
    '--rate-limit-state', (Join-Path $experimentsRoot 'local\rate_limit_state.json'),
    '--slot', $Slot,
    '--label', $Label,
    '--barrier-timeout-sec', "$BarrierTimeoutSec"
)

if (-not [string]::IsNullOrWhiteSpace($Date)) {
    $cliArgs += @('--date', $Date)
}
if (-not [string]::IsNullOrWhiteSpace($IdempotencyKey)) {
    $cliArgs += @('--idempotency-key', $IdempotencyKey)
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
