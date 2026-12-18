#pragma once

#include <windows.h>
#include <cstdint>
#include <cwchar>
#include <string>

// Kernel event scoped to this Windows session and profile, with the owner's
// default ACL. It carries no selection data; the spool remains authoritative.
inline std::wstring residentWakeName(const std::wstring& profile) {
    std::uint64_t value=UINT64_C(14695981039346656037);
    for(wchar_t unit:profile) {
        if(unit>=L'A' && unit<=L'Z') unit+=L'a'-L'A';
        value=(value^(unit&0xff))*UINT64_C(1099511628211);
        value=(value^((unit>>8)&0xff))*UINT64_C(1099511628211);
    }
    wchar_t suffix[17]={};
    std::swprintf(suffix,17,L"%016llx",static_cast<unsigned long long>(value));
    return std::wstring(L"Local\\FileOrbit-Wake-v1-")+suffix;
}

inline bool wakeResident(const std::wstring& profile) {
    if(profile.empty()) return false;
    const auto name=residentWakeName(profile);
    HANDLE event=OpenEventW(EVENT_MODIFY_STATE,FALSE,name.c_str());
    if(!event) return false;
    const bool awake=SetEvent(event)!=FALSE;
    CloseHandle(event);
    return awake;
}
