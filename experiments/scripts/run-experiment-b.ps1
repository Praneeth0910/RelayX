[CmdletBinding()]
param(
    [switch]$ConfirmLiveWrites,
    [string]$Date = '',
    [ValidateSet('morning', 'afternoon', 'evening')]
    [string]$Slot1 = 'morning',
    [ValidateSet('morning', 'afternoon', 'evening')]
    [string]$Slot2 = 'evening',
    [string]$IdempotencyKey = '',
    [string]$Label = 'B'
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
    '-m', 'lib.exp_b',
    '--confirm-live-writes',
    '--evidence-dir', (Join-Path $experimentsRoot 'evidence\experiment-b'),
    '--store-path', (Join-Path $experimentsRoot 'local\synthetic_shipments.json'),
    '--raw-dir', (Join-Path $experimentsRoot 'evidence\raw'),
    '--rate-limit-state', (Join-Path $experimentsRoot 'local\rate_limit_state.json'),
    '--slot-1', $Slot1,
    '--slot-2', $Slot2,
    '--label', $Label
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
