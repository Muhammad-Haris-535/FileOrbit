#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <shellapi.h>
#include <commctrl.h>
#include <servprov.h>
#include <shlguid.h>
#include <shlwapi.h>
#include <strsafe.h>
#include <objbase.h>
#include <algorithm>
#include <cstring>
#include <cwchar>
#include <new>
#include <string>
#include <vector>
#include "resident_ipc.h"
#include "../build/bridge-clsid.h"
#include "selection_ipc.h"

// Classic and modern share one CLSID, but only the classic registration is
// installed by the unsigned test installer.
static constexpr CLSID Clsid = FO_BRIDGE_CLSID_INIT;
static HINSTANCE module;
static volatile LONG objectCount;
static constexpr DWORD maxItems=100;
static constexpr size_t maxBytes=2000000;
static constexpr wchar_t label[]=L"FilesOrbit";
static constexpr wchar_t verb[]=L"fileorbit";

static HBITMAP makeMenuIcon() {
    // Explorer paints real alpha on MIIM_BITMAP when it gets a premultiplied
    // 32-bit DIB section. A regular 24-bit resource always draws its matte.
    // These DPI variants are produced directly from the supplied FileOrbit logo.
    constexpr int sizes[]={16,20,24,28,32,36,40,48,56,64};
    const int desired=std::clamp(GetSystemMetrics(SM_CXSMICON),16,64);
    const HRSRC res=FindResourceW(module,MAKEINTRESOURCEW(101),RT_RCDATA);
    if(!res) return nullptr;
    const HGLOBAL bytes=LoadResource(module,res);
    const auto* pixels=bytes?static_cast<const BYTE*>(LockResource(bytes)):nullptr;
    if(!pixels) return nullptr;
    int side=sizes[0];
    size_t offset=0, cursor=0;
    for(int size:sizes) {
        if(std::abs(size-desired)<std::abs(side-desired)) {
            side=size;
            offset=cursor;
        }
        cursor+=4u*size*size;
    }
    if(SizeofResource(module,res)!=cursor) return nullptr;
    BITMAPINFO info{};
    info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
    info.bmiHeader.biWidth=side;
    info.bmiHeader.biHeight=-side;
    info.bmiHeader.biPlanes=1;
    info.bmiHeader.biBitCount=32;
    info.bmiHeader.biCompression=BI_RGB;
    void* dst=nullptr;
    HBITMAP result=CreateDIBSection(nullptr,&info,DIB_RGB_COLORS,&dst,nullptr,0);
    if(result && dst) std::memcpy(dst,pixels+offset,4u*side*side);
    else if(result) { DeleteObject(result); result=nullptr; }
    return result;
}

static bool localSelectionPath(const std::wstring& name) {
    // No UNC/network paths or device namespaces. Drive-backed local paths only.
    return fileOrbitLocalDrivePath(name);
}
static bool supportedFile(const std::wstring& name) {
    auto dot=name.find_last_of(L'.');
    if(dot==std::wstring::npos) return false;
    auto ext=name.c_str()+dot;
    const wchar_t* exts[]={L".png",L".jpg",L".jpeg",L".webp",L".bmp",L".tif",L".tiff",L".avif",L".ico",L".pdf",
        L".mp4",L".mov",L".mkv",L".avi",L".webm",L".m4v",L".3gp",L".3g2",L".wmv",L".asf",
        L".flv",L".f4v",L".mpg",L".mpeg",L".m2v",L".ts",L".mts",L".m2ts",L".vob",L".ogv",
        L".mxf",L".rm",L".rmvb",L".ivf",L".dv"};
    return std::any_of(std::begin(exts),std::end(exts),[&](const wchar_t* e){return _wcsicmp(e,ext)==0;});
}
static bool acceptable(const std::vector<std::wstring>& paths) {
    if(paths.empty() || paths.size()>maxItems) return false;
    size_t total=36;
    for(const auto& p:paths) {
        if(!localSelectionPath(p)) return false;
        const DWORD attrs=GetFileAttributesW(p.c_str());
        if(attrs==INVALID_FILE_ATTRIBUTES) return false;
        if(attrs&FILE_ATTRIBUTE_DIRECTORY) {
            if(paths.size()!=1 || (attrs&FILE_ATTRIBUTE_REPARSE_POINT) || p.back()==L'\\') return false;
        } else if(!supportedFile(p)) return false;
        total+=4+p.size()*2;
        if(total>maxBytes) return false;
    }
    return true;
}
#ifdef FILESORBIT_MSIX
static std::wstring packageRoot() {
    return filesOrbitParent(filesOrbitParent(filesOrbitModuleFolder(module)));
}
#endif
static std::wstring localPath() {
#ifdef FILESORBIT_MSIX
    return filesOrbitDataRoot(packageRoot());
#else
    return fileOrbitLocalPath();
#endif
}
static HRESULT deliver(const std::vector<std::wstring>& selection,const RECT* icon=nullptr) {
    if(!acceptable(selection)) return E_INVALIDARG;
    const auto base=localPath();
    std::wstring req;
    const HRESULT published=fileOrbitPublishSelection(base,selection,icon,req);
    if(FAILED(published)) return published;
    // Wake only after publishing the complete durable request. No second Python
    // runtime is needed for a resident application; older versions still start normally.
    if(wakeResident(base)) return S_OK;
    // No selected paths are ever passed as process arguments.
#ifdef FILESORBIT_MSIX
    const auto exe=packageRoot()+L"\\FileOrbit.exe";
#else
    const auto exe=base+L"\\Programs\\FileOrbit\\FileOrbit.exe";
#endif
    auto cmd=L"\""+exe+L"\" --tray";
    STARTUPINFOW startup{};
    startup.cb=sizeof(startup);
    PROCESS_INFORMATION pi{};
    if(!CreateProcessW(exe.c_str(),cmd.data(),nullptr,nullptr,FALSE,CREATE_UNICODE_ENVIRONMENT,nullptr,nullptr,&startup,&pi)) {
        const auto error=GetLastError();
        DeleteFileW(req.c_str()); return HRESULT_FROM_WIN32(error);
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return S_OK;
}
static std::vector<std::wstring> modernPaths(IShellItemArray* items) {
    std::vector<std::wstring> paths;
    DWORD count=0;
    if(!items || FAILED(items->GetCount(&count)) || !count || count>maxItems) return {};
    paths.reserve(count);
    for(DWORD i=0;i<count;++i) {
        IShellItem* item=nullptr;
        if(FAILED(items->GetItemAt(i,&item))) return {};
        PWSTR p=nullptr;
        const HRESULT hr=item->GetDisplayName(SIGDN_FILESYSPATH,&p);
        item->Release();
        if(FAILED(hr) || !p) return {};
        paths.emplace_back(p);
        CoTaskMemFree(p);
    }
    return paths;
}


template<class T> struct ComRelease {
    T* p=nullptr;
    ~ComRelease(){if(p)p->Release();}
    ComRelease()=default;
    ComRelease(const ComRelease&)=delete;
};
struct SourceIcon {
    RECT box{};
    HWND view=nullptr;
    ULONGLONG captured=0;
    bool valid() const {
        return view && IsWindow(view) && IsWindowVisible(view) && GetTickCount64()-captured<=30000;
    }
};
struct ListLookup { HWND found=nullptr; };
static BOOL CALLBACK locateList(HWND child,LPARAM context) {
    wchar_t name[40]={};
    DWORD pid=0;
    GetWindowThreadProcessId(child,&pid);
    if(pid==GetCurrentProcessId() && IsWindowVisible(child) &&
       GetClassNameW(child,name,40) && !wcscmp(name,WC_LISTVIEWW)) {
        auto* ctx=reinterpret_cast<ListLookup*>(context);
        ctx->found=child;
        return FALSE;
    }
    return TRUE;
}
static SourceIcon sourceIcon(IUnknown* site,const std::vector<std::wstring>& files) {
    SourceIcon result;
    if(!site || files.size()!=1) return result;
    ComRelease<IShellBrowser> browser;
    if(FAILED(site->QueryInterface(IID_IShellBrowser,reinterpret_cast<void**>(&browser.p)))) {
        ComRelease<IServiceProvider> provider;
        if(FAILED(site->QueryInterface(IID_IServiceProvider,reinterpret_cast<void**>(&provider.p)))) return result;
        auto hr=provider.p->QueryService(SID_STopLevelBrowser,IID_IShellBrowser,reinterpret_cast<void**>(&browser.p));
        if(FAILED(hr)) hr=provider.p->QueryService(SID_SShellBrowser,IID_IShellBrowser,reinterpret_cast<void**>(&browser.p));
        if(FAILED(hr) || !browser.p) return result;
    }
    if(!browser.p) return result;
    ComRelease<IShellView> view;
    if(FAILED(browser.p->QueryActiveShellView(&view.p)) || !view.p) return result;
    HWND vh=nullptr;
    if(FAILED(view.p->GetWindow(&vh)) || !IsWindowVisible(vh)) return result;
    ComRelease<IFolderView> folderView;
    if(FAILED(view.p->QueryInterface(IID_IFolderView,reinterpret_cast<void**>(&folderView.p)))) return result;
    int index=-1, count=0;
    if(FAILED(folderView.p->ItemCount(SVGIO_SELECTION,&count)) || count!=1 ||
       FAILED(folderView.p->GetSelectionMarkedItem(&index)) || index<0) return result;
    ComRelease<IPersistFolder2> folder;
    if(FAILED(folderView.p->GetFolder(IID_IPersistFolder2,reinterpret_cast<void**>(&folder.p)))) return result;
    PIDLIST_ABSOLUTE parent=nullptr;
    PITEMID_CHILD child=nullptr;
    bool same=false;
    if(SUCCEEDED(folder.p->GetCurFolder(&parent)) && parent &&
       SUCCEEDED(folderView.p->Item(index,&child)) && child) {
        PIDLIST_ABSOLUTE joined=ILCombine(parent,child);
        PWSTR resolved=nullptr;
        if(joined && SUCCEEDED(SHGetNameFromIDList(joined,SIGDN_FILESYSPATH,&resolved)) && resolved)
            same=CompareStringOrdinal(resolved,-1,files.front().c_str(),-1,TRUE)==CSTR_EQUAL;
        CoTaskMemFree(resolved);
        CoTaskMemFree(joined);
    }
    CoTaskMemFree(parent);
    CoTaskMemFree(child);
    if(!same) return result;
    ListLookup list;
    locateList(vh,reinterpret_cast<LPARAM>(&list));
    if(!list.found) EnumChildWindows(vh,locateList,reinterpret_cast<LPARAM>(&list));
    // LVIR_ICON also describes the small file icon in Details views.
    if(!list.found) return result;
    DWORD_PTR value=0;
    if(!SendMessageTimeoutW(list.found,LVM_GETSELECTEDCOUNT,0,0,SMTO_ABORTIFHUNG,70,&value) || value!=1)
        return result;
    if(!SendMessageTimeoutW(list.found,LVM_GETITEMSTATE,index,LVIS_SELECTED,SMTO_ABORTIFHUNG,70,&value) ||
       !(value&LVIS_SELECTED)) return result;
    RECT r{LVIR_ICON,0,0,0};
    if(!SendMessageTimeoutW(list.found,LVM_GETITEMRECT,index,reinterpret_cast<LPARAM>(&r),SMTO_ABORTIFHUNG,70,&value) || !value)
        return result;
    RECT client{};
    if(!GetClientRect(list.found,&client) || r.left<client.left || r.top<client.top ||
       r.right>client.right || r.bottom>client.bottom) return result;
    if(r.right-r.left<8 || r.bottom-r.top<8 || r.right-r.left>700 || r.bottom-r.top>700) return result;
    POINT a{r.left,r.top}, b{r.right,r.bottom};
    if(!ClientToScreen(list.found,&a) || !ClientToScreen(list.found,&b)) return result;
    result.box={a.x,a.y,b.x,b.y};
    result.view=list.found;
    result.captured=GetTickCount64();
    return result;
}

class Command final : public IShellExtInit, public IContextMenu, public IExplorerCommand, public IObjectWithSite {

    volatile LONG refs=1;
    std::vector<std::wstring> selection;
    HBITMAP menuIcon=nullptr;
    IUnknown* site=nullptr;
    SourceIcon anchor;
public:
    Command() { InterlockedIncrement(&objectCount); }
    ~Command() { if(site) site->Release(); if(menuIcon) DeleteObject(menuIcon); InterlockedDecrement(&objectCount); }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id,void** out) override {
        if(!out) return E_POINTER;
        *out=nullptr;
        if(id==IID_IUnknown || id==IID_IShellExtInit) *out=static_cast<IShellExtInit*>(this);
        else if(id==IID_IContextMenu) *out=static_cast<IContextMenu*>(this);
        else if(id==IID_IExplorerCommand) *out=static_cast<IExplorerCommand*>(this);
        else if(id==IID_IObjectWithSite) *out=static_cast<IObjectWithSite*>(this);
        else return E_NOINTERFACE;
        AddRef(); return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&refs); }
    ULONG STDMETHODCALLTYPE Release() override {
        ULONG n=InterlockedDecrement(&refs);
        if(!n) delete this;
        return n;
    }
    HRESULT STDMETHODCALLTYPE SetSite(IUnknown* other) override {
        if(other) other->AddRef();
        if(site) site->Release();
        site=other;
        if(site)anchor=sourceIcon(site,selection);
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetSite(REFIID id,void** out) override {
        if(!out) return E_POINTER;
        *out=nullptr;
        return site?site->QueryInterface(id,out):E_FAIL;
    }
    HRESULT STDMETHODCALLTYPE Initialize(PCIDLIST_ABSOLUTE,IDataObject* source,HKEY) override {
        anchor={};
        selection.clear();
        if(!source) return E_INVALIDARG;
        FORMATETC fmt{CF_HDROP,nullptr,DVASPECT_CONTENT,-1,TYMED_HGLOBAL};
        STGMEDIUM med{};
        if(FAILED(source->GetData(&fmt,&med))) return E_INVALIDARG;
        HRESULT result=E_INVALIDARG;
        try {
            const HDROP drop=static_cast<HDROP>(med.hGlobal);
            const UINT n=DragQueryFileW(drop,0xffffffff,nullptr,0);
            if(n && n<=maxItems) {
                selection.reserve(n);
                for(UINT i=0;i<n;++i) {
                    const UINT len=DragQueryFileW(drop,i,nullptr,0);
                    if(!len || len>32767) {selection.clear();break;}
                    std::wstring path(len+1,L'\0');
                    if(DragQueryFileW(drop,i,path.data(),len+1)!=len) {selection.clear();break;}
                    path.resize(len);
                    selection.push_back(std::move(path));
                }
                if(acceptable(selection)) {anchor=sourceIcon(site,selection);result=S_OK;}
            }
        } catch(...) { result=E_FAIL; }
        ReleaseStgMedium(&med);
        if(FAILED(result)) selection.clear();
        return result;
    }
    HRESULT STDMETHODCALLTYPE QueryContextMenu(HMENU menu,UINT index,UINT first,UINT last,UINT flags) override {
        if((flags&CMF_DEFAULTONLY) || selection.empty() || first>last) return MAKE_HRESULT(SEVERITY_SUCCESS,0,0);
        MENUITEMINFOW info{};
        info.cbSize=sizeof(info);
        info.fMask=MIIM_ID|MIIM_STRING;
        info.wID=first;
        info.dwTypeData=const_cast<PWSTR>(label);
        if(!menuIcon) menuIcon=makeMenuIcon();
        if(menuIcon) {info.fMask|=MIIM_BITMAP;info.hbmpItem=menuIcon;}
        if(!InsertMenuItemW(menu,index,TRUE,&info)) return E_FAIL;
        return MAKE_HRESULT(SEVERITY_SUCCESS,0,1);
    }
    HRESULT STDMETHODCALLTYPE GetCommandString(UINT_PTR id,UINT kind,UINT*,LPSTR out,UINT size) override {
        if(id) return E_INVALIDARG;
        if(kind==GCS_VALIDATEA || kind==GCS_VALIDATEW) return S_OK;
        if(kind==GCS_VERBA) return StringCchCopyA(out,size,"fileorbit");
        if(kind==GCS_VERBW) return StringCchCopyW(reinterpret_cast<PWSTR>(out),size,verb);
        if(kind==GCS_HELPTEXTA) return StringCchCopyA(out,size,"Open FilesOrbit actions");
        if(kind==GCS_HELPTEXTW) return StringCchCopyW(reinterpret_cast<PWSTR>(out),size,L"Open FilesOrbit actions");
        return E_NOTIMPL;
    }
    HRESULT STDMETHODCALLTYPE InvokeCommand(CMINVOKECOMMANDINFO* cmd) override {
        if(!cmd) return E_INVALIDARG;
        if(HIWORD(cmd->lpVerb)) {
            if(cmd->cbSize>=sizeof(CMINVOKECOMMANDINFOEX) && (cmd->fMask&CMIC_MASK_UNICODE)) {
                auto* ext=reinterpret_cast<CMINVOKECOMMANDINFOEX*>(cmd);
                if(!ext->lpVerbW || _wcsicmp(ext->lpVerbW,verb)) return E_INVALIDARG;
            } else if(_stricmp(cmd->lpVerb,"fileorbit")) return E_INVALIDARG;
        } else if(LOWORD(cmd->lpVerb)) return E_INVALIDARG;
        try {
            // Prefer a freshly verified icon: Explorer may have scrolled or moved
            // since the menu opened. Keep geometry captured at menu-open only
            // if the host has since dropped its site.
            const auto fresh=sourceIcon(site,selection);
            const RECT* box=fresh.valid()?&fresh.box:(!site && anchor.valid()?&anchor.box:nullptr);
            return deliver(selection,box);
        } catch(...) { return E_FAIL; }
    }

    HRESULT STDMETHODCALLTYPE GetTitle(IShellItemArray*,LPWSTR* out) override { return SHStrDupW(label,out); }
    HRESULT STDMETHODCALLTYPE GetIcon(IShellItemArray*,LPWSTR* out) override {
        if(!out) return E_POINTER;
        try {
#ifdef FILESORBIT_MSIX
            auto value=packageRoot()+L"\\fileorbit.ico";
#else
            auto value=localPath()+L"\\Programs\\FileOrbit\\fileorbit.ico";
#endif
            return SHStrDupW(value.c_str(),out);
        } catch(...) { return E_FAIL; }
    }
    HRESULT STDMETHODCALLTYPE GetToolTip(IShellItemArray*,LPWSTR* out) override {
        return SHStrDupW(L"Convert and organize local files",out);
    }
    HRESULT STDMETHODCALLTYPE GetCanonicalName(GUID* out) override {
        if(!out) return E_POINTER;
        *out=Clsid; return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetState(IShellItemArray* items,BOOL,EXPCMDSTATE* out) override {
        if(!out) return E_POINTER;
        try {*out=acceptable(modernPaths(items))?ECS_ENABLED:ECS_HIDDEN;return S_OK;}
        catch(...) {*out=ECS_HIDDEN;return S_OK;}
    }
    HRESULT STDMETHODCALLTYPE Invoke(IShellItemArray* items,IBindCtx*) override {
        try { return deliver(modernPaths(items)); } catch(...) { return E_FAIL; }
    }
    HRESULT STDMETHODCALLTYPE GetFlags(EXPCMDFLAGS* out) override {
        if(!out) return E_POINTER;
        *out=ECF_DEFAULT; return S_OK;
    }
    HRESULT STDMETHODCALLTYPE EnumSubCommands(IEnumExplorerCommand** out) override {
        if(out) *out=nullptr;
        return E_NOTIMPL;
    }
};

class Factory final : public IClassFactory {
    volatile LONG refs=1;
public:
    Factory(){ InterlockedIncrement(&objectCount); }
    ~Factory(){ InterlockedDecrement(&objectCount); }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id,void** out) override {
        if(!out) return E_POINTER;
        *out=nullptr;
        if(id!=IID_IUnknown && id!=IID_IClassFactory) return E_NOINTERFACE;
        *out=static_cast<IClassFactory*>(this);
        AddRef(); return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&refs); }
    ULONG STDMETHODCALLTYPE Release() override {
        ULONG n=InterlockedDecrement(&refs);
        if(!n) delete this;
        return n;
    }
    HRESULT STDMETHODCALLTYPE CreateInstance(IUnknown* outer,REFIID id,void** out) override {
        if(!out) return E_POINTER;
        *out=nullptr;
        if(outer) return CLASS_E_NOAGGREGATION;
        auto* c=new(std::nothrow) Command();
        if(!c) return E_OUTOFMEMORY;
        HRESULT r=c->QueryInterface(id,out);
        c->Release(); return r;
    }
    HRESULT STDMETHODCALLTYPE LockServer(BOOL lock) override {
        if(lock) InterlockedIncrement(&objectCount);
        else InterlockedDecrement(&objectCount);
        return S_OK;
    }
};

extern "C" __declspec(dllexport) HRESULT STDAPICALLTYPE DllGetClassObject(REFCLSID id,REFIID iid,void** out) {
    if(!out) return E_POINTER;
    *out=nullptr;
    if(id!=Clsid) return CLASS_E_CLASSNOTAVAILABLE;
    auto* f=new(std::nothrow) Factory();
    if(!f) return E_OUTOFMEMORY;
    HRESULT r=f->QueryInterface(iid,out);
    f->Release(); return r;
}
extern "C" __declspec(dllexport) HRESULT STDAPICALLTYPE DllCanUnloadNow() {
    return InterlockedCompareExchange(&objectCount,0,0)==0 ? S_OK : S_FALSE;
}
BOOL WINAPI DllMain(HINSTANCE h,DWORD event,LPVOID) {
    if(event==DLL_PROCESS_ATTACH) {module=h;DisableThreadLibraryCalls(h);}
    return TRUE;
}
