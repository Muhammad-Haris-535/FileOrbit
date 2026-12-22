!ifndef FO_UNINSTALL_UI_NSH
!define FO_UNINSTALL_UI_NSH
; User-facing pages are styled in situ on the NSIS engine's only window.
; Real standard buttons, default Safe Cancel, and a native animated
; progress bar preserve keyboard, accessibility, /S, and exit-code behavior.
!include "nsDialogs.nsh"
Var fo.UnPage
Var fo.UnW
Var fo.UnH
Var fo.UnTint
Var fo.UnBodyFont
Var fo.UnTitleFont
Var fo.UnBrandFont
Var fo.UnIcon
Var fo.UnPhase
Var fo.UnReason

!macro FoUnPhase note
    ${If} $fo.UnPhase != 0
    ${AndIf} $fo.UnPhase != ""
        SendMessage $fo.UnPhase ${WM_SETTEXT} 0 'STR:${note}'
    ${EndIf}
!macroend

!macro FoUnText handle string x y w h style font tone
    System::Call 'user32::CreateWindowExW(i 0, w "STATIC", w "${string}", i ${style}, i ${x}, i ${y}, i ${w}, i ${h}, p $fo.UnPage, p 0, p 0, p 0) p.r${handle}'
    SendMessage $${handle} ${WM_SETFONT} ${font} 0
    ${If} $fo.UnTint == 1
        SetCtlColors $${handle} "${tone}" "F1F3F2"
    ${EndIf}
!macroend

Function un.FileOrbitFrame
    ; Caller sets fo.UnPage and checks the measured client rectangle afterward.
    StrCpy $fo.UnW 0
    StrCpy $fo.UnH 0
    ${If} $fo.UnPage == 0
        Return
    ${EndIf}
    System::Call '*(i 0, i 0, i 0, i 0) p.r0'
    ${If} $0 == 0
        Return
    ${EndIf}
    System::Call 'user32::GetClientRect(p $HWNDPARENT, p r0) i.r1'
    System::Call '*$0(i, i, i .r3, i .r4)'
    System::Free $0
    ${If} $1 == 0
    ${OrIf} $3 < 260
    ${OrIf} $4 < 200
        Return
    ${EndIf}
    StrCpy $fo.UnW $3
    StrCpy $fo.UnH $4
    StrCpy $fo.UnTint 0
    System::Call '*(i 0, i 0, p 0) p.r0'
    ${If} $0 != 0
        ; sizeof(HIGHCONTRASTW) is 16 in the AMD64 worker.
        System::Call '*$0(i 16, i 0, p 0)'
        System::Call 'user32::SystemParametersInfoW(i 0x42, i 16, p r0, i 0) i.r1'
        System::Call '*$0(i, i .r2, p)'
        System::Free $0
        IntOp $2 $2 & 1
        ${If} $1 != 0
        ${AndIf} $2 == 0
            StrCpy $fo.UnTint 1
        ${EndIf}
    ${EndIf}
    ${If} $fo.UnTint == 1
        SetCtlColors $HWNDPARENT "" "F1F3F2"
        SetCtlColors $fo.UnPage "" "F1F3F2"
        ; Windows 11 compositor chrome; unsupported Windows/compatibility
        ; layers retain the equivalent neutral palette and native controls.
        System::Call 'dwmapi::DwmSetWindowAttribute(p $HWNDPARENT, i 33, *i 2, i 4) i'
        System::Call 'dwmapi::DwmSetWindowAttribute(p $HWNDPARENT, i 38, *i 3, i 4) i'
        System::Call 'dwmapi::DwmSetWindowAttribute(p $HWNDPARENT, i 34, *i 0x00DDDFDD, i 4) i'
    ${EndIf}
    ${If} $fo.UnBodyFont == ""
        CreateFont $fo.UnBodyFont "Segoe UI" 10 400
        CreateFont $fo.UnTitleFont "Segoe UI" 21 600
        CreateFont $fo.UnBrandFont "Segoe UI" 11 600
    ${EndIf}
    ; NSIS versions expose different template header/divider controls.
    ; Hide every direct wizard child except the live pane and our two actual
    ; dialog buttons. Progress pane children remain available to the engine.
    System::Call 'user32::GetWindow(p $HWNDPARENT, i 5) p.r0' ; GW_CHILD
    ${DoWhile} $0 != 0
        System::Call 'user32::GetWindow(p r0, i 2) p.r1' ; GW_HWNDNEXT
        ${If} $0 != $fo.UnPage
        ${AndIf} $0 != $mui.Button.Next
        ${AndIf} $0 != $mui.Button.Cancel
            ShowWindow $0 ${SW_HIDE}
        ${EndIf}
        StrCpy $0 $1
    ${Loop}
    ; The app page covers the full client area, not only the wizard body.
    System::Call 'user32::SetWindowPos(p $fo.UnPage, p 0, i 0, i 0, i $fo.UnW, i $fo.UnH, i 0x50) i'
FunctionEnd

!ifdef FO_LINKEDIN_URL
Function un.OpenLinkedIn
    Pop $0 ; The clicked nsDialogs link HWND.
    ClearErrors
    ExecShell "open" "${FO_LINKEDIN_URL}"
    ${If} ${Errors}
        MessageBox MB_ICONINFORMATION|MB_OK "Windows could not open LinkedIn in your browser."
    ${EndIf}
FunctionEnd
!endif

Function un.FileOrbitConfirm
!ifdef FO_LINKEDIN_URL
    nsDialogs::Create 1018
    Pop $fo.UnPage
    ${If} $fo.UnPage == error
        ; Exit safely; proceeding without the confirmation page is not OK.
        Quit
    ${EndIf}
    GetDlgItem $mui.Button.Next $HWNDPARENT 1
    GetDlgItem $mui.Button.Cancel $HWNDPARENT 2
!else
    StrCpy $fo.UnPage $mui.UnConfirmPage
!endif
    Call un.FileOrbitFrame
    ${If} $fo.UnW == 0
!ifdef FO_LINKEDIN_URL
        Quit
!else
        Return
!endif
    ${EndIf}
    ; Keep the confirmation's content entirely above the native footer.
    ; A compositor can repaint the page without ever obscuring either button.
    IntOp $6 $fo.UnH * 75
    IntOp $6 $6 / 100
    System::Call 'user32::SetWindowPos(p $fo.UnPage, p 0, i 0, i 0, i $fo.UnW, i r6, i 0x50) i'
!ifndef FO_LINKEDIN_URL
    ShowWindow $mui.UnConfirmPage.Text ${SW_HIDE}
    ShowWindow $mui.UnConfirmPage.DirectoryText ${SW_HIDE}
    ShowWindow $mui.UnConfirmPage.Directory ${SW_HIDE}
!endif
    System::Call 'user32::SetWindowTextW(p $HWNDPARENT, w "FilesOrbit  |  Uninstall") i'

    ; All layout positions are proportional to the actual client size so
    ; the confirmation stays consistent at different Windows DPI settings.
    IntOp $0 $fo.UnW / 12
    IntOp $1 $fo.UnH / 6
    IntOp $2 $fo.UnH / 8
    IntOp $3 $fo.UnW / 11
    ; Use FileOrbit's actual installed ICO, never the generic NSIS fallback.
    ; Keep this process-owned HICON alive across confirmation and progress.
    StrCpy $4 "$INSTDIR\fileorbit.ico"
    System::Call 'user32::LoadImageW(p 0, w r4, i 1, i 0, i 0, i 0x0050) p.r4'
    StrCpy $fo.UnIcon $4
    ${If} $4 != 0
        SendMessage $HWNDPARENT ${WM_SETICON} 0 $fo.UnIcon
        SendMessage $HWNDPARENT ${WM_SETICON} 1 $fo.UnIcon
        System::Call 'user32::CreateWindowExW(i 0, w "STATIC", w "", i 0x50000203, i r0, i r1, i r3, i r2, p $fo.UnPage, p 0, p 0, p 0) p.r5'
        SendMessage $5 ${STM_SETICON} $fo.UnIcon 0
        ${If} $fo.UnTint == 1
            SetCtlColors $5 "" "F1F3F2"
        ${EndIf}
        IntOp $0 $0 + $3
        IntOp $0 $0 + 4
    ${EndIf}
    IntOp $3 $fo.UnW * 5
    IntOp $3 $3 / 8
    !insertmacro FoUnText 5 "FILE ORBIT  /  APP REMOVAL" r0 r1 r3 r2 0x50000200 $fo.UnBrandFont "252B28"
    IntOp $0 $fo.UnW / 12
    IntOp $3 2 * $0
    IntOp $3 $fo.UnW - $3
    IntOp $1 $fo.UnH * 36
    IntOp $1 $1 / 100
    IntOp $2 $fo.UnH / 6
    !insertmacro FoUnText 5 "Uninstall FilesOrbit?" r0 r1 r3 r2 0x50000200 $fo.UnTitleFont "202421"
    IntOp $1 $1 + $2
    IntOp $2 $fo.UnH * 15
    IntOp $2 $2 / 100
    !insertmacro FoUnText 5 "Remove the app, its Explorer actions and startup entry.$\r$\nYour files, exports, and preferences will stay." r0 r1 r3 r2 0x50000000 $fo.UnBodyFont "525C55"

    ; A missing profile still displays the requested developer credit.
    ; Only the name is interactive when a verified profile is configured.
    IntOp $1 $fo.UnH * 67
    IntOp $1 $1 / 100
    IntOp $2 $fo.UnH * 8
    IntOp $2 $2 / 100
    IntOp $3 $fo.UnW * 31
    IntOp $3 $3 / 100
    !insertmacro FoUnText 5 "Developed by:" r0 r1 r3 r2 0x50000200 $fo.UnBodyFont "525C55"
    IntOp $4 $0 + $3
    IntOp $3 $fo.UnW * 45
    IntOp $3 $3 / 100
!ifdef FO_LINKEDIN_URL
    ${NSD_CreateLink} 0 0 1 1 "Muhammad Haris"
    Pop $5
    ${If} $5 != 0
    ${AndIf} $5 != error
        System::Call 'user32::MoveWindow(p r5, i r4, i r1, i r3, i r2, i 1) i'
        SendMessage $5 ${WM_SETFONT} $fo.UnBodyFont 1
        ${If} $fo.UnTint == 1
            SetCtlColors $5 "214A91" "F1F3F2"
        ${EndIf}
        ${NSD_OnClick} $5 un.OpenLinkedIn
    ${Else}
        !insertmacro FoUnText 5 "Muhammad Haris" r4 r1 r3 r2 0x50000200 $fo.UnBodyFont "525C55"
    ${EndIf}
!else
    !insertmacro FoUnText 5 "Muhammad Haris" r4 r1 r3 r2 0x50000200 $fo.UnBodyFont "525C55"
!endif

    ; Restyle the engine's actual controls instead of creating copies.
    ; ID 2 (Cancel) is safest when a keyboard user first presses Enter.
    IntOp $1 $fo.UnH * 4
    IntOp $1 $1 / 5
    IntOp $2 $fo.UnW / 4
    IntOp $3 $fo.UnH / 9
    IntOp $4 $fo.UnW - $0
    IntOp $4 $4 - $2
    IntOp $5 $fo.UnW / 40
    IntOp $5 $4 - $5
    IntOp $5 $5 - $2
    SendMessage $mui.Button.Next ${WM_SETTEXT} 0 "STR:Uninstall"
    SendMessage $mui.Button.Cancel ${WM_SETTEXT} 0 "STR:Cancel"
    SendMessage $mui.Button.Next ${WM_SETFONT} $fo.UnBrandFont 0
    SendMessage $mui.Button.Cancel ${WM_SETFONT} $fo.UnBodyFont 0
    System::Call 'user32::SetWindowPos(p $mui.Button.Cancel, p 0, i r5, i r1, i r2, i r3, i 0x50) i'
    System::Call 'user32::SetWindowPos(p $mui.Button.Next, p 0, i r4, i r1, i r2, i r3, i 0x50) i'
    SendMessage $mui.Button.Next ${BM_SETSTYLE} ${BS_PUSHBUTTON} 1
    SendMessage $mui.Button.Cancel ${BM_SETSTYLE} ${BS_DEFPUSHBUTTON} 1
    ; DM_SETDEFID and WM_NEXTDLGCTL use true native dialog semantics.
    SendMessage $HWNDPARENT 0x0401 2 0
    System::Call 'user32::PostMessageW(p $HWNDPARENT, i ${WM_NEXTDLGCTL}, p $mui.Button.Cancel, p 1) i'
!ifdef FO_LINKEDIN_URL
    nsDialogs::Show
!endif
FunctionEnd

Function un.FileOrbitProgress
    StrCpy $fo.UnPage $mui.InstFilesPage
    ${If} $mui.InstFilesPage.ProgressBar == 0
        Return
    ${EndIf}
    Call un.FileOrbitFrame
    ${If} $fo.UnW == 0
        Return
    ${EndIf}
    ShowWindow $mui.Button.Next ${SW_HIDE}
    ShowWindow $mui.Button.Cancel ${SW_HIDE}
    ShowWindow $mui.InstFilesPage.Text ${SW_HIDE}
    ShowWindow $mui.InstFilesPage.ShowLogButton ${SW_HIDE}
    ShowWindow $mui.InstFilesPage.Log ${SW_HIDE}

    System::Call 'user32::SetWindowTextW(p $HWNDPARENT, w "FilesOrbit  |  Uninstall") i'
    IntOp $1 $fo.UnH * 23
    IntOp $1 $1 / 100
    IntOp $2 $fo.UnH / 8
    !insertmacro FoUnText 5 "FILE ORBIT  /  APP REMOVAL" 0 r1 $fo.UnW r2 0x50000201 $fo.UnBrandFont "4C5651"
    IntOp $1 $fo.UnH * 39
    IntOp $1 $1 / 100
    IntOp $2 $fo.UnH / 7
    !insertmacro FoUnText 5 "Uninstalling FilesOrbit" 0 r1 $fo.UnW r2 0x50000201 $fo.UnTitleFont "202421"
    IntOp $1 $fo.UnH * 58
    IntOp $1 $1 / 100
    IntOp $2 $fo.UnH / 10
    !insertmacro FoUnText 5 "Preparing removal…" 0 r1 $fo.UnW r2 0x50000201 $fo.UnBodyFont "525C55"
    StrCpy $fo.UnPhase $5
    IntOp $1 $fo.UnH * 73
    IntOp $1 $1 / 100
    IntOp $4 $fo.UnW / 6
    IntOp $2 $fo.UnW - $4
    IntOp $2 $2 - $4
    IntOp $3 $fo.UnH / 30
    System::Call 'user32::MoveWindow(p $mui.InstFilesPage.ProgressBar, i r4, i r1, i r2, i r3, i 1) i'
    ShowWindow $mui.InstFilesPage.ProgressBar ${SW_SHOW}
    ; Prefer a smooth neutral native marquee and respect reduced motion.
    ; Keep NSIS's actual determinate indicator in high contrast/when off.
    System::Call 'user32::SystemParametersInfoW(i 0x1042, i 0, *i .r0, i 0) i.r1'
    ${If} $fo.UnTint == 1
    ${AndIf} $1 != 0
    ${AndIf} $0 != 0
        System::Call 'user32::GetWindowLongPtrW(p $mui.InstFilesPage.ProgressBar, i -16) p.r0'
        IntOp $0 $0 | 0x08 ; PBS_MARQUEE
        System::Call 'user32::SetWindowLongPtrW(p $mui.InstFilesPage.ProgressBar, i -16, p r0) p'
        SendMessage $mui.InstFilesPage.ProgressBar 0x040A 1 25 ; PBM_SETMARQUEE
    ${EndIf}
    SetAutoClose true
FunctionEnd

; Only shown when uninstall could not complete. No second click is required
; when everything was removed. Distinct status avoids a generic error box.
Function un.FileOrbitResult
    ${If} $fo.UnReason == ""
        Abort
    ${EndIf}
    nsDialogs::Create 1018
    Pop $fo.UnPage
    ${If} $fo.UnPage == error
        Abort
    ${EndIf}
    Call un.FileOrbitFrame
    ${If} $fo.UnW == 0
        Abort
    ${EndIf}
    System::Call 'user32::SetWindowTextW(p $HWNDPARENT, w "FilesOrbit  |  Uninstall") i'
    IntOp $6 $fo.UnH * 75
    IntOp $6 $6 / 100
    System::Call 'user32::SetWindowPos(p $fo.UnPage, p 0, i 0, i 0, i $fo.UnW, i r6, i 0x50) i'
    IntOp $0 $fo.UnW / 12
    IntOp $3 2 * $0
    IntOp $3 $fo.UnW - $3
    IntOp $1 $fo.UnH / 9
    IntOp $2 $fo.UnH / 11
    !insertmacro FoUnText 5 "FILE ORBIT  /  APP REMOVAL" r0 r1 r3 r2 0x50000200 $fo.UnBrandFont "4C5651"
    IntOp $1 $fo.UnH / 4
    IntOp $2 $fo.UnH / 6
    ${If} $fo.UnReason == "busy"
        !insertmacro FoUnText 5 "Setup is already open" r0 r1 r3 r2 0x50000200 $fo.UnTitleFont "202421"
    ${ElseIf} $fo.UnReason == "location"
        !insertmacro FoUnText 5 "App location not recognized" r0 r1 r3 r2 0x50000200 $fo.UnTitleFont "202421"
    ${Else}
        !insertmacro FoUnText 5 "Removal still pending" r0 r1 r3 r2 0x50000200 $fo.UnTitleFont "202421"
    ${EndIf}
    IntOp $1 $1 + $2
    IntOp $2 $fo.UnH / 4
    ${If} $fo.UnReason == "queued"
        !insertmacro FoUnText 5 "Windows could not remove an app file. FilesOrbit will retry once when you next sign in. If it remains listed, run Uninstall again. Your files and preferences stay." r0 r1 r3 r2 0x50000000 $fo.UnBodyFont "525C55"
    ${ElseIf} $fo.UnReason == "busy"
        !insertmacro FoUnText 5 "Wait for FilesOrbit Setup or another uninstall to finish, then try again. Nothing was removed." r0 r1 r3 r2 0x50000000 $fo.UnBodyFont "525C55"
    ${ElseIf} $fo.UnReason == "location"
        !insertmacro FoUnText 5 "No files were removed. Use Apps > Installed apps in Windows Settings to uninstall FilesOrbit from its installed location." r0 r1 r3 r2 0x50000000 $fo.UnBodyFont "525C55"
    ${Else}
        !insertmacro FoUnText 5 "Some app files could not be removed. Sign out and back in, then retry Uninstall from Windows Settings. Your files and preferences stay." r0 r1 r3 r2 0x50000000 $fo.UnBodyFont "525C55"
    ${EndIf}
    IntOp $1 $fo.UnH * 4
    IntOp $1 $1 / 5
    IntOp $2 $fo.UnW / 4
    IntOp $3 $fo.UnH / 9
    IntOp $4 $fo.UnW - $0
    IntOp $4 $4 - $2
    SendMessage $mui.Button.Next ${WM_SETTEXT} 0 "STR:Close"
    SendMessage $mui.Button.Next ${WM_SETFONT} $fo.UnBrandFont 0
    SendMessage $mui.Button.Next ${BM_SETSTYLE} ${BS_DEFPUSHBUTTON} 1
    System::Call 'user32::SetWindowPos(p $mui.Button.Next, p 0, i r4, i r1, i r2, i r3, i 0x50) i'
    ShowWindow $mui.Button.Cancel ${SW_HIDE}
    ShowWindow $mui.Button.Next ${SW_SHOW}
    EnableWindow $mui.Button.Next 1
    SendMessage $HWNDPARENT 0x0401 1 0
    System::Call 'user32::PostMessageW(p $HWNDPARENT, i ${WM_NEXTDLGCTL}, p $mui.Button.Next, p 1) i'
    nsDialogs::Show
FunctionEnd
!endif
