// Isolated smoke test: select one scratch directory through the real Windows
// Shell verb dispatcher, not by invoking FileOrbit.exe or loading a COM DLL.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <objbase.h>
#include <cstdio>

int wmain(int argc,wchar_t** argv) {
    constexpr wchar_t key[]=L"Software\\Classes\\Directory\\shell\\FileOrbit\\command";
    if(argc!=2) {
        std::fputs("Pass the path of one real scratch folder. No archive is made.\n",stderr);
        return 2;
    }
    const DWORD attr=GetFileAttributesW(argv[1]);
    if(attr==INVALID_FILE_ATTRIBUTES || !(attr&FILE_ATTRIBUTE_DIRECTORY) || (attr&FILE_ATTRIBUTE_REPARSE_POINT)) return 3;
    if(FindWindowW(nullptr,L"FilesOrbit actions")) return 4;
    wchar_t command[2048]={};
    DWORD bytes=sizeof(command);
    const auto registered=RegGetValueW(HKEY_CURRENT_USER,key,nullptr,RRF_RT_REG_SZ,nullptr,command,&bytes);
    if(registered!=ERROR_SUCCESS) {
        std::fprintf(stderr,"Current-user folder verb missing: %ld\n",static_cast<long>(registered));
        return 5;
    }
    if(FAILED(CoInitializeEx(nullptr,COINIT_APARTMENTTHREADED|COINIT_DISABLE_OLE1DDE))) return 6;
    SHELLEXECUTEINFOW run{};
    run.cbSize=sizeof(run);
    run.fMask=SEE_MASK_NOCLOSEPROCESS|SEE_MASK_NOASYNC|SEE_MASK_FLAG_NO_UI;
    run.lpVerb=L"FileOrbit";
    run.lpFile=argv[1];
    run.nShow=SW_SHOWNORMAL;
    if(!ShellExecuteExW(&run)) {
        std::fprintf(stderr,"ShellExecuteExW failed: %lu\n",static_cast<unsigned long>(GetLastError()));
        CoUninitialize();
        return 7;
    }
    if(run.hProcess) {
        const DWORD wait=WaitForSingleObject(run.hProcess,30000);
        DWORD exited=1;
        GetExitCodeProcess(run.hProcess,&exited);
        CloseHandle(run.hProcess);
        if(wait!=WAIT_OBJECT_0 || exited!=0) {
            std::fprintf(stderr,"Folder verb launcher did not return success: %lu\n",static_cast<unsigned long>(exited));
            CoUninitialize();
            return 8;
        }
    }
    const auto start=GetTickCount64();
    while(GetTickCount64()-start<60000) {
        HWND wheel=FindWindowW(nullptr,L"FilesOrbit actions");
        if(wheel && IsWindowVisible(wheel)) {
            DWORD pid=0;
            GetWindowThreadProcessId(wheel,&pid);
            std::printf("ShellExecuteExW(FileOrbit, directory) opened the Folder tools wheel; PID %lu.\n",
                        static_cast<unsigned long>(pid));
            CoUninitialize();
            return 0;
        }
        Sleep(100);
    }
    CoUninitialize();
    std::fputs("Shell verb launched but the Folder tools wheel was not observed.\n",stderr);
    return 9;
}
