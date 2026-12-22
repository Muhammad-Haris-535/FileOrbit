// The branded GUI process hosts the pinned, otherwise unmodified CPython
// embeddable distribution. CPython's vendor executables and notices stay intact.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <string>
#include <cstring>

int WINAPI wWinMain(HINSTANCE,HINSTANCE,PWSTR,int) {
    wchar_t exe[32768];
    const DWORD len=GetModuleFileNameW(nullptr,exe,32768);
    if(!len || len>=32768) return 1;
    std::wstring dll(exe,len);
    const auto separator=dll.find_last_of(L"\\/");
    if(separator==std::wstring::npos) return 1;
    dll.resize(separator+1);
    dll+=L"python314.dll"; // Keep in sync with windows-assets.lock.json.
    const HMODULE python=LoadLibraryExW(dll.c_str(),nullptr,
        LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    if(!python) return 2;
    using Entry=int (__cdecl *)(int,wchar_t**);
    const FARPROC symbol=GetProcAddress(python,"Py_Main");
    if(!symbol) return 3;
    Entry pyMain=nullptr;
    static_assert(sizeof(symbol)==sizeof(pyMain));
    std::memcpy(&pyMain,&symbol,sizeof(pyMain));
    int argc=0;
    auto argv=CommandLineToArgvW(GetCommandLineW(),&argc);
    if(!argv) return 4;
    const int result=pyMain(argc,argv);
    LocalFree(argv);
    return result;
}
