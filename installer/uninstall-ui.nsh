!ifndef FO_UNINSTALL_UI_NSH
!define FO_UNINSTALL_UI_NSH
; User-facing pages are styled in situ on the NSIS engine's only window.
; Real standard buttons, default Safe Cancel, and the native determinate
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

!macro FoUnText handle string x y w h style font tone
    System::Call 'user32::CreateWindowExW(i 0, w "STATIC", w "${string}", i ${style}, i ${x}, i ${y}, i ${w}, i ${h}, p $fo.UnPage, p 0, p 0, p 0) p.r${handle}'
    SendMessage $${handle} ${WM_SETFONT} ${font} 0
    ${If} $fo.UnTint == 1
        SetCtlColors $${handle} "${tone}" "F3F4F2"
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
        SetCtlColors $HWNDPARENT "" "F3F4F2"
        SetCtlColors $fo.UnPage "" "F3F4F2"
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

Function un.FileOrbitConfirm
    StrCpy $fo.UnPage $mui.UnConfirmPage
    Call un.FileOrbitFrame
    ${If} $fo.UnW == 0
        Return
    ${EndIf}
    ; Keep the confirmation's content entirely above the native footer.
    ; A compositor can repaint the page without ever obscuring either button.
    IntOp $6 $fo.UnH * 75
    IntOp $6 $6 / 100
    System::Call 'user32::SetWindowPos(p $fo.UnPage, p 0, i 0, i 0, i $fo.UnW, i r6, i 0x50) i'
    ShowWindow $mui.UnConfirmPage.Text ${SW_HIDE}
    ShowWindow $mui.UnConfirmPage.DirectoryText ${SW_HIDE}
    ShowWindow $mui.UnConfirmPage.Directory ${SW_HIDE}
    System::Call 'user32::SetWindowTextW(p $HWNDPARENT, w "Uninstall FileOrbit") i'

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
        IntOp $0 $0 + $3
        IntOp $0 $0 + 4
    ${EndIf}
    IntOp $3 $fo.UnW / 2
    !insertmacro FoUnText 5 "FileOrbit" r0 r1 r3 r2 0x50000200 $fo.UnBrandFont "252B28"
    IntOp $0 $fo.UnW / 12
    IntOp $3 2 * $0
    IntOp $3 $fo.UnW - $3
    IntOp $1 $fo.UnH * 36
    IntOp $1 $1 / 100
    IntOp $2 $fo.UnH / 6
    !insertmacro FoUnText 5 "Uninstall FileOrbit?" r0 r1 r3 r2 0x50000200 $fo.UnTitleFont "202421"
    IntOp $1 $1 + $2
    IntOp $2 $fo.UnH / 4
    !insertmacro FoUnText 5 "This removes the app and its Explorer shortcuts.$\r$\nYour files, exports, and saved preferences will stay." r0 r1 r3 r2 0x50000000 $fo.UnBodyFont "525C55"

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

    IntOp $1 $fo.UnH * 46
    IntOp $1 $1 / 100
    IntOp $2 $fo.UnH / 9
    !insertmacro FoUnText 5 "Uninstalling FileOrbit…" 0 r1 $fo.UnW r2 0x50000201 $fo.UnTitleFont "202421"
    IntOp $1 $fo.UnH * 63
    IntOp $1 $1 / 100
    IntOp $4 $fo.UnW / 6
    IntOp $2 $fo.UnW - $4
    IntOp $2 $2 - $4
    IntOp $3 $fo.UnH / 43
    ${If} $fo.UnTint == 1
        System::Call 'uxtheme::SetWindowTheme(p $mui.InstFilesPage.ProgressBar, w "", w "") i'
        SendMessage $mui.InstFilesPage.ProgressBar ${PBM_SETBARCOLOR} 0 0x003C8316
        SendMessage $mui.InstFilesPage.ProgressBar ${PBM_SETBKCOLOR} 0 0x00E8EAE7
    ${EndIf}
    System::Call 'user32::MoveWindow(p $mui.InstFilesPage.ProgressBar, i r4, i r1, i r2, i r3, i 1) i'
    ShowWindow $mui.InstFilesPage.ProgressBar ${SW_SHOW}
    SetAutoClose true
FunctionEnd
!endif
