# Build from a Windows developer machine with Python 3.14, NSIS 3.11 and MSYS2 UCRT64 GCC.
param([string]$Python='python',
      [string]$Cxx='g++',
      [string]$Windres='windres',
      [string]$MakeNSIS='makensis',
      [switch]$RequireSigned,
      [string]$SigningThumbprint,
      [ValidateSet('CurrentUser','LocalMachine')][string]$SigningStore='CurrentUser',
      [string]$TimestampUrl='http://timestamp.digicert.com',
      [string]$SignTool='signtool.exe')
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
Push-Location $root
function Run($cmd,[string[]]$argv) {
    Write-Host "Running $cmd $($argv -join ' ')"
    & $cmd @argv
    if ($LASTEXITCODE -ne 0) { throw "$cmd exited with $LASTEXITCODE" }
}
$packageDir=$null
$signEnvironment=@{}
try {
    $signConfig=$null
    if ($SigningThumbprint) {
        . (Join-Path $root 'tools/authenticode.ps1')
        $signConfig=Get-FileOrbitSigningConfig -Thumbprint $SigningThumbprint -Store $SigningStore `
            -TimestampUrl $TimestampUrl -SignTool $SignTool
        Get-Command powershell.exe -CommandType Application | Out-Null
    } elseif ($RequireSigned -or ($env:FILEORBIT_REQUIRE_SIGNING -and $env:FILEORBIT_REQUIRE_SIGNING -ne '0')) {
        throw 'A signed release requires -SigningThumbprint and a trusted Windows code-signing certificate.'
    } else {
        Write-Warning 'Building an UNSIGNED FilesOrbit test installer.'
    }
    foreach ($prereq in @($Python,$Cxx,$Windres,$MakeNSIS,'msiexec.exe')) { Get-Command $prereq | Out-Null }
    Run $Python @('-c','import sys; assert sys.version_info[:2]==(3,14) and sys.maxsize>2**32')
    Run $Cxx @('--version')
    Run $MakeNSIS @('/VERSION')
    New-Item -ItemType Directory -Force build/downloads,build/wheels314,build/stage,build/out | Out-Null
    Run $Python @('tools/write-version.py')
    Run $Python @('tools/fetch.py')
    Run $Python @('-m','pip','download','--only-binary=:all:','--no-deps','--platform','win_amd64','--python-version','3.14','--implementation','cp','--abi','cp314','--dest','build/wheels314','-r','tools/windows-pins.txt')
    $msi=Join-Path $root 'build\downloads\tcltk.msi'
    $tcl=Join-Path $root 'build\tcl'
    $p=Start-Process -Wait -PassThru msiexec.exe -ArgumentList "/a `"$msi`" TARGETDIR=`"$tcl`" /qn"
    if ($p.ExitCode -ne 0) { throw "Tcl/Tk staging MSI exited with $($p.ExitCode)" }
    Push-Location bridge
    try {
        Run $Windres @('-O','coff','resources.rc','../build/menu.o')
        Run $Windres @('-O','coff','launcher.rc','../build/launcher.o')
        Run $Windres @('-O','coff','runtime.rc','../build/runtime.o')
        $flags=@('-std=c++17','-O2','-Wall','-Wextra','-Werror','-DUNICODE','-D_UNICODE','-D_WIN32_WINNT=0x0A00','-static','-static-libgcc','-static-libstdc++','-Wl,--no-insert-timestamp')
        Run $Cxx ($flags+@('-shared','bridge.cpp','../build/menu.o','-o','../build/stage/FileOrbitBridge.dll','-lole32','-luuid','-lshlwapi','-luser32','-lgdi32','-lshell32'))
        Run $Cxx ($flags+@('-municode','-mwindows','launcher.cpp','../build/launcher.o','-o','../build/stage/FileOrbit.exe','-luser32','-lshell32','-ladvapi32','-lole32','-luuid'))
        Run $Cxx ($flags+@('-municode','-mwindows','runtime.cpp','../build/runtime.o','-o','../build/stage/FileOrbitRuntime.exe','-lshell32'))
    } finally { Pop-Location }
    if ($signConfig) {
        # Product binaries copied into the payload must be signed before staging hashes them.
        Set-FileOrbitSignature -Config $signConfig -File 'build/stage/FileOrbit.exe'
        Set-FileOrbitSignature -Config $signConfig -File 'build/stage/FileOrbitBridge.dll'
        Set-FileOrbitSignature -Config $signConfig -File 'build/stage/FileOrbitRuntime.exe'
    }
    Run $Python @('tools/stage.py')
    $runtime=Join-Path $root 'build/stage/payload/runtime/python.exe'
    Run $runtime @('-B',(Join-Path $root 'build/stage/payload/verify_payload.py'))
    $env:FILEORBIT_TEST_SCRIPT=(Join-Path $root 'tests/test_core.py')
    Run $runtime @('-B','-X','utf8','-c',"import os,runpy; runpy.run_path(os.environ['FILEORBIT_TEST_SCRIPT'],run_name='__main__')")
    $product=Get-Content -Raw product.json | ConvertFrom-Json
    $stem="FilesOrbit-Setup-$($product.version)-win-x64.exe"
    $out=Join-Path $root "build/out/$stem"
    $packageDir=Join-Path $root ("build/package-" + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $packageDir | Out-Null
    $candidate=Join-Path $packageDir $stem
    # The worker's location is used by setup.rc (RCDATA 201).
    $engine=Join-Path $root 'build/installer-engine.exe'
    $nsisFlags=@('/V3',"/DPRODUCT_NAME=$($product.name)","/DPUBLISHER=$($product.publisher)",
        "/DVERSION=$($product.version)","/DCLSID=$($product.bridge_clsid)","/DOUTFILE=$engine",
        "/DSTAGE=$(Join-Path $root 'build/stage')")
    if ($signConfig) {
        $nsisFlags+='/DFILEORBIT_SIGN_RELEASE'
        $hookEnv=@{
            FILEORBIT_BUILD_SIGN_THUMBPRINT=$signConfig.Thumbprint
            FILEORBIT_BUILD_SIGN_TIMESTAMP=$signConfig.TimestampUrl
            FILEORBIT_BUILD_SIGN_STORE=$signConfig.Store
            FILEORBIT_BUILD_SIGN_TOOL=$signConfig.SignTool
        }
        foreach ($name in $hookEnv.Keys) {
            $signEnvironment[$name]=[Environment]::GetEnvironmentVariable($name,'Process')
            [Environment]::SetEnvironmentVariable($name,$hookEnv[$name],'Process')
        }
    }
    Push-Location installer
    try {
        Run $MakeNSIS ($nsisFlags+@('fileorbit.nsi'))
        if ($signConfig) { Set-FileOrbitSignature -Config $signConfig -File $engine }
        Run $Windres @('-O','coff','setup.rc','../build/setup-res.o')
        Run $Cxx ($flags+@('-municode','-mwindows','setup.cpp','../build/setup-res.o','-o',$candidate,
            '-lcomctl32','-lgdiplus','-lole32','-luser32','-lgdi32','-lshell32','-ladvapi32','-luuid'))
    } finally { Pop-Location }
    if ($signConfig) { Set-FileOrbitSignature -Config $signConfig -File $candidate }
    $expectedSignature=if ($signConfig) { '--require-signed' } else { '--require-unsigned' }
    Run $Python @('tools/inspect-setup.py',$candidate,$engine,$expectedSignature)
    $hash=(Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash.ToLowerInvariant()
    Move-Item -LiteralPath $candidate -Destination $out -Force
    "$hash  $stem" | Set-Content -LiteralPath "$out.sha256" -Encoding ASCII
    if ($signConfig) {
        Write-Host "Signed and timestamped installer: $out"
    } else {
        Write-Host "Unsigned test installer: $out"
    }
} finally {
    foreach ($name in $signEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name,$signEnvironment[$name],'Process')
    }
    if ($packageDir -and (Test-Path -LiteralPath $packageDir)) {
        Remove-Item -LiteralPath $packageDir -Recurse -Force
    }
    Pop-Location
}
