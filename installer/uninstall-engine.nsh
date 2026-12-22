!ifndef FO_UNINSTALL_ENGINE_NSH
!define FO_UNINSTALL_ENGINE_NSH

!define FO_UN_RUNONCE "Software\Microsoft\Windows\CurrentVersion\RunOnce"
!define FO_UN_STARTAPPROVED "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
Var fo.UnRetried
Var fo.UnMutex
Var fo.UnDepth

Function un.onInit
    SetShellVarContext current
    SetRegView 64
    StrCpy $fo.UnRetried 0
    ${GetParameters} $0
    ClearErrors
    ${GetOptions} $0 "/cleanupRetry" $1
    IfErrors +2
        StrCpy $fo.UnRetried 1
FunctionEnd

; Only use this on the fixed app paths below. Never follow a directory
; junction or symbolic link, including when the tree itself is a junction.
Function un.RemoveOwnedTree
    Exch $0
    Push $1
    Push $2
    Push $3
    Push $4
    IntOp $fo.UnDepth $fo.UnDepth + 1
    ${If} $fo.UnDepth > 32
        Goto tree_done
    ${EndIf}
    System::Call 'kernel32::GetFileAttributesW(w r0) i.r1'
    ${If} $1 == -1
        Goto tree_done
    ${EndIf}
    IntOp $2 $1 & 0x410
    ${If} $2 != 16
        Goto tree_done
    ${EndIf}
    ClearErrors
    FindFirst $3 $4 "$0\*"
    IfErrors tree_remove
tree_entry:
    StrCmp $4 "." tree_next
    StrCmp $4 ".." tree_next
    System::Call 'kernel32::GetFileAttributesW(w "$0\$4") i.r1'
    StrCmp $1 "-1" tree_next
    IntOp $2 $1 & 0x400
    StrCmp $2 "0" 0 tree_next
    IntOp $2 $1 & 0x10
    ${If} $2 != 0
        Push "$0\$4"
        Call un.RemoveOwnedTree
    ${Else}
        Delete "$0\$4"
    ${EndIf}
tree_next:
    ClearErrors
    FindNext $3 $4
    IfErrors 0 tree_entry
    FindClose $3
tree_remove:
    RMDir "$0"
tree_done:
    IntOp $fo.UnDepth $fo.UnDepth - 1
    Pop $4
    Pop $3
    Pop $2
    Pop $1
    Pop $0
FunctionEnd

Function un.RemoveFileOrbit
    ; Uninstaller must never use a CLI-supplied or stale arbitrary location.
    GetFullPathName $0 "$INSTDIR"
    GetFullPathName $1 "$LOCALAPPDATA\Programs\FileOrbit"
    StrCmp $0 $1 0 unsafe_path
    StrCpy $INSTDIR $1
    ReadRegStr $2 HKCU "${UNINST}" "InstallLocation"
    ${If} $2 != ""
        GetFullPathName $2 "$2"
        StrCmp $2 $INSTDIR 0 unsafe_path
    ${EndIf}
    ; Do not walk a directory redirected outside the per-user FilesOrbit tree.
    System::Call 'kernel32::GetFileAttributesW(w "$LOCALAPPDATA\Programs") i.r0'
    IntOp $0 $0 & 0x410
    StrCmp $0 "16" 0 unsafe_path
    System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR") i.r0'
    IntOp $0 $0 & 0x410
    StrCmp $0 "16" 0 unsafe_path

    ; Match the native setup wrapper's mutex: no install/cleanup race.
    System::Call 'kernel32::CreateMutexW(p 0, i 0, w "Local\FileOrbit.Setup.Install.82f70f") p.r0'
    StrCmp $0 "0" busy_setup
    StrCpy $fo.UnMutex $0
    System::Call 'kernel32::WaitForSingleObject(p $fo.UnMutex, i 0) i.r1'
    StrCmp $1 "0" has_mutex
    StrCmp $1 "128" has_mutex busy_setup
has_mutex:
    ReadRegStr $1 HKCU "${PRODUCT}" "Version"
    ReadRegStr $2 HKCU "${PRODUCT}" "PendingUninstall"
    ${If} $fo.UnRetried == 1
        ; A queued retry may never uninstall an app that was reinstalled.
        StrCmp $1 "" 0 retry_obsolete
        StrCmp $2 "1" 0 retry_obsolete
    ${EndIf}
    StrCmp $1 "" 0 remove_active
    StrCmp $2 "1" remove_active
    ; Keep a real installed uninstaller manually useful even if older
    ; registry writes failed; cached copies never qualify.
    ReadRegStr $2 HKCU "${UNINST}" "InstallLocation"
    StrCmp $2 "" unsafe_path

remove_active:
    !insertmacro FoUnPhase "Removing Explorer shortcuts…"
    DeleteRegKey HKCU "${HANDLER}"
    DeleteRegKey HKCU "${LEGACY_HANDLER}"
    DeleteRegKey HKCU "${FOLDER_HANDLER}"
    DeleteRegKey HKCU "${FOLDER_VERB}"
    DeleteRegKey HKCU "${COM}"
    DeleteRegKey HKCU "${LEGACY_COM}"
    DeleteRegValue HKCU "${RUN}" "FileOrbit"
    DeleteRegValue HKCU "${RUN}" "FilesOrbit"
    DeleteRegValue HKCU "${RUN}" "File Orbit"
    DeleteRegValue HKCU "${FO_UN_STARTAPPROVED}\Run" "FileOrbit"
    DeleteRegValue HKCU "${FO_UN_STARTAPPROVED}\Run" "FilesOrbit"
    DeleteRegValue HKCU "${FO_UN_STARTAPPROVED}\Run" "File Orbit"
    Delete "$SMSTARTUP\FilesOrbit.lnk"
    Delete "$SMSTARTUP\File Orbit.lnk"
    Delete "$SMSTARTUP\FileOrbit.lnk"
    DeleteRegValue HKCU "${FO_UN_STARTAPPROVED}\StartupFolder" "FilesOrbit.lnk"
    DeleteRegValue HKCU "${FO_UN_STARTAPPROVED}\StartupFolder" "File Orbit.lnk"
    DeleteRegValue HKCU "${FO_UN_STARTAPPROVED}\StartupFolder" "FileOrbit.lnk"
    Delete "$DESKTOP\FileOrbit.lnk"
    Delete "$DESKTOP\FilesOrbit.lnk"
    Delete "$DESKTOP\File Orbit.lnk"
    Delete "$SMPROGRAMS\FileOrbit.lnk"
    Delete "$SMPROGRAMS\FilesOrbit.lnk"
    Delete "$SMPROGRAMS\File Orbit.lnk"
    System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'

    !insertmacro FoUnPhase "Closing FilesOrbit…"
    ${If} $1 != ""
        System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\FileOrbit.exe") i.r0'
        IntOp $0 $0 & 0x410
        ${If} $0 == 0
            ; Launcher returns after creating the child; wait briefly for
            ; the cooperative tray-exit signal to be consumed as well.
            ExecWait '"$INSTDIR\FileOrbit.exe" --stop'
            Sleep 1100
        ${EndIf}
    ${EndIf}
    ; Deactivate the launcher before touching installed payload files.
    ClearErrors
    WriteRegStr HKCU "${PRODUCT}" "PendingUninstall" "1"
    IfErrors cleanup_not_queued
    DeleteRegValue HKCU "${PRODUCT}" "Version"
    ReadRegStr $0 HKCU "${PRODUCT}" "Version"
    StrCmp $0 "" 0 cleanup_not_queued

    !insertmacro FoUnPhase "Removing local app files…"
    ; Move the current working directory out of the install root, otherwise
    ; RemoveDirectory can fail even when none of the app's files are locked.
    SetOutPath "$TEMP"
    Delete "$INSTDIR\FileOrbit.exe"
    StrCpy $fo.UnDepth 0
    Push "$INSTDIR\versions"
    Call un.RemoveOwnedTree
    ; The first pass can race the graceful stop or Explorer's DLL unload.
    IfFileExists "$INSTDIR\versions" wait_release
    IfFileExists "$INSTDIR\FileOrbit.exe" wait_release cleanup_check
wait_release:
    Sleep 900
    Delete "$INSTDIR\FileOrbit.exe"
    Push "$INSTDIR\versions"
    Call un.RemoveOwnedTree
cleanup_check:
    IfFileExists "$INSTDIR\FileOrbit.exe" cleanup_pending
    IfFileExists "$INSTDIR\versions" cleanup_pending

    !insertmacro FoUnPhase "Finishing up…"
    ; Do not follow a redirected app data directory. Only IPC is disposable;
    ; user settings, captures, conversions, and all original files stay.
    System::Call 'kernel32::GetFileAttributesW(w "$LOCALAPPDATA\FileOrbit") i.r0'
    IntOp $0 $0 & 0x410
    ${If} $0 == 16
        Push "$LOCALAPPDATA\FileOrbit\IPC"
        Call un.RemoveOwnedTree
    ${EndIf}
    Delete "$INSTDIR\fileorbit.ico"
    IfFileExists "$INSTDIR\fileorbit.ico" cleanup_pending
    Delete "$INSTDIR\Uninstall.exe"
    IfFileExists "$INSTDIR\Uninstall.exe" cleanup_pending
    DeleteRegKey HKCU "${UNINST}"
    DeleteRegValue HKCU "${FO_UN_RUNONCE}" "FileOrbitUninstallCleanup"
    DeleteRegValue HKCU "${PRODUCT}" "PendingUninstall"
    DeleteRegKey /ifempty HKCU "${PRODUCT}"
    ; A non-app file in the root is deliberately left alone.
    RMDir "$INSTDIR"
    SetErrorLevel 0
    Return

cleanup_pending:
    ; One per-user next-sign-in attempt. No elevation, reboot, process
    ; termination, unbounded startup entry, or OS-wide policy change.
    StrCmp $fo.UnRetried "1" cleanup_not_queued
    System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\Uninstall.exe") i.r0'
    IntOp $0 $0 & 0x410
    StrCmp $0 "0" 0 cleanup_not_queued
    StrCpy $0 '"$INSTDIR\Uninstall.exe" /S /cleanupRetry'
    StrLen $1 $0
    ${If} $1 > 260
        Goto cleanup_not_queued
    ${EndIf}
    ClearErrors
    WriteRegStr HKCU "${FO_UN_RUNONCE}" "FileOrbitUninstallCleanup" "$0"
    IfErrors cleanup_not_queued
    StrCpy $fo.UnReason "queued"
    SetErrorLevel 6
    Return
cleanup_not_queued:
    StrCpy $fo.UnReason "incomplete"
    SetErrorLevel 6
    Return
retry_obsolete:
    SetErrorLevel 0
    Return
busy_setup:
    StrCpy $fo.UnReason "busy"
    SetErrorLevel 7
    Return
unsafe_path:
    StrCpy $fo.UnReason "location"
    SetErrorLevel 8
FunctionEnd
!endif
