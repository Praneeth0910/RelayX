[CmdletBinding()]
param(
    [string[]]$Labels = @('A', 'B', 'C')
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

. (Join-Path $PSScriptRoot 'common.ps1')
Import-RelayXEnv
Assert-RelayXTmsApiKeyPresent

$experimentsRoot = Get-RelayXExperimentsRoot
$pythonExe = Get-RelayXPython

$cliArgs = @(
    '-m', 'lib.inspect_shipments',
    '--store-path', (Join-Path $experimentsRoot 'local\synthetic_shipments.json'),
    '--raw-dir', (Join-Path $experimentsRoot 'evidence\raw'),
    '--rate-limit-state', (Join-Path $experimentsRoot 'local\rate_limit_state.json')
)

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
