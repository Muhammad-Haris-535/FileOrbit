#pragma once
// Windows ApplicationModel.Package.Current.InstalledDate: last install or update.
// This is local data and is optional; never prevent the app starting if unavailable.
#include <windows.h>
#include <roapi.h>
#include <winstring.h>
#ifdef __MINGW32__
// MinGW's WIDL projection leaves these two referenced types unqualified.
namespace ABI::Windows::ApplicationModel {
    struct DateTime { INT64 UniversalTime; };
    enum ProcessorArchitecture : int;
}
#endif
#include <windows.applicationmodel.h>
#include <string>

inline void foExportPackageInstalledDate() {
    constexpr wchar_t env[] = L"FILESORBIT_PACKAGE_INSTALLED_UTC";
    constexpr wchar_t runtimeClass[] = L"Windows.ApplicationModel.Package";
    SetEnvironmentVariableW(env,nullptr);  // Do not inherit caller-supplied timing.
    if (FAILED(RoInitialize(RO_INIT_SINGLETHREADED))) return;
    HSTRING name{};
    using ABI::Windows::ApplicationModel::IPackage;
    using ABI::Windows::ApplicationModel::IPackage3;
    using ABI::Windows::ApplicationModel::IPackageStatics;
    IPackageStatics* statics=nullptr;
    IPackage* package=nullptr;
    IPackage3* details=nullptr;
#ifdef __MINGW32__
    ABI::Windows::ApplicationModel::DateTime date{};
#else
    ABI::Windows::Foundation::DateTime date{};
#endif
    constexpr LONGLONG unixEpoch=116444736000000000LL;
    constexpr LONGLONG ticksPerSecond=10000000LL;
    if (SUCCEEDED(WindowsCreateString(runtimeClass,ARRAYSIZE(runtimeClass)-1,&name)) &&
        name && SUCCEEDED(RoGetActivationFactory(name,__uuidof(IPackageStatics),
                                                reinterpret_cast<void**>(&statics))) && statics &&
        SUCCEEDED(statics->get_Current(&package)) && package &&
        SUCCEEDED(package->QueryInterface(__uuidof(IPackage3),
                                         reinterpret_cast<void**>(&details))) && details &&
        SUCCEEDED(details->get_InstalledDate(&date)) && date.UniversalTime>unixEpoch) {
        const auto epoch=std::to_wstring((date.UniversalTime-unixEpoch)/ticksPerSecond);
        SetEnvironmentVariableW(env,epoch.c_str());
    }
    if (details) details->Release();
    if (package) package->Release();
    if (statics) statics->Release();
    if (name) WindowsDeleteString(name);
    RoUninitialize();
}
