# Helpers for a provisioned Windows certificate store. No self-signed/test certificates
# are generated, no trust stores changed, and no passwords or keys are read by the build.
function Get-FileOrbitSigningConfig {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory=$true)][string]$Thumbprint,
        [ValidateSet('CurrentUser','LocalMachine')][string]$Store='CurrentUser',
        [Parameter(Mandatory=$true)][string]$TimestampUrl,
        [string]$SignTool='signtool.exe'
    )
    # Store lookup uses the SHA-1 certificate identifier; file and timestamp
    # digests are SHA-256. An explicit thumbprint avoids auto-selecting a key.
    $id=($Thumbprint -replace '\s','').ToUpperInvariant()
    if ($id -cnotmatch '^[0-9A-F]{40}$') { throw 'Supply a 40-digit Windows certificate thumbprint.' }
    # RFC 3161 tokens are signed and verified. Prefer HTTPS when the chosen TSA
    # supports it; some public authorities publish an HTTP token endpoint.
    $url=$null
    if (-not [Uri]::TryCreate($TimestampUrl,[UriKind]::Absolute,[ref]$url) -or
        $url.Scheme -notin 'https','http' -or -not $url.IsWellFormedOriginalString() -or
        $url.UserInfo -or $url.Fragment) {
        throw 'Supply an HTTP(S) RFC 3161 timestamp service URL without credentials.'
    }
    $tool=(Get-Command $SignTool -CommandType Application -ErrorAction Stop).Source
    $cert=Get-Item -LiteralPath "Cert:\$Store\My\$id" -ErrorAction Stop
    if (-not $cert.HasPrivateKey) { throw 'The selected certificate has no accessible private key.' }
    $now=Get-Date
    if ($now -lt $cert.NotBefore -or $now -gt $cert.NotAfter) {
        throw 'The selected code-signing certificate is not currently valid.'
    }
    $eku=$cert.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.37' }
    if ($null -eq $eku -or -not ($eku.EnhancedKeyUsages | Where-Object { $_.Value -eq '1.3.6.1.5.5.7.3.3' })) {
        throw 'The selected certificate does not explicitly allow code signing.'
    }
    if ($cert.Issuer -eq $cert.Subject) { throw 'Self-issued certificates are not accepted for FileOrbit releases.' }
    [pscustomobject]@{
        Thumbprint=$id
        Store=$Store
        TimestampUrl=$url.AbsoluteUri
        SignTool=$tool
    }
}

function Assert-FileOrbitSignature {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory=$true)]$Config,
        [Parameter(Mandatory=$true)][string]$File
    )
    $item=Get-Item -LiteralPath $File -ErrorAction Stop
    & $Config.SignTool verify /pa /all /tw /v $item.FullName
    if ($LASTEXITCODE -ne 0) { throw "Authenticode trust/timestamp verification failed: $($item.Name)" }
    $signature=Get-AuthenticodeSignature -LiteralPath $item.FullName
    if ($signature.Status -ne 'Valid' -or $null -eq $signature.SignerCertificate -or
        $signature.SignerCertificate.Thumbprint -ne $Config.Thumbprint -or
        $null -eq $signature.TimeStamperCertificate) {
        throw "Expected publisher signature and trusted timestamp not found: $($item.Name)"
    }
}

function Set-FileOrbitSignature {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory=$true)]$Config,
        [Parameter(Mandatory=$true)][string]$File
    )
    $item=Get-Item -LiteralPath $File -ErrorAction Stop
    if ($item.Extension -notin '.exe','.dll') { throw 'Only FileOrbit native EXE/DLL outputs are signed.' }
    $opts=@('sign','/s','My','/sha1',$Config.Thumbprint,'/fd','SHA256',
        '/tr',$Config.TimestampUrl,'/td','SHA256','/d','FilesOrbit')
    if ($Config.Store -eq 'LocalMachine') { $opts+='/sm' }
    & $Config.SignTool @opts $item.FullName
    if ($LASTEXITCODE -ne 0) { throw "Signing/timestamping failed: $($item.Name)" }
    Assert-FileOrbitSignature -Config $Config -File $item.FullName
}
