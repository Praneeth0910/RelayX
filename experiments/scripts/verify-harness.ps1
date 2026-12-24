[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

. (Join-Path $PSScriptRoot 'common.ps1')

$experimentsRoot = Get-RelayXExperimentsRoot
$pythonExe = Get-RelayXPython

Write-Host "Using Python: $pythonExe"
Write-Host "Running static linter (lint_harness.py)..."
& $pythonExe (Join-Path $PSScriptRoot 'lint_harness.py') --experiments-root $experimentsRoot
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$pytestDirs = @()

$proxyTestsDir = Join-Path $experimentsRoot 'fault-proxy\tests'
if (Test-Path -LiteralPath $proxyTestsDir -PathType Container) {
    $proxyTestFiles = @(Get-ChildItem -LiteralPath $proxyTestsDir -Filter 'test_*.py' -File)
    if ($proxyTestFiles.Count -gt 0) {
        Write-Host "Running unittest for fault-proxy..."
        & $pythonExe -m unittest discover -s $proxyTestsDir -p 'test_*.py' -v
        if ($LASTEXITCODE -ne 0) {
            exit $LASTEXITCODE
        }
        $pytestDirs += $proxyTestsDir
    }
}

$scriptsTestsDir = Join-Path $experimentsRoot 'scripts\tests'
if (Test-Path -LiteralPath $scriptsTestsDir -PathType Container) {
    $scriptTestFiles = @(Get-ChildItem -LiteralPath $scriptsTestsDir -Filter 'test_*.py' -File)
    if ($scriptTestFiles.Count -gt 0) {
        Write-Host "Running unittest for scripts..."
        & $pythonExe -m unittest discover -s $scriptsTestsDir -p 'test_*.py' -v
        if ($LASTEXITCODE -ne 0) {
            exit $LASTEXITCODE
        }
        $pytestDirs += $scriptsTestsDir
    }
}

if ($pytestDirs.Count -gt 0) {
    $prevPref = $ErrorActionPreference
    $hasPytest = $false
    try {
        $ErrorActionPreference = 'Continue'
        & $pythonExe -c "import pytest" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $hasPytest = $true
        }
    }
    finally {
        $ErrorActionPreference = $prevPref
    }
    if ($hasPytest) {
        Write-Host "Running pytest verification..."
        & $pythonExe -m pytest @pytestDirs -v
        if ($LASTEXITCODE -ne 0) {
            exit $LASTEXITCODE
        }
    }
    else {
        Write-Host "pytest not installed for $pythonExe; unittest suite passed."
    }
}

Write-Host "Harness verification passed cleanly (zero live TMS calls)."
exit 0
