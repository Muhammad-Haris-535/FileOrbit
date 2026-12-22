/* Synthetic test target: explicitly implements the Win32 PrintWindow contract.
 * Built/run in a disposable GUI environment; never installed by File Orbit. */
#define _UNICODE
#include <windows.h>
#include <wchar.h>

static unsigned ticks;

static void draw(HWND window, HDC dc) {
    RECT r;
    HBRUSH purple = CreateSolidBrush(RGB(128,39,164));
    HBRUSH green = CreateSolidBrush(RGB(73,219,48));
    GetClientRect(window, &r);
    FillRect(dc, &r, purple);
    RECT tag = { 12, 12, 140, 77 };
    FillRect(dc, &tag, green);
    SetBkMode(dc, TRANSPARENT);
    SetTextColor(dc, RGB(255,255,255));
    wchar_t label[64];
    wsprintfW(label, L"FILE ORBIT TEST FRAME %04u", ticks);
    TextOutW(dc, 80, 130, label, lstrlenW(label));
    DeleteObject(purple);
    DeleteObject(green);
}

static LRESULT CALLBACK callback(HWND window, UINT message, WPARAM w, LPARAM l) {
    switch (message) {
    case WM_PAINT: {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(window, &ps);
        draw(window, dc);
        EndPaint(window, &ps);
        return 0;
    }
    case WM_PRINT:
    case WM_PRINTCLIENT:
        draw(window, (HDC)w);
        return 0;
    case WM_TIMER:
        ticks++;
        InvalidateRect(window, NULL, FALSE);
        return 0;
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    default:
        return DefWindowProcW(window, message, w, l);
    }
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE previous, PWSTR args, int show) {
    (void)previous; (void)args; (void)show;
    WNDCLASSW cls = {0};
    cls.lpfnWndProc = callback;
    cls.hInstance = inst;
    cls.hCursor = LoadCursorW(NULL, IDC_ARROW);
    cls.lpszClassName = L"FileOrbitRecordingSyntheticTestFixture";
    if (!RegisterClassW(&cls)) return 1;
    HWND window = CreateWindowW(cls.lpszClassName, L"File Orbit synthetic purple recording target",
        WS_OVERLAPPEDWINDOW | WS_VISIBLE, 92, 180, 370, 273, NULL, NULL, inst, NULL);
    if (!window) return 2;
    SetTimer(window, 1, 120, NULL);
    MSG event;
    while (GetMessageW(&event, NULL, 0, 0) > 0) {
        TranslateMessage(&event);
        DispatchMessageW(&event);
    }
    return 0;
}
