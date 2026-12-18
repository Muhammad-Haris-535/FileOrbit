# Invoked only by NSIS !uninstfinalize while packaging a signed release.
param([Parameter(Mandatory=$true,Position=0)][string]$File)
$ErrorActionPreference='Stop'
$scratch=$null
$exitCode=0
try {
    . (Join-Path $PSScriptRoot 'authenticode.ps1')
    $cfg=Get-FileOrbitSigningConfig -Thumbprint $env:FILEORBIT_BUILD_SIGN_THUMBPRINT `
        -TimestampUrl $env:FILEORBIT_BUILD_SIGN_TIMESTAMP `
        -Store $env:FILEORBIT_BUILD_SIGN_STORE -SignTool $env:FILEORBIT_BUILD_SIGN_TOOL
    $target=(Get-Item -LiteralPath $File).FullName
    $scratch=Join-Path ([IO.Path]::GetTempPath()) ("fileorbit-uninstall-sign-" + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $scratch | Out-Null
    $candidate=Join-Path $scratch 'Uninstall.exe'
    # NSIS can name %1 with a .tmp suffix, which Windows trust inspection can
    # treat differently. Verify an EXE, then supply those same bytes to NSIS.
    Copy-Item -LiteralPath $target -Destination $candidate
    Set-FileOrbitSignature -Config $cfg -File $candidate
    Copy-Item -LiteralPath $candidate -Destination $target -Force
    if ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash -ne
        (Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash) {
        throw 'NSIS did not receive the verified uninstaller bytes.'
    }
} catch {
    [Console]::Error.WriteLine($_.ToString())
    $exitCode=1
} finally {
    if ($scratch -and (Test-Path -LiteralPath $scratch)) {
        Remove-Item -LiteralPath $scratch -Recurse -Force
    }
}
exit $exitCode
