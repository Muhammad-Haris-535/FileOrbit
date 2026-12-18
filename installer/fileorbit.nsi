Unicode True
Target amd64-unicode
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!include "LogicLib.nsh"
!include "Sections.nsh"
!include "FileFunc.nsh"

!ifdef FILEORBIT_SIGN_RELEASE
  ; NSIS replaces %1 with the uninstaller it has generated, before embedding it.
  !uninstfinalize 'powershell.exe -NoLogo -NoProfile -NonInteractive -File "..\tools\sign-nsis-uninstaller.ps1" "%1"' = 0
  !define RELEASE_LABEL "${PRODUCT_NAME}"
  !define WORKER_DESCRIPTION "${PRODUCT_NAME} Offline Installer"
!else
  !define RELEASE_LABEL "${PRODUCT_NAME} (Private Test)"
  !define WORKER_DESCRIPTION "${PRODUCT_NAME} Offline Installer (Private Test)"
!endif

Name "${RELEASE_LABEL} ${VERSION}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\${PRODUCT_NAME}"
RequestExecutionLevel user
CRCCheck force
SetCompressor /SOLID lzma
SetDateSave off
SilentInstall silent
AutoCloseWindow true
ShowUninstDetails nevershow
ManifestDPIAware true

Icon "fileorbit.ico"
UninstallIcon "fileorbit.ico"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${PRODUCT_NAME}"
VIAddVersionKey "FileDescription" "${WORKER_DESCRIPTION}"
VIAddVersionKey "CompanyName" "${PUBLISHER}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "InternalName" "FileOrbit Setup Worker"
VIAddVersionKey "LegalCopyright" "${PUBLISHER}"

!define PRODUCT "Software\FileOrbit"
!define RUN "Software\Microsoft\Windows\CurrentVersion\Run"
!define UNINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\FileOrbit"
!define HANDLER "Software\Classes\*\shellex\ContextMenuHandlers\FileOrbitActions"
!define LEGACY_HANDLER "Software\Classes\*\shellex\ContextMenuHandlers\FileOrbit"
!define FOLDER_HANDLER "Software\Classes\Directory\shellex\ContextMenuHandlers\FileOrbit"
!define FOLDER_VERB "Software\Classes\Directory\shell\FileOrbit"
!define FOLDER_LABEL "FileOrbit: Folder tools"
!define LEGACY_CLSID "{806D2C2B-BF07-4AAA-B780-CF51BABA9B5D}"
!define LEGACY_COM "Software\Classes\CLSID\${LEGACY_CLSID}"
!define COM "Software\Classes\CLSID\${CLSID}"
Var PriorVersion
Var PriorHandler
Var PriorLegacyHandler
Var PriorFolderHandler
Var PriorFolderLabel
Var PriorFolderIcon
Var PriorFolderModel
Var PriorFolderCommand
Var PriorCom
Var PriorComLabel
Var PriorThreading
Var PriorStart

!define MUI_PAGE_CUSTOMFUNCTION_SHOW un.FileOrbitConfirm
!define MUI_UNCONFIRMPAGE_TEXT_TOP "Remove FileOrbit and its Explorer shortcuts? Your files and exports will stay."
!insertmacro MUI_UNPAGE_CONFIRM
!define MUI_PAGE_CUSTOMFUNCTION_SHOW un.FileOrbitProgress
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!include "uninstall-ui.nsh"

!macro InstallStatus grade note
   ClearErrors
   FileOpen $R5 "$EXEDIR\state.txt" w
   IfErrors +3
   FileWrite $R5 "${grade}|${note}$\r$\n"
   FileClose $R5
!macroend

Section "FileOrbit and offline engines" Core
    SectionIn RO
    !insertmacro InstallStatus 12 "Installing local application files..."
    ReadRegStr $R1 HKCU "${PRODUCT}" "Version"
    SetOutPath "$INSTDIR\versions\${VERSION}"
    ClearErrors
    File /r "${STAGE}\payload\*"
    IfErrors install_fail
    !insertmacro InstallStatus 51 "Checking the installed payload..."
    nsExec::ExecToStack '"$INSTDIR\versions\${VERSION}\runtime\python.exe" "$INSTDIR\versions\${VERSION}\verify_payload.py"'
    Pop $0
    Pop $2
    StrCmp $0 "0" +2
      Goto install_fail
    !insertmacro InstallStatus 72 "Writing the launcher and shortcuts..."
    SetOutPath "$INSTDIR"
    File "${STAGE}\FileOrbit.exe"
    File "fileorbit.ico"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortcut "$SMPROGRAMS\FileOrbit.lnk" "$INSTDIR\FileOrbit.exe" "" "$INSTDIR\fileorbit.ico"
    WriteRegStr HKCU "${UNINST}" "DisplayName" "${RELEASE_LABEL}"
    WriteRegStr HKCU "${UNINST}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${UNINST}" "Publisher" "${PUBLISHER}"
    WriteRegStr HKCU "${UNINST}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINST}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${UNINST}" "DisplayIcon" "$INSTDIR\fileorbit.ico"
    WriteRegStr HKCU "${UNINST}" "NoModify" "1"
    IfErrors install_fail
    Goto install_ok
install_fail:
    StrCmp $R1 "${VERSION}" +2
      RMDir /r "$INSTDIR\versions\${VERSION}"
    StrCmp $R1 "" +2
      WriteRegStr HKCU "${PRODUCT}" "Version" "$R1"
    !insertmacro InstallStatus 1 "FileOrbit could not install or validate its local files."
    DetailPrint "$2"
    SetErrorLevel 1
    Abort
install_ok:
SectionEnd

Section "Add FileOrbit to File Explorer" Explorer
    !insertmacro InstallStatus 82 "Registering the right-click command..."
    ClearErrors
    WriteRegStr HKCU "${COM}" "" "FileOrbit Explorer Command"
    WriteRegStr HKCU "${COM}\InprocServer32" "" "$INSTDIR\versions\${VERSION}\FileOrbitBridge.dll"
    WriteRegStr HKCU "${COM}\InprocServer32" "ThreadingModel" "Apartment"
    WriteRegStr HKCU "${HANDLER}" "" "${CLSID}"
    ; A selected directory should have a working verb even if Explorer has
    ; a prior in-process bridge mapped or refuses to load shell DLLs.
    WriteRegStr HKCU "${FOLDER_VERB}" "" "${FOLDER_LABEL}"
    WriteRegStr HKCU "${FOLDER_VERB}" "MultiSelectModel" "Single"
    WriteRegStr HKCU "${FOLDER_VERB}" "Icon" '"$INSTDIR\fileorbit.ico"'
    WriteRegStr HKCU "${FOLDER_VERB}\command" "" '"$INSTDIR\FileOrbit.exe" --folder "%1"'
    IfErrors explorer_fail
    DeleteRegKey HKCU "${LEGACY_HANDLER}"
    ReadRegStr $0 HKCU "${LEGACY_HANDLER}" ""
    StrCmp $0 "" 0 explorer_fail
    DeleteRegKey HKCU "${FOLDER_HANDLER}"
    ReadRegStr $0 HKCU "${FOLDER_HANDLER}" ""
    StrCmp $0 "" 0 explorer_fail
    ReadRegStr $0 HKCU "${HANDLER}" ""
    StrCmp $0 "${CLSID}" 0 explorer_fail
    ReadRegStr $0 HKCU "${FOLDER_VERB}" ""
    StrCmp $0 "${FOLDER_LABEL}" 0 explorer_fail
    ReadRegStr $0 HKCU "${FOLDER_VERB}" "MultiSelectModel"
    StrCmp $0 "Single" 0 explorer_fail
    ReadRegStr $0 HKCU "${FOLDER_VERB}" "Icon"
    StrCmp $0 '"$INSTDIR\fileorbit.ico"' 0 explorer_fail
    ReadRegStr $0 HKCU "${FOLDER_VERB}\command" ""
    StrCmp $0 '"$INSTDIR\FileOrbit.exe" --folder "%1"' explorer_ok
explorer_fail:
    Call RestorePriorChoices
    !insertmacro InstallStatus 82 "Windows refused to register the right-click command."
    SetErrorLevel 2
    Abort
explorer_ok:
SectionEnd

Section "Start FileOrbit when I sign in" Startup
    !insertmacro InstallStatus 91 "Applying your sign-in preference..."
    StrCpy $0 '"$INSTDIR\FileOrbit.exe" --tray'
    StrLen $1 $0
    ${If} $1 > 260
      Goto startup_fail
    ${EndIf}
    ClearErrors
    WriteRegStr HKCU "${RUN}" "FileOrbit" '$0'
    IfErrors startup_fail
    ReadRegStr $1 HKCU "${RUN}" "FileOrbit"
    StrCmp $1 $0 startup_ok
startup_fail:
    Call RestorePriorChoices
    !insertmacro InstallStatus 91 "Windows refused the sign-in preference."
    SetErrorLevel 3
    Abort
startup_ok:
SectionEnd

Section /o "Create a desktop shortcut" Shortcut
    CreateShortcut "$DESKTOP\FileOrbit.lnk" "$INSTDIR\FileOrbit.exe" "" "$INSTDIR\fileorbit.ico"
SectionEnd

Function .onInit
    SetShellVarContext current
    SetRegView 64
    ${IfNot} ${AtLeastWin10}
      !insertmacro InstallStatus 1 "FileOrbit requires Windows 10 or 11 x64."
      SetErrorLevel 4
      Abort
    ${EndIf}
    System::Call 'kernel32::GetCurrentProcess() p.r0'
    System::Call 'kernel32::IsWow64Process2(p r0, *i .r1, *i .r2) i.r3'
    ${If} $3 = 0
    ${OrIf} $2 != 34404
      !insertmacro InstallStatus 1 "FileOrbit requires an x64 Windows computer."
      SetErrorLevel 4
      Abort
    ${EndIf}
    ReadRegStr $PriorVersion HKCU "${PRODUCT}" "Version"
    ReadRegStr $PriorHandler HKCU "${HANDLER}" ""
    ReadRegStr $PriorLegacyHandler HKCU "${LEGACY_HANDLER}" ""
    ReadRegStr $PriorFolderHandler HKCU "${FOLDER_HANDLER}" ""
    ReadRegStr $PriorFolderLabel HKCU "${FOLDER_VERB}" ""
    ReadRegStr $PriorFolderIcon HKCU "${FOLDER_VERB}" "Icon"
    ReadRegStr $PriorFolderModel HKCU "${FOLDER_VERB}" "MultiSelectModel"
    ReadRegStr $PriorFolderCommand HKCU "${FOLDER_VERB}\command" ""
    ReadRegStr $PriorCom HKCU "${COM}\InprocServer32" ""
    ReadRegStr $PriorComLabel HKCU "${COM}" ""
    ReadRegStr $PriorThreading HKCU "${COM}\InprocServer32" "ThreadingModel"
    ReadRegStr $PriorStart HKCU "${RUN}" "FileOrbit"
    ${If} $PriorVersion != ""
      Exec '"$INSTDIR\FileOrbit.exe" --stop'
      Sleep 1000
      ReadRegStr $1 HKCU "${RUN}" "FileOrbit"
      ${If} $1 == ""
        !insertmacro UnselectSection ${Startup}
      ${EndIf}
      ${If} $PriorHandler != "${CLSID}"
      ${AndIf} $PriorLegacyHandler != "${LEGACY_CLSID}"
        !insertmacro UnselectSection ${Explorer}
      ${EndIf}
      IfFileExists "$DESKTOP\FileOrbit.lnk" 0 +2
        !insertmacro SelectSection ${Shortcut}
    ${EndIf}
    ReadEnvStr $0 "FILEORBIT_SETUP_EXPLORER"
    ${If} $0 == "1"
        !insertmacro SelectSection ${Explorer}
    ${ElseIf} $0 == "0"
        !insertmacro UnselectSection ${Explorer}
    ${EndIf}
    ReadEnvStr $0 "FILEORBIT_SETUP_STARTUP"
    ${If} $0 == "1"
        !insertmacro SelectSection ${Startup}
    ${ElseIf} $0 == "0"
        !insertmacro UnselectSection ${Startup}
    ${EndIf}
FunctionEnd

Function RestorePriorChoices
    ${If} $PriorStart != ""
        WriteRegStr HKCU "${RUN}" "FileOrbit" "$PriorStart"
    ${Else}
        DeleteRegValue HKCU "${RUN}" "FileOrbit"
    ${EndIf}
    ${If} $PriorHandler != ""
        WriteRegStr HKCU "${HANDLER}" "" "$PriorHandler"
    ${Else}
        DeleteRegKey HKCU "${HANDLER}"
    ${EndIf}
    ${If} $PriorLegacyHandler != ""
        WriteRegStr HKCU "${LEGACY_HANDLER}" "" "$PriorLegacyHandler"
    ${Else}
        DeleteRegKey HKCU "${LEGACY_HANDLER}"
    ${EndIf}
    ${If} $PriorFolderHandler != ""
        WriteRegStr HKCU "${FOLDER_HANDLER}" "" "$PriorFolderHandler"
    ${Else}
        DeleteRegKey HKCU "${FOLDER_HANDLER}"
    ${EndIf}
    ${If} $PriorFolderLabel != ""
    ${OrIf} $PriorFolderIcon != ""
    ${OrIf} $PriorFolderModel != ""
    ${OrIf} $PriorFolderCommand != ""
        WriteRegStr HKCU "${FOLDER_VERB}" "" "$PriorFolderLabel"
        WriteRegStr HKCU "${FOLDER_VERB}" "MultiSelectModel" "$PriorFolderModel"
        WriteRegStr HKCU "${FOLDER_VERB}" "Icon" "$PriorFolderIcon"
        WriteRegStr HKCU "${FOLDER_VERB}\command" "" "$PriorFolderCommand"
    ${Else}
        DeleteRegKey HKCU "${FOLDER_VERB}"
    ${EndIf}
    ${If} $PriorCom != ""
        WriteRegStr HKCU "${COM}" "" "$PriorComLabel"
        WriteRegStr HKCU "${COM}\InprocServer32" "" "$PriorCom"
        WriteRegStr HKCU "${COM}\InprocServer32" "ThreadingModel" "$PriorThreading"
    ${Else}
        DeleteRegKey HKCU "${COM}"
    ${EndIf}
    ${If} $PriorVersion != ""
        WriteRegStr HKCU "${PRODUCT}" "Version" "$PriorVersion"
        WriteRegStr HKCU "${UNINST}" "DisplayVersion" "$PriorVersion"
    ${Else}
        DeleteRegValue HKCU "${PRODUCT}" "Version"
    ${EndIf}
    System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
FunctionEnd

Function .onInstSuccess
    ${IfNot} ${SectionIsSelected} ${Explorer}
      DeleteRegKey HKCU "${HANDLER}"
      DeleteRegKey HKCU "${LEGACY_HANDLER}"
      DeleteRegKey HKCU "${FOLDER_HANDLER}"
      DeleteRegKey HKCU "${FOLDER_VERB}"
      DeleteRegKey HKCU "${COM}"
      ReadRegStr $0 HKCU "${FOLDER_VERB}\command" ""
      StrCmp $0 "" +2
        Goto registration_fail
      ReadRegStr $0 HKCU "${FOLDER_HANDLER}" ""
      StrCmp $0 "" +2
        Goto registration_fail
      ReadRegStr $0 HKCU "${HANDLER}" ""
      StrCmp $0 "" +2
        Goto registration_fail
      ReadRegStr $0 HKCU "${LEGACY_HANDLER}" ""
      StrCmp $0 "" +2
        Goto registration_fail
    ${EndIf}
    ${IfNot} ${SectionIsSelected} ${Startup}
      DeleteRegValue HKCU "${RUN}" "FileOrbit"
      ReadRegStr $0 HKCU "${RUN}" "FileOrbit"
      StrCmp $0 "" +2
        Goto registration_fail
    ${EndIf}
    ${IfNot} ${SectionIsSelected} ${Shortcut}
      Delete "$DESKTOP\FileOrbit.lnk"
    ${EndIf}
    ClearErrors
    WriteRegStr HKCU "${PRODUCT}" "Version" "${VERSION}"
    IfErrors registration_fail
    ; Keep the old COM class intact until commit so a failed upgrade can
    ; restore its handler value without needing to reconstruct the old class.
    DeleteRegKey HKCU "${LEGACY_COM}"
    System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
    !insertmacro InstallStatus 100 "FileOrbit is ready."
    ; Launch only after committing the active version and selected settings.
    ; Do not re-enable startup for an existing user who had turned it off.
    ${If} ${SectionIsSelected} ${Startup}
      Exec '"$INSTDIR\FileOrbit.exe" --tray'
    ${EndIf}
    Return
registration_fail:
    Call RestorePriorChoices
    !insertmacro InstallStatus 96 "Setup could not apply the selected Windows registration."
    SetErrorLevel 5
FunctionEnd

Section "Uninstall"
    SetShellVarContext current
    SetRegView 64
    Exec '"$INSTDIR\FileOrbit.exe" --stop'
    Sleep 1000
    DeleteRegKey HKCU "${HANDLER}"
    DeleteRegKey HKCU "${LEGACY_HANDLER}"
    DeleteRegKey HKCU "${FOLDER_HANDLER}"
    DeleteRegKey HKCU "${FOLDER_VERB}"
    DeleteRegKey HKCU "${COM}"
    DeleteRegKey HKCU "${LEGACY_COM}"
    DeleteRegValue HKCU "${RUN}" "FileOrbit"
    DeleteRegKey HKCU "${PRODUCT}"
    Delete "$DESKTOP\FileOrbit.lnk"
    Delete "$SMPROGRAMS\FileOrbit.lnk"
    System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
    Delete "$INSTDIR\FileOrbit.exe"
    Delete "$INSTDIR\fileorbit.ico"
    RMDir /r "$INSTDIR\versions"
    IfFileExists "$INSTDIR\FileOrbit.exe" remove_incomplete
    IfFileExists "$INSTDIR\versions\*.*" remove_incomplete
    DeleteRegKey HKCU "${UNINST}"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
    RMDir /r "$LOCALAPPDATA\FileOrbit\IPC"
    ; Preferences are retained by design. No second confirmation.
    Goto end_un
remove_incomplete:
    SetErrorLevel 6
    MessageBox MB_ICONSTOP|MB_OK "Some FileOrbit files are still in use. Close FileOrbit and any File Explorer windows, then try Uninstall again. Your files were not changed." /SD IDOK
    Abort
end_un:
SectionEnd
