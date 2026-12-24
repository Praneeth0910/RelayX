[CmdletBinding()]
param(
    [switch]$ConfirmLiveWrites,
    [switch]$AuthorizeRetry,
    [string]$ProxyUrl = 'http://127.0.0.1:18080',
    [string]$ProofDir = '',
    [string]$Date = '',
    [ValidateSet('morning', 'afternoon', 'evening')]
    [string]$Slot = 'morning',
    [string]$IdempotencyKey = '',
    [string]$Label = 'A'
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

if ([string]::IsNullOrWhiteSpace($ProofDir)) {
    $ProofDir = Join-Path $experimentsRoot 'evidence\raw\proxy-proofs'
}

$cliArgs = @(
    '-m', 'lib.exp_a',
    '--confirm-live-writes',
    '--proxy-url', $ProxyUrl,
    '--proof-dir', $ProofDir,
    '--evidence-dir', (Join-Path $experimentsRoot 'evidence\experiment-a'),
    '--store-path', (Join-Path $experimentsRoot 'local\synthetic_shipments.json'),
    '--raw-dir', (Join-Path $experimentsRoot 'evidence\raw'),
    '--rate-limit-state', (Join-Path $experimentsRoot 'local\rate_limit_state.json'),
    '--slot', $Slot,
    '--label', $Label
)

if ($AuthorizeRetry) {
    $cliArgs += '--authorize-retry'
}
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
