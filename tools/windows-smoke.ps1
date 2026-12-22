# Developer/user-authorized test only. Never runs automatically on install.
param([Parameter(Mandatory=$true)][string]$Setup,
      [Parameter(Mandatory=$true)][string]$TestKit,
      [string]$Evidence = "$PWD\FileOrbit-Evidence",
      [string]$AllowExistingVersion,
      [int]$Repeat=1,
      [switch]$KeepInstalled)
$ErrorActionPreference='Stop'
$root=Join-Path $env:LOCALAPPDATA 'Programs\FileOrbit'
$reg='HKCU:\Software\FileOrbit'
$run='HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$menu='HKCU:\Software\Classes\*\shellex\ContextMenuHandlers\FileOrbitActions'
$legacyMenu='HKCU:\Software\Classes\*\shellex\ContextMenuHandlers\FileOrbit'
$folderMenu='HKCU:\Software\Classes\Directory\shell\FileOrbit'
$legacyFolderMenu='HKCU:\Software\Classes\Directory\shellex\ContextMenuHandlers\FileOrbit'
$legacyClsid='{806D2C2B-BF07-4AAA-B780-CF51BABA9B5D}'
$product=Get-Content -LiteralPath (Join-Path $PSScriptRoot '..\product.json') -Raw | ConvertFrom-Json
$expected=$product.version
$clsid=$product.bridge_clsid
$prior=$null
if (Test-Path -LiteralPath $reg) {
    $prior=(Get-ItemProperty -LiteralPath $reg).Version
}
$existing=(Test-Path -LiteralPath $reg) -or (Test-Path -LiteralPath $root)
if ($Repeat -lt 1 -or $Repeat -gt 10) { throw 'Repeat must be between 1 and 10.' }
if ($existing -and (-not $AllowExistingVersion -or $prior -ne $AllowExistingVersion)) {
    throw 'Existing FileOrbit install detected. Use only an authorized PC or a disposable Windows instance.'
}
$startupName='FilesOrbit.lnk'
$legacyStartupName='File Orbit.lnk'
$startupLink=Join-Path ([Environment]::GetFolderPath('Startup')) $startupName
$legacyStartupLink=Join-Path ([Environment]::GetFolderPath('Startup')) $legacyStartupName
$approval='HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved'
function StartupAllowed([string]$key,[string]$name) {
    $record = Get-ItemPropertyValue -LiteralPath "$approval\$key" -Name $name -ErrorAction SilentlyContinue
    if ($record -and $record.Length -ge 4) {
        return ([BitConverter]::ToUInt32([byte[]]$record,0) -notin @(3,7))
    }
    return $true
}
$priorStartup=if (-not $prior) { $true } elseif (Test-Path -LiteralPath $startupLink) {
    StartupAllowed StartupFolder $startupName
} elseif (Test-Path -LiteralPath $legacyStartupLink) {
    StartupAllowed StartupFolder $legacyStartupName
} else {
    [bool](Get-ItemProperty -LiteralPath $run -ErrorAction SilentlyContinue).FileOrbit -and (StartupAllowed Run FileOrbit)
}
$priorMenu=if ($prior) {
    ((Test-Path -LiteralPath $menu) -and ((Get-Item -LiteralPath $menu).GetValue('') -eq $clsid)) -or
    ((Test-Path -LiteralPath $legacyMenu) -and ((Get-Item -LiteralPath $legacyMenu).GetValue('') -in @($clsid,$legacyClsid)))
} else { $true }
New-Item -Force -ItemType Directory -Path $Evidence | Out-Null
$evidence=(Resolve-Path -LiteralPath $Evidence).Path
$log=Join-Path $evidence 'windows-smoke.txt'
'' | Set-Content -LiteralPath $log
function Record($s) { $s | Tee-Object -FilePath $log -Append }
function Assert($bool,$text) { if (-not $bool) { throw $text }; Record "PASS: $text" }
function ExecWait($path,$params) {
    $p=Start-Process -WindowStyle Hidden -FilePath $path -ArgumentList $params -Wait -PassThru
    return $p.ExitCode
}
try {
    $win=Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    Record ("Windows edition: {0}; display version: {1}; build: {2}.{3}" -f $win.EditionID,$win.DisplayVersion,$win.CurrentBuildNumber,$win.UBR)
    Record ('CPU: '+(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name))
    Record ('RAM bytes: '+(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory)
    Record ('Installer SHA-256: '+(Get-FileHash -LiteralPath $Setup -Algorithm SHA256).Hash)
    Record ('Installer Authenticode: '+(Get-AuthenticodeSignature -FilePath $Setup).Status)
    Record ("Starting version: {0}; target: {1}; repetitions: {2}" -f $prior,$expected,$Repeat)
    for ($i=1; $i -le $Repeat; $i++) {
        Assert ((ExecWait $Setup '/S') -eq 0) "Silent setup attempt $i exited 0"
        $version=(Get-ItemProperty -LiteralPath $reg).Version
        Assert ($version -eq $expected) "Setup attempt $i set active version to $expected"
    }
    $payload=Join-Path $root "versions\$version"
    $python=Join-Path $payload 'runtime\python.exe'
    Assert (Test-Path -LiteralPath (Join-Path $root 'Uninstall.exe')) 'Uninstaller exists'
    $startupValue=(Get-ItemProperty -LiteralPath $run -ErrorAction SilentlyContinue).FileOrbit
    if ([version]$expected -ge [version]'0.2.8') {
        Assert (-not $startupValue) 'Legacy Run entry migrated without duplicate startup'
        Assert (-not (Test-Path -LiteralPath $legacyStartupLink)) 'Legacy Startup shortcut removed'
        if ($priorStartup) {
            Assert (Test-Path -LiteralPath $startupLink) 'Per-user FilesOrbit shortcut registered in the Windows Startup folder'
            $shell=New-Object -ComObject WScript.Shell
            $lnk=$shell.CreateShortcut($startupLink)
            Assert ($lnk.TargetPath -eq (Join-Path $root 'FileOrbit.exe') -and $lnk.Arguments -eq '--tray') 'Startup shortcut targets the stable launcher, in tray mode'
            Assert (StartupAllowed StartupFolder $startupName) 'FilesOrbit sign-in startup enabled in Windows'
        } else { Assert (-not (Test-Path -LiteralPath $startupLink)) 'Upgrade preserved disabled startup' }
    } elseif ($priorStartup) {
        Assert ($startupValue -eq ('"{0}\FileOrbit.exe" --tray' -f $root)) 'One correctly quoted current-user startup value'
    } else { Assert (-not $startupValue) 'Upgrade preserved disabled startup' }
    if ($priorMenu) {
        $expectedMenu=if ([version]$expected -ge [version]'0.2.7') { $menu } else { $legacyMenu }
        Assert ((Get-Item -LiteralPath $expectedMenu).GetValue('') -eq $clsid) 'Classic Explorer handler uses the expected class identity'
        if ([version]$expected -ge [version]'0.2.7') {
            Assert (-not (Test-Path -LiteralPath $legacyMenu)) 'Retired file menu handler is absent'
            $folderKey=Get-Item -LiteralPath $folderMenu
            $folderLabel=if ([version]$expected -ge [version]'0.2.8') { 'FilesOrbit: Folder tools' } else { 'FileOrbit: Folder tools' }
            Assert ($folderKey.GetValue('') -eq $folderLabel) 'Explorer folder verb title'
            Assert ($folderKey.GetValue('MultiSelectModel') -eq 'Single') 'Folder menu operates on a single folder'
            Assert ($folderKey.GetValue('Icon') -eq ('"{0}\fileorbit.ico"' -f $root)) 'Folder menu uses the transparent icon'
            $folderCmd=(Get-Item -LiteralPath "$folderMenu\command").GetValue('')
            Assert ($folderCmd -eq ('"{0}\FileOrbit.exe" --folder "%1"' -f $root)) 'Folder command invokes the launcher directly with one quoted folder'
            Assert (-not (Test-Path -LiteralPath $legacyFolderMenu)) 'Retired directory COM handler is absent'
        } elseif ([version]$expected -ge [version]'0.2.6') {
            Assert ((Get-Item -LiteralPath $legacyFolderMenu).GetValue('') -eq $clsid) 'Classic Explorer directory handler registration'
        }
        $dll=(Get-Item -LiteralPath "HKCU:\Software\Classes\CLSID\$clsid\InprocServer32").GetValue('')
        Assert ($dll -eq (Join-Path $payload 'FileOrbitBridge.dll')) 'Registered bridge references active version'
        Assert (Test-Path -LiteralPath $dll) 'Registered x64 bridge file exists'
    } else {
        Assert (-not (Test-Path -LiteralPath $menu)) 'Upgrade preserved disabled Explorer integration'
        Assert (-not (Test-Path -LiteralPath $legacyMenu)) 'Retired file menu handler also absent'
        Assert (-not (Test-Path -LiteralPath $folderMenu)) 'Folder right-click registration also disabled'
        Assert (-not (Test-Path -LiteralPath $legacyFolderMenu)) 'Retired directory COM handler also absent'
    }
    & $python (Join-Path $payload 'verify_payload.py') | Tee-Object -FilePath $log -Append
    Assert ($LASTEXITCODE -eq 0) 'Installed runtime, architecture, hashes and offline codecs'
    $env:FILEORBIT_TEST_KIT=(Resolve-Path -LiteralPath $TestKit).Path
    $env:PYTHONDONTWRITEBYTECODE='1'
    # Embedded Python ignores external PYTHONPATH. Load project tests by exact path.
    $test=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\tests\test_core.py')).Path
    $env:FILEORBIT_TEST_SCRIPT=$test
    cmd /d /c ('"{0}" -X utf8 -c "import os,runpy;runpy.run_path(os.environ[''FILEORBIT_TEST_SCRIPT''],run_name=''__main__'')" 2>&1' -f $python) |
         Tee-Object -FilePath $log -Append
    Assert ($LASTEXITCODE -eq 0) 'Installed image and PDF engine tests'
    $runtimeName=if ([version]$expected -ge [version]'0.2.8') { 'FileOrbitRuntime.exe' } else { 'pythonw.exe' }
    $runtimeExec=Join-Path $payload "runtime\$runtimeName"
    if ([version]$expected -ge [version]'0.2.8') {
        $meta=(Get-Item -LiteralPath $runtimeExec).VersionInfo
        Assert ($meta.ProductName -eq 'FilesOrbit' -and $meta.FileDescription -eq 'FilesOrbit') 'Resident native EXE supplies FilesOrbit Task Manager metadata'
        $probe=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'windows-runtime-probe.py')).Path
        $proof=Join-Path $evidence 'windows-runtime-probe.txt'
        if (Test-Path -LiteralPath $proof) { Remove-Item -LiteralPath $proof }
        $candidate=Start-Process -FilePath $runtimeExec -ArgumentList ('"{0}" "{1}"' -f $probe,$proof) -PassThru
        if (-not $candidate.WaitForExit(25000)) {
            $candidate.Kill()
            throw 'Branded runtime diagnostic timed out'
        }
        if (Test-Path -LiteralPath $proof) { Record (Get-Content -LiteralPath $proof -Raw) }
        Assert ($candidate.ExitCode -eq 0 -and (Test-Path -LiteralPath $proof)) 'Branded runtime opens offline engines and spawns its own worker' 
    }
    function ResidentProcesses {
        Get-CimInstance Win32_Process -Filter "Name='$runtimeName'" |
            Where-Object { $_.ExecutablePath -eq $runtimeExec -and
                           $_.CommandLine -match '(?i)launch\.py"\s+--tray\s*$' }
    }
    if ([version]$expected -ge [version]'0.2.4') {
        if ($priorStartup) {
            $deadline=(Get-Date).AddSeconds(45)
            do {
                $before=@(ResidentProcesses)
                if ($before.Count -gt 0) { break }
                Start-Sleep -Milliseconds 750
            } while ((Get-Date) -lt $deadline)
            Assert ($before.Count -eq 1) 'Setup silently started one tray resident with startup enabled'
        } else {
            Assert (@(ResidentProcesses).Count -eq 0) 'Setup did not start a resident with startup disabled'
        }
    }
    Start-Process -FilePath (Join-Path $root 'FileOrbit.exe') -ArgumentList '--tray' | Out-Null
    Start-Sleep -Seconds 12
    $process=@(ResidentProcesses)
    Assert ($process.Count -eq 1) 'One tray resident after an additional launcher invocation'
    if ($process.Count -eq 1) {
        Record ('Resident working set bytes: '+$process[0].WorkingSetSize)
    }
} catch {
    Record ('FAIL: '+$_.Exception.Message)
    throw
} finally {
    if (-not $existing -and -not $KeepInstalled -and (Test-Path -LiteralPath (Join-Path $root 'Uninstall.exe'))) {
        Record ('Cleanup uninstaller exit: '+(ExecWait (Join-Path $root 'Uninstall.exe') '/S'))
    }
}
