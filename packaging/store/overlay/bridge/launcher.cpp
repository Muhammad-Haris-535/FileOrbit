#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <string>
#include <cwctype>
#include <algorithm>
#include "selection_ipc.h"
#ifdef FILESORBIT_MSIX
#include "package_install_clock.h"
#endif

static std::wstring cleanFolder(const std::wstring& selected) {
    if(!fileOrbitLocalDrivePath(selected)) return {};
    wchar_t normalized[32768]={};
    const auto n=GetFullPathNameW(selected.c_str(),32768,normalized,nullptr);
    if(n<4 || n>=32768 || normalized[n-1]==L'\\') return {};
    const DWORD attrs=GetFileAttributesW(normalized);
    if(attrs==INVALID_FILE_ATTRIBUTES || !(attrs&FILE_ATTRIBUTE_DIRECTORY) ||
       (attrs&FILE_ATTRIBUTE_REPARSE_POINT)) return {};
    return std::wstring(normalized,n);
}

int WINAPI wWinMain(HINSTANCE,HINSTANCE,PWSTR,int) {
    wchar_t exe[32768];
    DWORD n=GetModuleFileNameW(nullptr,exe,32768);
    if(!n || n>=32768) return 1;
    std::wstring root(exe,n);
    root.resize(root.find_last_of(L"\\/"));
#ifdef FILESORBIT_MSIX
    // Override any inherited value with this package's resolved LocalState path.
    const auto packageData=filesOrbitDataRoot(root);
    if(packageData.empty() || !SetEnvironmentVariableW(L"FILESORBIT_PACKAGE_DATA_ROOT",packageData.c_str())) return 2;
    foExportPackageInstalledDate();
    const std::wstring version=L"1.2.0";
    const bool startupMode=_wcsicmp(exe+root.size()+1,L"FilesOrbitStartup.exe")==0;
#else
    wchar_t installed[64]{};
    DWORD bytes=sizeof(installed);
    if(RegGetValueW(HKEY_CURRENT_USER,L"Software\\FileOrbit",L"Version",RRF_RT_REG_SZ,nullptr,installed,&bytes)!=ERROR_SUCCESS)
        return 2;
    std::wstring version(installed);
    if(version.empty() || version.size()>32 || version.front()==L'.' || version.back()==L'.' ||
       version.find(L"..")!=std::wstring::npos || !std::all_of(version.begin(),version.end(),[](wchar_t c){return (c>=L'0' && c<=L'9')||c==L'.';})) return 3;
#endif
    int argc=0;
    LPWSTR* argv=CommandLineToArgvW(GetCommandLineW(),&argc);
    std::wstring arg;
    const bool folderMode=argv && argc>1 && !wcscmp(argv[1],L"--folder");
    std::wstring folder;
    if(folderMode && argc==3) folder=cleanFolder(argv[2]);
    if(!folderMode && argv && argc==2 &&
       (!wcscmp(argv[1],L"--tray") || !wcscmp(argv[1],L"--stop"))) arg=argv[1];
    if(argv) LocalFree(argv);
#ifdef FILESORBIT_MSIX
    if(startupMode && !folderMode && arg.empty()) arg=L"--tray";
#endif
    std::wstring request;
    std::wstring local;
    if(folderMode) {
        if(folder.empty()) {
            MessageBoxW(nullptr,L"Choose one regular folder on a local drive, not a drive root or a shortcut.",L"FilesOrbit",MB_ICONINFORMATION|MB_OK);
            return 5;
        }
#ifdef FILESORBIT_MSIX
        local=packageData;
#else
        local=fileOrbitLocalPath();
#endif
        if(FAILED(fileOrbitPublishSelection(local,{folder},nullptr,request))) {
            MessageBoxW(nullptr,L"FilesOrbit could not open the folder tools. Check your Windows permissions and try again.",L"FilesOrbit",MB_ICONERROR|MB_OK);
            return 6;
        }
        arg=L"--tray";
    }
    if(arg==L"--tray") {
#ifdef FILESORBIT_MSIX
        if(!folderMode) local=packageData;
#else
        if(!folderMode) local=fileOrbitLocalPath();
#endif
        if(wakeResident(local)) return 0;
    }
    const auto dir=root+L"\\versions\\"+version;
    auto py=dir+L"\\runtime\\FileOrbitRuntime.exe";
    // A failed upgrade can roll the active registry pointer back to an older release.
    if(GetFileAttributesW(py.c_str())==INVALID_FILE_ATTRIBUTES)
        py=dir+L"\\runtime\\pythonw.exe";
    const auto script=dir+L"\\launch.py";
    auto cmd=L"\""+py+L"\" \""+script+L"\" "+arg;
    STARTUPINFOW si{};
    si.cb=sizeof(si);
    PROCESS_INFORMATION pi{};
    if(!CreateProcessW(py.c_str(),cmd.data(),nullptr,nullptr,FALSE,CREATE_UNICODE_ENVIRONMENT,nullptr,dir.c_str(),&si,&pi)) {
        if(!request.empty()) DeleteFileW(request.c_str());
        if(arg.empty() || folderMode) MessageBoxW(nullptr,L"The offline runtime could not start. Repair or reinstall FilesOrbit from Windows Settings or the Microsoft Store.",L"FilesOrbit",MB_ICONERROR|MB_OK);
        return 4;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
