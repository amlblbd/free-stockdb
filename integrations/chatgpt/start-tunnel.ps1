param(
    [string]$TunnelId = '',
    [string]$PythonExecutable = 'python',
    [string]$ApiKeyFile = '',
    [string]$HealthUrlFile = ''
)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$client = Join-Path $projectRoot '.tools/tunnel-client/bin/tunnel-client.exe'
$server = Join-Path $PSScriptRoot 'stockdb_mcp.py'
$profiles = Join-Path $projectRoot '.tools/tunnel-client/profiles'
$pythonPath = (Get-Command $PythonExecutable -ErrorAction Stop).Source
if (!(Test-Path $client)) { throw 'tunnel-client is missing from .tools/tunnel-client/bin.' }
if (!$TunnelId) { $TunnelId = Read-Host 'Tunnel ID (tunnel_...)' }
if ($TunnelId -notmatch '^tunnel_[A-Za-z0-9_-]+$') { throw 'Invalid Tunnel ID.' }

function Invoke-Checked {
    param([string[]]$ClientArguments)
    & $client @ClientArguments
    if ($LASTEXITCODE -ne 0) { throw "tunnel-client failed with exit code $LASTEXITCODE" }
}

$oldKey = $env:CONTROL_PLANE_API_KEY
try {
    if ($ApiKeyFile) {
        $resolvedKeyFile = (Resolve-Path -LiteralPath $ApiKeyFile -ErrorAction Stop).Path
        $env:CONTROL_PLANE_API_KEY = [IO.File]::ReadAllText($resolvedKeyFile, [Text.Encoding]::UTF8)
    }
    if (!$env:CONTROL_PLANE_API_KEY) {
        $secureKey = Read-Host 'Runtime API key (hidden; never paste into chat)' -AsSecureString
        $keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
        try { $env:CONTROL_PLANE_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer) }
    }
    if (!$env:CONTROL_PLANE_API_KEY) { throw 'Runtime API key is required.' }
    $env:CONTROL_PLANE_API_KEY = $env:CONTROL_PLANE_API_KEY.Trim()
    if ($env:CONTROL_PLANE_API_KEY -notmatch '^sk-\S{20,}$' -or $env:CONTROL_PLANE_API_KEY.Contains('...') -or $env:CONTROL_PLANE_API_KEY.Contains([string][char]0x2026)) {
        throw 'The key looks incomplete or is a masked placeholder. Copy the full secret key from its creation dialog (starts with sk-), then paste it into the hidden prompt using right-click or Ctrl+Shift+V. Do not paste the key name, Tunnel ID, or a masked sk-... preview. No key contents were logged.'
    }
    # tunnel-client parses this as a shell command. Use forward slashes so
    # Windows backslashes are not consumed as escapes, and single quotes so
    # Windows PowerShell 5.1 preserves the embedded argument delimiters.
    $mcpPython = $pythonPath.Replace('\', '/')
    $mcpServer = $server.Replace('\', '/')
    $mcpPython = $mcpPython.Replace("'", "'\''")
    $mcpServer = $mcpServer.Replace("'", "'\''")
    $mcpCommand = "'{0}' -u '{1}'" -f $mcpPython, $mcpServer
    Invoke-Checked @('init', '--sample', 'sample_mcp_stdio_local',
        '--profile', 'local-stockdb', '--profile-dir', $profiles, '--force',
        '--tunnel-id', $TunnelId, '--mcp-command', $mcpCommand,
        '--health-listen-addr', '127.0.0.1:0')
    Invoke-Checked @('doctor', '--profile', 'local-stockdb', '--profile-dir', $profiles, '--explain')
    Write-Host 'Keep this terminal open while using StockDB tools in ChatGPT. Ctrl+C stops the tunnel.'
    $runArguments = @('run', '--profile', 'local-stockdb', '--profile-dir', $profiles)
    if ($HealthUrlFile) { $runArguments += @('--health.url-file', $HealthUrlFile) }
    Invoke-Checked $runArguments
}
finally {
    $env:CONTROL_PLANE_API_KEY = $oldKey
    if ($secureKey) { $secureKey.Dispose() }
}
