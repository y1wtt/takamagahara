param(
    [Parameter(Mandatory)]
    [ValidateSet('Initialize', 'Unseal', 'Import', 'Apply', 'Verify', 'Manifests', 'MinecraftBackup', 'Discord', 'Oidc', 'CertManagerDns01', 'Rbac')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Add-Type -AssemblyName System.Security.Cryptography.ProtectedData

$bootstrapDir = Join-Path $env:LOCALAPPDATA 'OpenBao\Suzunaan'
$bootstrapFile = Join-Path $bootstrapDir 'bootstrap.dpapi'
$scope = [Security.Cryptography.DataProtectionScope]::CurrentUser

# Expects kubectl -n openbao port-forward pod/openbao-0 18200:8200 in Debian WSL.
$client = @'
import base64, json, ssl, subprocess, sys, urllib.error, urllib.request

ca = subprocess.check_output(["kubectl", "-n", "openbao", "get", "secret", "openbao-listener-tls", "-o", r"jsonpath={.data.ca\.crt}"])
context = ssl.create_default_context(cadata=base64.b64decode(ca).decode())
call = json.load(sys.stdin)
body = call.get("body")
request = urllib.request.Request("https://127.0.0.1:18200/v1/" + call["path"],
    data=None if body is None else json.dumps(body).encode(),
    headers={"Content-Type": "application/json"}, method=call["method"])
try:
    with urllib.request.urlopen(request, context=context, timeout=30) as response:
        print(response.read().decode())
except urllib.error.HTTPError as error:
    sys.exit(f"OpenBao {call['path']} returned HTTP {error.code}")
'@

function Invoke-OpenBao($method, $path, $body) {
    $request = @{method = $method; path = $path; body = $body} | ConvertTo-Json -Compress
    $result = $request | wsl -d Debian --exec python3 -c $client
    $result | ConvertFrom-Json
}

if ($Action -eq 'Initialize') {
    if (Test-Path -LiteralPath $bootstrapFile) {
        throw 'A local bootstrap file already exists.'
    }
    New-Item -ItemType Directory -Path $bootstrapDir -Force | Out-Null
    $probe = [Security.Cryptography.ProtectedData]::Protect([byte[]]@(1), $null, $scope)
    if ([Security.Cryptography.ProtectedData]::Unprotect($probe, $null, $scope)[0] -ne 1) {
        throw 'Local DPAPI verification failed.'
    }
    if ((Invoke-OpenBao GET 'sys/init' $null).initialized) {
        throw 'OpenBao is already initialized.'
    }

    $state = Invoke-OpenBao PUT 'sys/init' @{secret_shares = 3; secret_threshold = 2}
    $clear = [Text.Encoding]::UTF8.GetBytes(($state | ConvertTo-Json -Compress))
    $sealed = [Security.Cryptography.ProtectedData]::Protect($clear, $null, $scope)
    $file = [IO.File]::Open($bootstrapFile, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    try {
        $file.Write($sealed, 0, $sealed.Length)
        $file.Flush($true)
    } finally {
        $file.Dispose()
        [Array]::Clear($clear, 0, $clear.Length)
    }
    Write-Output "Encrypted OpenBao bootstrap material saved to $bootstrapFile"
}

$status = Invoke-OpenBao GET 'sys/seal-status' $null
if ($status.sealed) {
    $clear = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($bootstrapFile), $null, $scope)
    try {
        $state = [Text.Encoding]::UTF8.GetString($clear) | ConvertFrom-Json
        foreach ($shard in $state.keys_base64) {
            $status = Invoke-OpenBao PUT 'sys/unseal' @{key = $shard}
            if (-not $status.sealed) { break }
        }
    } finally {
        [Array]::Clear($clear, 0, $clear.Length)
        Remove-Variable state,shard -ErrorAction SilentlyContinue
    }
}

if ($status.sealed) { throw 'OpenBao is still sealed.' }
if ($Action -in @('Initialize', 'Unseal')) {
    Write-Output 'OpenBao is unsealed.'
} else {
    $scriptName = if ($Action -eq 'Oidc') { 'configure-oidc.py' } else { 'migrate.py' }
    $wslScript = (wsl -d Debian --exec wslpath -a (Join-Path $PSScriptRoot $scriptName)).Trim()
    $clear = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($bootstrapFile), $null, $scope)
    try {
        $state = [Text.Encoding]::UTF8.GetString($clear) | ConvertFrom-Json
        if ($Action -eq 'Oidc') {
            $state.root_token | wsl -d Debian --exec python3 $wslScript
        } elseif ($Action -eq 'Discord') {
            $guild = Read-Host 'Discord Guild ID' -AsSecureString
            $token = Read-Host 'Discord Bot token' -AsSecureString
            $credentials = @{
                'guild-id' = ConvertFrom-SecureString $guild -AsPlainText
                'token' = ConvertFrom-SecureString $token -AsPlainText
            } | ConvertTo-Json -Compress
            $state.root_token, $credentials | wsl -d Debian --exec python3 $wslScript discord
        } else {
            $state.root_token | wsl -d Debian --exec python3 $wslScript $Action.ToLowerInvariant()
        }
    } finally {
        [Array]::Clear($clear, 0, $clear.Length)
        Remove-Variable state, guild, token, credentials -ErrorAction SilentlyContinue
    }
}
