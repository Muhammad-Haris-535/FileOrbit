// FileOrbit integration QA. Use only in an authorized, isolated interactive
// desktop with a synthetic file: the installed classic shell command opens UI.
// This exercises the registered COM bridge and real menu item, not Explorer's
// own menu surfaces or file-icon anchor. Link with -lmsimg32 for AlphaBlend.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shlobj.h>
#include <shellapi.h>
#include <cstdio>
#include <cwchar>
#include <cstring>
#include <string>
#include "../build/bridge-clsid.h"

template<class T> struct Com {
    T* p=nullptr;
    ~Com(){if(p)p->Release();}
    explicit operator bool() const {return p!=nullptr;}
};
static bool chk(const char* what,HRESULT hr) {
    std::printf("%s: 0x%08lx\n",what,static_cast<unsigned long>(hr));
    return SUCCEEDED(hr);
}
static bool check_menu_icon(HMENU menu) {
    MENUITEMINFOW item{};
    item.cbSize=sizeof(item);
    item.fMask=MIIM_BITMAP;
    DIBSECTION icon{};
    if(!GetMenuItemInfoW(menu,0,TRUE,&item) || !item.hbmpItem ||
       GetObjectW(item.hbmpItem,sizeof(icon),&icon)!=sizeof(icon) ||
       !icon.dsBm.bmBits || icon.dsBm.bmBitsPixel!=32 ||
       icon.dsBm.bmWidth<16 || icon.dsBm.bmWidth>64 ||
       icon.dsBm.bmHeight!=icon.dsBm.bmWidth) return false;
    const LONG n=icon.dsBm.bmWidth;
    const auto* pixels=static_cast<const BYTE*>(icon.dsBm.bmBits);
    const auto stride=icon.dsBm.bmWidthBytes;
    if(stride!=4*n) return false;
    int clear=0, edge=0, blue=0;
    for(LONG i=0;i<n*n*4;i+=4) {
        const BYTE* p=pixels+i;
        const int a=p[3];
        if(p[0]>a || p[1]>a || p[2]>a) return false;
        clear+=a==0; edge+=a>0 && a<224; blue+=a>240 && p[0]-p[2]>120;
    }
    if(!clear || !edge || !blue) return false;
    // Prove GDI composites this actual HMENU bitmap cleanly on dark and light.
    // One of these would inevitably fail with a pre-rendered white matte.
    BITMAPINFO out{};
    out.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
    out.bmiHeader.biWidth=n;
    out.bmiHeader.biHeight=-n;
    out.bmiHeader.biPlanes=1;
    out.bmiHeader.biBitCount=32;
    out.bmiHeader.biCompression=BI_RGB;
    void* output=nullptr;
    HBITMAP target=CreateDIBSection(nullptr,&out,DIB_RGB_COLORS,&output,nullptr,0);
    HDC input=CreateCompatibleDC(nullptr), dest=CreateCompatibleDC(nullptr);
    HGDIOBJ oldin=input?SelectObject(input,item.hbmpItem):nullptr;
    HGDIOBJ oldout=dest && target?SelectObject(dest,target):nullptr;
    bool ok=output && oldin && oldin!=HGDI_ERROR && oldout && oldout!=HGDI_ERROR;
    if(ok) {
        constexpr BYTE backgrounds[]={26,248};
        for(const BYTE background:backgrounds) {
            std::memset(output,background,4*n*n);
            if(!AlphaBlend(dest,0,0,n,n,input,0,0,n,n,{AC_SRC_OVER,0,255,AC_SRC_ALPHA})) {
                ok=false;break;
            }
            GdiFlush();
            // All three color channels at the top-left corner must remain
            // unchanged; the surrounding asset's premultiplication is checked above.
            const auto* bp=static_cast<const BYTE*>(output);
            if(bp[0]!=background || bp[1]!=background || bp[2]!=background) {
                ok=false;break;
            }
        }
    }
    if(oldin && oldin!=HGDI_ERROR) SelectObject(input,oldin);
    if(oldout && oldout!=HGDI_ERROR) SelectObject(dest,oldout);
    if(input) DeleteDC(input);
    if(dest) DeleteDC(dest);
    if(target) DeleteObject(target);
    std::printf("Menu icon: %ldx%ld 32-bit premultiplied DIB; clear=%d antialiased=%d branded=%d; dark/light GDI: %s\n",
        n,n,clear,edge,blue,ok?"PASS":"FAIL");
    return ok;
}
static int wait_for_wheel(ULONGLONG started,ULONGLONG sent) {
    do {
        const HWND wheel=FindWindowW(nullptr,L"FilesOrbit actions");
        if(wheel && IsWindowVisible(wheel)) {
            DWORD pid=0; GetWindowThreadProcessId(wheel,&pid);
            std::printf("Invoke return: %llu ms; visible HWND: %llu ms; Win32 resident PID: %lu\n",
                sent-started,GetTickCount64()-started,static_cast<unsigned long>(pid));
            return 0;
        }
        Sleep(10);
    } while(GetTickCount64()-started<45000);
    std::puts("Wheel did not open within 45 seconds.");
    return 11;
}
static bool check_folder_icon(PCWSTR path) {
    constexpr int n=16;
    const auto glyph=static_cast<HICON>(LoadImageW(nullptr,path,IMAGE_ICON,n,n,LR_LOADFROMFILE));
    BITMAPINFO fmt{};
    fmt.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
    fmt.bmiHeader.biWidth=n;
    fmt.bmiHeader.biHeight=-n;
    fmt.bmiHeader.biPlanes=1;
    fmt.bmiHeader.biBitCount=32;
    fmt.bmiHeader.biCompression=BI_RGB;
    void* bits=nullptr;
    HBITMAP bitmap=CreateDIBSection(nullptr,&fmt,DIB_RGB_COLORS,&bits,nullptr,0);
    HDC dc=CreateCompatibleDC(nullptr);
    HGDIOBJ previous=dc && bitmap?SelectObject(dc,bitmap):nullptr;
    bool ok=glyph && bits && previous && previous!=HGDI_ERROR;
    if(ok) {
        constexpr BYTE shades[]={43,248};
        for(const BYTE shade:shades) {
            std::memset(bits,shade,n*n*4);
            const bool drawn=DrawIconEx(dc,0,0,glyph,n,n,0,nullptr,DI_NORMAL)!=FALSE;
            GdiFlush();
            auto pixels=static_cast<const BYTE*>(bits);
            constexpr int corners[]={0,n-1,n*(n-1),n*n-1};
            for(const int corner:corners) {
                const auto px=pixels+4*corner;
                if(px[0]!=shade || px[1]!=shade || px[2]!=shade) ok=false;
            }
            bool branded=false;
            for(int i=0;i<n*n;++i) {
                const auto px=pixels+4*i;
                if(px[0]-px[2]>120) branded=true;
            }
            if(!drawn || !branded) ok=false;
        }
    }
    if(previous && previous!=HGDI_ERROR) SelectObject(dc,previous);
    if(dc) DeleteDC(dc);
    if(bitmap) DeleteObject(bitmap);
    if(glyph) DestroyIcon(glyph);
    std::printf("Folder ICO: real Win32 DrawIconEx on dark/light backgrounds: %s\n",ok?"PASS":"FAIL");
    return ok;
}
static int run_folder(PCWSTR folder) {
    const std::wstring selected(folder);
    if(selected.size()<4 || selected[1]!=L':' || selected[2]!=L'\\' ||
       selected.back()==L'\\' || selected.find(L'"')!=std::wstring::npos) {
        std::puts("Supply a normal absolute synthetic folder path, without a trailing slash.");
        return 13;
    }
    const DWORD attrs=GetFileAttributesW(folder);
    if(attrs==INVALID_FILE_ATTRIBUTES || !(attrs&FILE_ATTRIBUTE_DIRECTORY) ||
       (attrs&FILE_ATTRIBUTE_REPARSE_POINT)) return 13;
    if (FindWindowW(nullptr,L"FilesOrbit actions")) {
        std::puts("An existing wheel is open. Close it before a new sample.");
        return 9;
    }
    constexpr wchar_t verb_key[]=LR"(Software\Classes\Directory\shell\FileOrbit)";
    wchar_t label[256]{};
    DWORD size=sizeof(label);
    if(RegGetValueW(HKEY_CURRENT_USER,verb_key,nullptr,RRF_RT_REG_SZ,nullptr,label,&size)!=ERROR_SUCCESS ||
       std::wcscmp(label,L"FilesOrbit: Folder tools")!=0) return 14;
    const std::wstring cmd_key=std::wstring(verb_key)+L"\\command";
    wchar_t registered[32768]{};
    size=sizeof(registered);
    if(RegGetValueW(HKEY_CURRENT_USER,cmd_key.c_str(),nullptr,RRF_RT_REG_SZ,nullptr,registered,&size)!=ERROR_SUCCESS)
        return 14;
    PWSTR local=nullptr;
    if(FAILED(SHGetKnownFolderPath(FOLDERID_LocalAppData,0,nullptr,&local)) || !local) return 14;
    const std::wstring install=std::wstring(local)+LR"(\Programs\FileOrbit\)";
    const std::wstring launcher=install+L"FileOrbit.exe";
    CoTaskMemFree(local);
    const std::wstring prefix=L"\""+launcher+L"\" --folder \"";
    if(registered!=prefix+L"%1\"") {
        std::puts("The registered command differs from the installer contract.");
        return 14;
    }
    const std::wstring icon=install+L"fileorbit.ico";
    size=sizeof(label);
    if(RegGetValueW(HKEY_CURRENT_USER,verb_key,L"Icon",RRF_RT_REG_SZ,nullptr,label,&size)!=ERROR_SUCCESS ||
       label!=L"\""+icon+L"\"" || !check_folder_icon(icon.c_str())) return 15;
    // First use exactly the shell verb Explorer registers. Do not allow system
    // dialogs or mix a Wine compatibility fallback into native Windows results.
    SHELLEXECUTEINFOW action{};
    action.cbSize=sizeof(action);
    action.fMask=SEE_MASK_NOCLOSEPROCESS|SEE_MASK_FLAG_NO_UI|SEE_MASK_NOASYNC;
    action.lpVerb=L"FileOrbit";
    action.lpFile=folder;
    action.nShow=SW_SHOWNORMAL;
    const ULONGLONG started=GetTickCount64();
    const bool wine=GetProcAddress(GetModuleHandleW(L"ntdll.dll"),"wine_get_version")!=nullptr;
    if(ShellExecuteExW(&action)) {
        if(action.hProcess) CloseHandle(action.hProcess);
        std::puts("ShellExecuteExW activated the registered FileOrbit folder verb.");
        const int result=wait_for_wheel(started,GetTickCount64());
        if(result==0 || !wine) return result;
        std::puts("Wine did not deliver the folder verb to FileOrbit after ShellExecuteExW reported success.");
    } else {
        std::printf("ShellExecuteExW folder verb returned error %lu.\n",static_cast<unsigned long>(GetLastError()));
        if(!wine) return 13;
    }
    std::wstring argv=prefix+selected+L"\"";
    STARTUPINFOW opts{};
    opts.cb=sizeof(opts);
    PROCESS_INFORMATION proc{};
    const ULONGLONG direct=GetTickCount64();
    if(!CreateProcessW(launcher.c_str(),argv.data(),nullptr,nullptr,FALSE,0,nullptr,nullptr,&opts,&proc)) return 14;
    CloseHandle(proc.hThread);
    CloseHandle(proc.hProcess);
    std::puts("Wine fallback: checked the exact per-user verb and invoked its registered FileOrbit launcher without a command shell.");
    return wait_for_wheel(direct,GetTickCount64());
}
static int run(PCWSTR file,bool check_icon) {
    constexpr CLSID clsid=FO_BRIDGE_CLSID_INIT;
    struct Item {PIDLIST_ABSOLUTE p=nullptr; ~Item(){CoTaskMemFree(p);}} absolute;
    Com<IShellFolder> parent;
    Com<IDataObject> selection;
    Com<IShellExtInit> init;
    Com<IContextMenu> command;
    PCUITEMID_CHILD child=nullptr;
    if (!chk("Parse synthetic path",SHParseDisplayName(file,nullptr,&absolute.p,0,nullptr))) return 2;
    if (!chk("Bind parent folder",SHBindToParent(absolute.p,IID_IShellFolder,
        reinterpret_cast<void**>(&parent.p),&child))) return 3;
    if (!chk("Shell selection object",parent.p->GetUIObjectOf(nullptr,1,&child,IID_IDataObject,
        nullptr,reinterpret_cast<void**>(&selection.p)))) return 4;
    const HRESULT activation=CoCreateInstance(clsid,nullptr,CLSCTX_INPROC_SERVER,
        IID_IShellExtInit,reinterpret_cast<void**>(&init.p));
    if (!chk("Activate installed bridge",activation)) {
        // Some Wine prefixes do not project HKCU's COM view into HKCR.
        // Only then load the exact module named by its real per-user registration.
        if (!GetProcAddress(GetModuleHandleW(L"ntdll.dll"),"wine_get_version")) return 5;
        wchar_t path[32768]{};
        DWORD bytes=sizeof(path);
        const auto err=RegGetValueW(HKEY_CURRENT_USER,
          L"Software\\Classes\\CLSID\\" FO_BRIDGE_CLSID_W L"\\InprocServer32",
          nullptr,RRF_RT_REG_SZ,nullptr,path,&bytes);
        if (err!=ERROR_SUCCESS) return 5;
        const HMODULE module=LoadLibraryW(path);
        if (!module) return 5;
        using GetFactory=HRESULT (STDAPICALLTYPE*)(REFCLSID,REFIID,void**);
        GetFactory factory_proc=nullptr;
        FARPROC raw=GetProcAddress(module,"DllGetClassObject");
        static_assert(sizeof(raw)==sizeof(factory_proc));
        std::memcpy(&factory_proc,&raw,sizeof(raw));
        Com<IClassFactory> factory;
        std::puts("Wine fallback: loaded the exact DLL path from HKCU registration.");
        if (!factory_proc ||
            !chk("Installed DLL class factory",factory_proc(clsid,IID_IClassFactory,
                reinterpret_cast<void**>(&factory.p))) ||
            !chk("Installed DLL create instance",factory.p->CreateInstance(nullptr,IID_IShellExtInit,
                reinterpret_cast<void**>(&init.p)))) return 5;
        // Retain the module for this short-lived probe while COM objects exist.
    }
    if (!chk("Initialize selection",init.p->Initialize(nullptr,selection.p,nullptr))) return 6;
    if (!chk("Classic menu interface",init.p->QueryInterface(IID_IContextMenu,
        reinterpret_cast<void**>(&command.p)))) return 7;
    HMENU menu=CreatePopupMenu();
    if (!menu) return 8;
    const HRESULT added=command.p->QueryContextMenu(menu,0,1,0x7fff,CMF_NORMAL);
    wchar_t label[64]{};
    const int label_len=GetMenuStringW(menu,0,label,64,MF_BYPOSITION);
    const bool icon_ok=!check_icon || (SUCCEEDED(added) && check_menu_icon(menu));
    DestroyMenu(menu);
    if (!chk("Register menu item",added) || HRESULT_CODE(added)!=1 || !label_len ||
        std::wcscmp(label,L"FilesOrbit")!=0) return 8;
    if(!icon_ok) return 12;
    if (FindWindowW(nullptr,L"FilesOrbit actions")) {
        std::puts("An existing wheel is open. Close it before a new sample.");
        return 9;
    }
    CMINVOKECOMMANDINFO info{};
    info.cbSize=sizeof(info);
    info.lpVerb=MAKEINTRESOURCEA(0);
    info.nShow=SW_SHOWNORMAL;
    ULONGLONG started=GetTickCount64();
    if (!chk("Invoke FileOrbit menu item",command.p->InvokeCommand(&info))) return 10;
    return wait_for_wheel(started,GetTickCount64());
}
int wmain(int argc,wchar_t** argv){
    const bool check_icon=argc==3 && std::wcscmp(argv[2],L"--check-icon")==0;
    const bool folder=argc==3 && std::wcscmp(argv[2],L"--folder")==0;
    if(argc!=2 && !check_icon && !folder){
        std::fputs("Supply an absolute Windows path to a synthetic FileOrbit fixture [--check-icon | --folder].\n",stderr);
        return 1;
    }
    if(!chk("Initialize COM",CoInitializeEx(nullptr,COINIT_APARTMENTTHREADED))) return 1;
    const int code=folder?run_folder(argv[1]):run(argv[1],check_icon);
    CoUninitialize();
    return code;
}
