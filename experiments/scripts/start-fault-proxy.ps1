[CmdletBinding()]
param(
    [string]$ListenHost = '127.0.0.1',
    [int]$ListenPort = 18080,
    [string]$UpstreamBaseUrl = '',
    [string]$AllowedUpstreamHost = '',
    [switch]$AllowLocalMockUpstream,
    [ValidateSet('none', 'drop_after_response')]
    [string]$FaultMode = 'drop_after_response',
    [ValidateSet('close_before_status', 'partial_headers_then_drop')]
    [string]$PostResponseFaultStyle = 'close_before_status',
    [double]$ConnectTimeoutSec = 10.0,
    [double]$ReadTimeoutSec = 20.0,
    [string]$ProofDir = '',
    [string]$LogFile = ''
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

. (Join-Path $PSScriptRoot 'common.ps1')
Import-RelayXEnv

$experimentsRoot = Get-RelayXExperimentsRoot
$pythonExe = Get-RelayXPython
$proxyEntry = Join-Path $experimentsRoot 'fault-proxy'

if ([string]::IsNullOrWhiteSpace($UpstreamBaseUrl)) {
    $UpstreamBaseUrl = Get-RelayXTmsBaseUrl
}
if ([string]::IsNullOrWhiteSpace($ProofDir)) {
    $ProofDir = Join-Path $experimentsRoot 'evidence\raw\proxy-proofs'
}
if ([string]::IsNullOrWhiteSpace($LogFile)) {
    $LogFile = Join-Path $experimentsRoot 'local\fault-proxy.log'
}

$cliArgs = @(
    $proxyEntry,
    '--listen-host', $ListenHost,
    '--listen-port', "$ListenPort",
    '--upstream-base-url', $UpstreamBaseUrl,
    '--fault-mode', $FaultMode,
    '--post-response-fault-style', $PostResponseFaultStyle,
    '--connect-timeout-sec', "$ConnectTimeoutSec",
    '--read-timeout-sec', "$ReadTimeoutSec",
    '--proof-dir', $ProofDir,
    '--log-file', $LogFile
)

if (-not [string]::IsNullOrWhiteSpace($AllowedUpstreamHost)) {
    $cliArgs += @('--allowed-upstream-host', $AllowedUpstreamHost)
}
if ($AllowLocalMockUpstream) {
    $cliArgs += '--allow-local-mock-upstream'
}

& $pythonExe @cliArgs
exit $LASTEXITCODE
