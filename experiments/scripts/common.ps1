Set-StrictMode -Version Latest

function Get-RelayXRepoRoot {
    return (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
}

function Get-RelayXExperimentsRoot {
    return (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
}

function Import-RelayXEnvFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        return
    }
    $lines = Get-Content -LiteralPath $Path -Encoding UTF8
    foreach ($rawLine in $lines) {
        $line = $rawLine.Trim()
        if ([string]::IsNullOrWhiteSpace($line)) {
            continue
        }
        if ($line.StartsWith('#')) {
            continue
        }
        if ($line.StartsWith('export ')) {
            $line = $line.Substring(7).Trim()
        }
        $eqIdx = $line.IndexOf('=')
        if ($eqIdx -le 0) {
            continue
        }
        $key = $line.Substring(0, $eqIdx).Trim()
        $val = $line.Substring($eqIdx + 1).Trim()
        if ($val.Length -ge 2) {
            $first = $val.Substring(0, 1)
            $last = $val.Substring($val.Length - 1, 1)
            if (($first -eq '"' -and $last -eq '"') -or ($first -eq "'" -and $last -eq "'")) {
                $val = $val.Substring(1, $val.Length - 2)
            }
        }
        if ([string]::IsNullOrWhiteSpace($key)) {
            continue
        }
        $existing = [System.Environment]::GetEnvironmentVariable($key, 'Process')
        if ([string]::IsNullOrWhiteSpace($existing) -and (-not [string]::IsNullOrEmpty($val))) {
            [System.Environment]::SetEnvironmentVariable($key, $val, 'Process')
        }
    }
}

function Import-RelayXEnv {
    $experimentsRoot = Get-RelayXExperimentsRoot
    $repoRoot = Get-RelayXRepoRoot
    # Non-overriding precedence: existing process $env:* -> experiments/.env -> repo root .env
    Import-RelayXEnvFile -Path (Join-Path $experimentsRoot '.env')
    Import-RelayXEnvFile -Path (Join-Path $repoRoot '.env')
}

function Get-RelayXPython {
    $prevPref = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $pyCmd = Get-Command py -ErrorAction SilentlyContinue
        if ($null -ne $pyCmd) {
            $resolved = & $pyCmd.Source -3.11 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and (-not [string]::IsNullOrWhiteSpace($resolved))) {
                $exe = ($resolved | Select-Object -First 1).Trim()
                if (Test-Path -LiteralPath $exe -PathType Leaf) {
                    return $exe
                }
            }
        }
        $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
        if ($null -ne $pythonCmd) {
            $verCheck = & $pythonCmd.Source -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
            if ($LASTEXITCODE -eq 0) {
                return $pythonCmd.Source
            }
        }
    }
    finally {
        $ErrorActionPreference = $prevPref
    }
    throw "No Python 3.11+ interpreter found (checked 'py -3.11' and 'python')."
}

function Assert-RelayXTmsApiKeyPresent {
    $apiKey = [System.Environment]::GetEnvironmentVariable('TMS_API_KEY', 'Process')
    $placeholders = @('replace_me_locally', 'replace_with_sandbox_api_key')
    if ([string]::IsNullOrWhiteSpace($apiKey) -or ($placeholders -contains $apiKey.Trim())) {
        throw "TMS_API_KEY is not configured in process environment or .env (boolean check failed)."
    }
}

function Get-RelayXTmsBaseUrl {
    $url = [System.Environment]::GetEnvironmentVariable('TMS_BASE_URL', 'Process')
    if ([string]::IsNullOrWhiteSpace($url)) {
        return 'https://d2fx6o52qv8n2b.cloudfront.net'
    }
    return $url.Trim()
}
