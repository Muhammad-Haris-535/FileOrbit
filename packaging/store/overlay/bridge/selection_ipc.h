#pragma once

#include <windows.h>
#include <shlobj.h>
#include <objbase.h>
#include <string>
#include <vector>
#include "resident_ipc.h"
#ifdef FILESORBIT_MSIX
#include <appmodel.h>
#endif

inline std::wstring fileOrbitLocalPath() {
    PWSTR raw=nullptr;
    if(FAILED(SHGetKnownFolderPath(FOLDERID_LocalAppData,0,nullptr,&raw)) || !raw) return {};
    std::wstring path(raw);
    CoTaskMemFree(raw);
    return path;
}

#ifdef FILESORBIT_MSIX
inline std::wstring filesOrbitModuleFolder(HMODULE module) {
    wchar_t path[32768];
    const DWORD size=GetModuleFileNameW(module,path,32768);
    if(!size || size>=32768) return {};
    std::wstring result(path,size);
    const auto slash=result.find_last_of(L"\\/");
    if(slash==std::wstring::npos) return {};
    result.resize(slash);
    return result;
}

inline std::wstring filesOrbitParent(std::wstring path) {
    const auto slash=path.find_last_of(L"\\/");
    if(slash==std::wstring::npos) return {};
    path.resize(slash);
    return path;
}

inline std::wstring filesOrbitDataRoot(const std::wstring& packageRoot) {
    auto local=fileOrbitLocalPath();
    if(local.empty() || packageRoot.empty()) return {};
    // Resolve from the deployment path for identical results even when
    // the Explorer COM surrogate itself has no package identity.
    const auto slash=packageRoot.find_last_of(L"\\/");
    if(slash==std::wstring::npos) return {};
    const auto full=packageRoot.substr(slash+1);
    wchar_t family[256]{};
    UINT32 length=256;
    if(PackageFamilyNameFromFullName(full.c_str(),&length,family)!=ERROR_SUCCESS)
        return {};
    return local+L"\\Packages\\"+family+L"\\LocalState";
}
#endif

inline bool fileOrbitLocalDrivePath(const std::wstring& name) {
    if(name.size()<4 || name.size()>32767 || name[1]!=L':' || name[2]!=L'\\') return false;
    if(!((name[0]>=L'A' && name[0]<=L'Z') || (name[0]>=L'a' && name[0]<=L'z'))) return false;
    if(name.find_first_of(L"<>:\"/|?*\r\n",3)!=std::wstring::npos) return false;
    const wchar_t drive[]={name[0],L':',L'\\',0};
    const UINT type=GetDriveTypeW(drive);
    return type==DRIVE_FIXED || type==DRIVE_REMOVABLE || type==DRIVE_CDROM || type==DRIVE_RAMDISK;
}

inline bool fileOrbitEnsureIpcDirectory(const std::wstring& path) {
    if(!CreateDirectoryW(path.c_str(),nullptr) && GetLastError()!=ERROR_ALREADY_EXISTS) return false;
    const DWORD attrs=GetFileAttributesW(path.c_str());
    return attrs!=INVALID_FILE_ATTRIBUTES && (attrs&FILE_ATTRIBUTE_DIRECTORY) &&
           !(attrs&FILE_ATTRIBUTE_REPARSE_POINT);
}

inline HRESULT fileOrbitPublishSelection(const std::wstring& base, const std::vector<std::wstring>& selection,
                                         const RECT* icon, std::wstring& request) {
    if(base.empty()) return E_FAIL;
    if(selection.empty() || selection.size()>100) return E_INVALIDARG;
    size_t byteCount=icon?36:20;
    for(const auto& p:selection) {
        if(p.empty() || p.size()>32767 || p.find(L'\0')!=std::wstring::npos) return E_INVALIDARG;
        byteCount+=4+p.size()*sizeof(wchar_t);
        if(byteCount>2000000) return E_INVALIDARG;
    }
    DWORD session=0;
    if(!ProcessIdToSessionId(GetCurrentProcessId(),&session)) return E_FAIL;
#ifdef FILESORBIT_MSIX
    if(!fileOrbitEnsureIpcDirectory(base)) return E_ACCESSDENIED;
#endif
    auto dir=base+L"\\FileOrbit";
    if(!fileOrbitEnsureIpcDirectory(dir)) return E_ACCESSDENIED;
    dir+=L"\\IPC";
    if(!fileOrbitEnsureIpcDirectory(dir)) return E_ACCESSDENIED;
    dir+=L"\\"+std::to_wstring(session);
    if(!fileOrbitEnsureIpcDirectory(dir)) return E_ACCESSDENIED;
    GUID id;
    if(FAILED(CoCreateGuid(&id))) return E_FAIL;
    wchar_t suffix[40]={};
    if(!StringFromGUID2(id,suffix,40)) return E_FAIL;
    const auto part=dir+L"\\"+suffix+L".tmp";
    const auto final=dir+L"\\"+suffix+L".req";

    POINT cursor{};
    GetCursorPos(&cursor);
    std::vector<BYTE> payload;
    payload.reserve(byteCount);
    const auto put=[&](const void* p,size_t n) {
        const auto* bytes=static_cast<const BYTE*>(p);
        payload.insert(payload.end(),bytes,bytes+n);
    };
    put(icon?"FO02":"FO01",4);
    put(&cursor.x,4);
    put(&cursor.y,4);
    DWORD count=static_cast<DWORD>(selection.size()), flags=0;
    put(&count,4);
    put(&flags,4);
    if(icon) put(icon,sizeof(*icon));
    for(const auto& path:selection) {
        const DWORD length=static_cast<DWORD>(path.size());
        put(&length,4);
        put(path.data(),path.size()*sizeof(wchar_t));
    }
    HANDLE file=CreateFileW(part.c_str(),GENERIC_WRITE,0,nullptr,CREATE_NEW,FILE_ATTRIBUTE_TEMPORARY,nullptr);
    if(file==INVALID_HANDLE_VALUE) return HRESULT_FROM_WIN32(GetLastError());
    DWORD written=0;
    const BOOL ok=WriteFile(file,payload.data(),static_cast<DWORD>(payload.size()),&written,nullptr);
    CloseHandle(file);
    if(!ok || written!=payload.size() || !MoveFileW(part.c_str(),final.c_str())) {
        DeleteFileW(part.c_str());
        return E_FAIL;
    }
    request=final;
    return S_OK;
}
