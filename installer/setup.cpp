#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <windowsx.h>
#include <shlobj.h>
#include <shellapi.h>
#include <commctrl.h>
#include <objbase.h>
#include <gdiplus.h>
#include <algorithm>
#include "setup_surface.h"
#include "../build/bridge-clsid.h"
#include "../build/linkedin-profile.h"
#include <array>
#include <cstring>
#include <memory>
#include <mutex>
#include <thread>
#include <vector>
#include <string>

using namespace Gdiplus;
namespace {
constexpr wchar_t LEGACY_RUN_ENTRY[]=L"FileOrbit";
constexpr wchar_t CLS[]=L"FileOrbitSetupUX";
constexpr wchar_t VERSIONKEY[]=L"Software\\FileOrbit";
constexpr wchar_t MENUPATH[]=L"Software\\Classes\\*\\shellex\\ContextMenuHandlers\\FileOrbitActions";
constexpr wchar_t MENULEGACY[]=L"Software\\Classes\\*\\shellex\\ContextMenuHandlers\\FileOrbit";
constexpr wchar_t FOLDERLEGACY[]=L"Software\\Classes\\Directory\\shellex\\ContextMenuHandlers\\FileOrbit";
constexpr wchar_t FOLDERMENUPATH[]=L"Software\\Classes\\Directory\\shell\\FileOrbit";
constexpr wchar_t FOLDERCOMMAND[]=L"Software\\Classes\\Directory\\shell\\FileOrbit\\command";
constexpr wchar_t FOLDERLABEL[]=L"FilesOrbit: Folder tools";
constexpr wchar_t MENUCLSID[]=FO_BRIDGE_CLSID_W;
constexpr wchar_t LEGACY_MENUCLSID[]=L"{806D2C2B-BF07-4AAA-B780-CF51BABA9B5D}";
constexpr wchar_t UNINSTALLPATH[]=L"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\FileOrbit";
constexpr wchar_t RUNPATH[]=L"Software\\Microsoft\\Windows\\CurrentVersion\\Run";
constexpr int Width=494,Height=536;
constexpr int Menu=101,Startup=102,Install=103,Close=104,LinkedIn=105;
constexpr wchar_t linkedInUrl[]=FO_LINKEDIN_URL;
constexpr wchar_t linkedInLabel[]=L"Muhammad Haris";
constexpr UINT Present=WM_APP+1,JobChanged=WM_APP+2;
constexpr UINT_PTR MotionTimer=1;
using namespace fileorbit::setup;
enum class Stage { idle,busy,finished,failed };
struct Asset {
    IStream* stream=nullptr;
    std::unique_ptr<Image> image;
    ~Asset(){ image.reset(); if(stream)stream->Release(); }
    void read(HINSTANCE m,int id) {
        HRSRC res=FindResourceW(m,MAKEINTRESOURCEW(id),RT_RCDATA);
        if(!res)return;
        const DWORD n=SizeofResource(m,res);
        auto* source=LockResource(LoadResource(m,res));
        if(!source || !n)return;
        HGLOBAL global=GlobalAlloc(GMEM_MOVEABLE,n);
        if(!global)return;
        auto* dst=GlobalLock(global);
        if(!dst){GlobalFree(global);return;}
        memcpy(dst,source,n);GlobalUnlock(global);
        if(FAILED(CreateStreamOnHGlobal(global,TRUE,&stream))){GlobalFree(global);return;}
        image.reset(Image::FromStream(stream,FALSE));
        if(image && image->GetLastStatus()!=Ok)image.reset();
    }
    void paint(Graphics& g,float x,float y,float size) {
        if(image)g.DrawImage(image.get(),x,y,size,size);
    }
};
std::wstring regstr(const wchar_t* path,const wchar_t* key) {
    wchar_t buf[1024]={};
    DWORD size=sizeof(buf);
    if(RegGetValueW(HKEY_CURRENT_USER,path,key,RRF_RT_REG_SZ,nullptr,buf,&size)!=ERROR_SUCCESS)return {};
    return buf;
}

constexpr wchar_t StartupLink[]=L"FilesOrbit.lnk";
constexpr wchar_t LegacyStartupLink[]=L"File Orbit.lnk";
std::wstring startupLinkPath(const wchar_t* name) {
    PWSTR startup=nullptr;
    const HRESULT result=SHGetKnownFolderPath(FOLDERID_Startup,0,nullptr,&startup);
    std::wstring link;
    if(SUCCEEDED(result) && startup) {
        link=startup;
        link+=L"\\";
        link+=name;
    }
    CoTaskMemFree(startup);
    return link;
}
bool startupAllowed(const wchar_t* key,const wchar_t* entry) {
    BYTE value[64]{};
    DWORD size=sizeof(value);
    if(RegGetValueW(HKEY_CURRENT_USER,key,entry,RRF_RT_REG_BINARY,nullptr,value,&size)!=ERROR_SUCCESS ||
       size<sizeof(DWORD)) return true;
    DWORD state=0;
    std::memcpy(&state,value,sizeof(state));
    return state!=3 && state!=7;
}
bool hasStartupLink(const wchar_t* name=StartupLink) {
    const auto path=startupLinkPath(name);
    const DWORD attrs=GetFileAttributesW(path.c_str());
    return !path.empty() && attrs!=INVALID_FILE_ATTRIBUTES && !(attrs&FILE_ATTRIBUTE_DIRECTORY);
}
bool startupConfigured() {
    for(const auto name : {StartupLink, LegacyStartupLink}) {
        if(hasStartupLink(name)) return startupAllowed(
        L"Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartupApproved\\StartupFolder",
            name);
    }
    return !regstr(RUNPATH,LEGACY_RUN_ENTRY).empty() && startupAllowed(
        L"Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartupApproved\\Run",
        LEGACY_RUN_ENTRY);
}
std::wstring compiledVersion(HINSTANCE module) {
    const auto res=FindResourceW(module,MAKEINTRESOURCEW(1),RT_VERSION);
    if(!res)return {};
    const auto size=SizeofResource(module,res);
    const auto* bytes=static_cast<const BYTE*>(LockResource(LoadResource(module,res)));
    // VS_VERSION_INFO: three words, the padded UTF-16 key, then VS_FIXEDFILEINFO.
    constexpr wchar_t key[]=L"VS_VERSION_INFO";
    constexpr std::size_t offset=(sizeof(WORD)*3+sizeof(key)+3)&~std::size_t(3);
    if(!bytes || size<offset+sizeof(VS_FIXEDFILEINFO) ||
       std::memcmp(bytes+sizeof(WORD)*3,key,sizeof(key)))return {};
    VS_FIXEDFILEINFO fixed{};
    std::memcpy(&fixed,bytes+offset,sizeof(fixed));
    if(fixed.dwSignature!=0xfeef04bd)return {};
    return std::to_wstring(HIWORD(fixed.dwProductVersionMS))+L"."+
        std::to_wstring(LOWORD(fixed.dwProductVersionMS))+L"."+
        std::to_wstring(HIWORD(fixed.dwProductVersionLS));
}
struct JobSnapshot {
    Stage stage=Stage::busy;
    int progress=0;
    DWORD result=0;
    std::wstring text=L"Preparing installation…";
};
struct Mailbox {
    std::mutex lock;
    JobSnapshot latest;
    HWND window=nullptr;
    void send(const JobSnapshot& update) {
        {
            std::lock_guard<std::mutex> held(lock);
            latest=update;
        }
        PostMessageW(window,JobChanged,0,0);
    }
    JobSnapshot read() {
        std::lock_guard<std::mutex> held(lock);
        return latest;
    }
};
struct KernelHandle {
    HANDLE value=nullptr;
    ~KernelHandle(){if(value && value!=INVALID_HANDLE_VALUE)CloseHandle(value);}
};
struct Job {
    struct SetupMutex {
        KernelHandle handle;
        bool owns=false;
        ~SetupMutex(){if(owns)ReleaseMutex(handle.value);}
    };
    HINSTANCE module;
    bool registerMenu,registerStartup;
    std::wstring version;
    Mailbox* mailbox;
    JobSnapshot view;
    std::wstring temp,worker,statusPath;
    Job(HINSTANCE m,bool explorer,bool startup,std::wstring expected,Mailbox* mb=nullptr):
        module(m),registerMenu(explorer),registerStartup(startup),version(std::move(expected)),mailbox(mb){}
    ~Job() {
        if(!statusPath.empty())DeleteFileW(statusPath.c_str());
        if(!worker.empty())DeleteFileW(worker.c_str());
        if(!temp.empty())RemoveDirectoryW(temp.c_str());
    }
    void publish(){if(mailbox)mailbox->send(view);}
    DWORD fail(DWORD code,std::wstring detail) {
        view.stage=Stage::failed;view.result=code;view.text=std::move(detail);
        publish();return code;
    }
    std::vector<wchar_t> environment() const {
        constexpr wchar_t a[]=L"FILEORBIT_SETUP_EXPLORER=",b[]=L"FILEORBIT_SETUP_STARTUP=";
        std::vector<std::wstring> entries;
        auto* inherited=GetEnvironmentStringsW();
        if(inherited) {
            for(auto* line=inherited;*line;line+=wcslen(line)+1) {
                if(_wcsnicmp(line,a,std::size(a)-1) && _wcsnicmp(line,b,std::size(b)-1))
                    entries.emplace_back(line);
            }
            FreeEnvironmentStringsW(inherited);
        }
        entries.emplace_back(std::wstring(a)+(registerMenu?L"1":L"0"));
        entries.emplace_back(std::wstring(b)+(registerStartup?L"1":L"0"));
        std::sort(entries.begin(),entries.end(),[](const auto& l,const auto& r) {
            return CompareStringOrdinal(l.c_str(),-1,r.c_str(),-1,TRUE)==CSTR_LESS_THAN;
        });
        std::vector<wchar_t> block;
        for(const auto& entry:entries)block.insert(block.end(),entry.c_str(),entry.c_str()+entry.size()+1);
        block.push_back(0);
        return block;
    }
    bool workerToDisk() {
        wchar_t base[MAX_PATH+1]={};
        const DWORD n=GetTempPathW(MAX_PATH,base);
        if(!n || n>=MAX_PATH)return false;
        GUID key;
        wchar_t token[40]={};
        if(FAILED(CoCreateGuid(&key)) || !StringFromGUID2(key,token,40))return false;
        auto dir=std::wstring(base)+L"FileOrbit-"+token;
        if(!CreateDirectoryW(dir.c_str(),nullptr))return false;
        temp=std::move(dir);
        worker=temp+L"\\setup-worker.exe";
        statusPath=temp+L"\\state.txt";
        const auto res=FindResourceW(module,MAKEINTRESOURCEW(201),RT_RCDATA);
        if(!res)return false;
        auto* raw=LockResource(LoadResource(module,res));
        const DWORD len=SizeofResource(module,res);
        if(!raw || !len)return false;
        KernelHandle file;
        file.value=CreateFileW(worker.c_str(),GENERIC_WRITE,0,nullptr,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);
        if(file.value==INVALID_HANDLE_VALUE)return false;
        DWORD written=0;
        return WriteFile(file.value,raw,len,&written,nullptr) && written==len;
    }
    void readProgress() {
        KernelHandle file;
        file.value=CreateFileW(statusPath.c_str(),GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,
                              nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
        if(file.value==INVALID_HANDLE_VALUE)return;
        char raw[512]={};
        DWORD count=0;
        if(!ReadFile(file.value,raw,sizeof(raw)-1,&count,nullptr) || !count)return;
        const auto end=std::find(raw,raw+count,'\n');
        if(end==raw+count)return;
        const auto sep=std::find(raw,end,'|');
        if(sep==end || sep==raw || sep-raw>3)return;
        int n=0;
        for(const char* p=raw;p<sep;++p){if(*p<'0' || *p>'9')return;n=n*10+*p-'0';}
        const int next=std::max(view.progress,std::min(99,n));
        std::wstring note;
        for(const char* p=sep+1;p<end;++p)
            if(static_cast<unsigned char>(*p)>=32 && static_cast<unsigned char>(*p)<=126)
                note.push_back(static_cast<wchar_t>(*p));
        if(next==view.progress && (note.empty() || note==view.text))return;
        view.progress=next;
        if(!note.empty())view.text=std::move(note);
        publish();
    }
    DWORD run() {
        SetupMutex mutex;
        mutex.handle.value=CreateMutexW(nullptr,FALSE,L"Local\\FileOrbit.Setup.Install.82f70f");
        if(!mutex.handle.value)return fail(8,L"Could not reserve installation access. Please retry.");
        const auto available=WaitForSingleObject(mutex.handle.value,0);
        mutex.owns=available==WAIT_OBJECT_0 || available==WAIT_ABANDONED;
        if(!mutex.owns)return fail(8,L"Another FilesOrbit installation is running. Wait for it to finish and retry.");
        if(version.empty())return fail(8,L"Setup is missing version information. Download a fresh installer.");
        if(!workerToDisk())return fail(8,L"Could not prepare setup. Check local temporary storage and retry.");
        view.progress=3;view.text=L"Starting installation…";publish();
        auto env=environment();
        auto cmd=L"\""+worker+L"\" /S";
        STARTUPINFOW si{};
        si.cb=sizeof(si);
        si.dwFlags=STARTF_USESHOWWINDOW;
        si.wShowWindow=SW_HIDE;
        PROCESS_INFORMATION pi{};
        if(!CreateProcessW(worker.c_str(),cmd.data(),nullptr,nullptr,FALSE,CREATE_UNICODE_ENVIRONMENT|CREATE_NO_WINDOW,
                           env.data(),temp.c_str(),&si,&pi))
            return fail(8,L"Setup could not start its installation process. Check Windows permissions and retry.");
        CloseHandle(pi.hThread);
        KernelHandle engine;
        engine.value=pi.hProcess;
        auto wait=WaitForSingleObject(engine.value,80);
        while(wait==WAIT_TIMEOUT){readProgress();wait=WaitForSingleObject(engine.value,80);}
        if(wait!=WAIT_OBJECT_0)return fail(8,L"Setup could not track the installation process.");
        readProgress();
        DWORD code=8;
        if(!GetExitCodeProcess(engine.value,&code))code=8;
        const auto menu=regstr(MENUPATH,nullptr);
        const auto folder=regstr(FOLDERMENUPATH,nullptr);
        const auto folderCommand=regstr(FOLDERCOMMAND,nullptr);
        const auto installPath=regstr(UNINSTALLPATH,L"InstallLocation");
        const bool menusMatch=regstr(MENULEGACY,nullptr).empty() && regstr(FOLDERLEGACY,nullptr).empty() &&
            (registerMenu?
                !installPath.empty() && menu==MENUCLSID && folder==FOLDERLABEL &&
                regstr(FOLDERMENUPATH,L"MultiSelectModel")==L"Single" &&
                regstr(FOLDERMENUPATH,L"Icon")==L"\""+installPath+L"\\fileorbit.ico\"" &&
                folderCommand==L"\""+installPath+L"\\FileOrbit.exe\" --folder \"%1\""
                : menu.empty() && folder.empty() && folderCommand.empty());
        const bool matches=menusMatch &&
                            regstr(VERSIONKEY,L"Version")==version &&
                            regstr(RUNPATH,LEGACY_RUN_ENTRY).empty() &&
                            !hasStartupLink(LegacyStartupLink) &&
                            hasStartupLink()==registerStartup && startupConfigured()==registerStartup;
        if(code==0 && matches) {
            view.progress=100;view.stage=Stage::finished;
            view.text=L"FilesOrbit is ready. Your files stay on this PC.";
            publish();return 0;
        }
        const bool actualError=!view.text.empty() && view.text.back()==L'.' &&
            view.text!=L"FilesOrbit is ready." &&
            !(view.text.size()>=3 && view.text.substr(view.text.size()-3)==L"...");
        return fail(code?code:5,actualError?view.text:L"Setup did not finish. Check Windows permissions and try again.");
    }
};
struct BackBuffer {
    HDC dc=nullptr;
    HBITMAP dib=nullptr;
    HGDIOBJ old=nullptr;
    BYTE* bytes=nullptr;
    int w=0,h=0,pad=0;
    double scale=0;
    Fringe fringe;
    std::unique_ptr<Bitmap> canvas,base;
    ~BackBuffer(){clear();}
    void clear() {
        base.reset();canvas.reset();
        if(dc && old)SelectObject(dc,old);
        if(dib)DeleteObject(dib);
        if(dc)DeleteDC(dc);
        dc=nullptr;dib=nullptr;old=nullptr;bytes=nullptr;
    }
    bool resize(int width,int height,int margin,double factor) {
        clear();
        w=width;h=height;pad=margin;scale=factor;
        dc=CreateCompatibleDC(nullptr);
        if(!dc)return false;
        BITMAPINFO info{};
        info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
        info.bmiHeader.biWidth=w;
        info.bmiHeader.biHeight=-h;
        info.bmiHeader.biPlanes=1;
        info.bmiHeader.biBitCount=32;
        info.bmiHeader.biCompression=BI_RGB;
        void* bits=nullptr;
        dib=CreateDIBSection(dc,&info,DIB_RGB_COLORS,&bits,nullptr,0);
        if(!dib || !bits){clear();return false;}
        old=SelectObject(dc,dib);
        if(!old || old==HGDI_ERROR){old=nullptr;clear();return false;}
        bytes=static_cast<BYTE*>(bits);
        canvas=std::make_unique<Bitmap>(w,h,w*4,PixelFormat32bppPARGB,bytes);
        base=std::make_unique<Bitmap>(w,h,PixelFormat32bppPARGB);
        if(canvas->GetLastStatus()!=Ok || base->GetLastStatus()!=Ok){clear();return false;}
        fringe.reset(w,h,pad,scale);
        return true;
    }
};
struct State {
    HINSTANCE module=nullptr;
    HWND win=nullptr;
    HWND menu=nullptr,start=nullptr,install=nullptr,close=nullptr,linkedIn=nullptr;
    double scale=1;
    std::wstring version;
    bool registerMenu=true,registerStartup=true,upgrade=false,contrast=false,reduced=false;
    bool framePending=false,motionActive=false;
    int hot=0;
    Stage stage=Stage::idle;
    int progress=0;
    DWORD exitCode=0;
    std::wstring status=L"Files stay on this PC";
    Asset logo,cursor,power,shield,xicon;
    BackBuffer back;
    Mailbox mailbox;
    std::thread installThread;
    Spring arrive,menuSpring,startSpring,primaryHover,primaryPress,progressSpring,success;
    ~State(){if(installThread.joinable())installThread.join();}
    void settings() {
        HIGHCONTRASTW h{sizeof(h),0,nullptr};
        if(SystemParametersInfoW(SPI_GETHIGHCONTRAST,sizeof(h),&h,0))contrast=(h.dwFlags&HCF_HIGHCONTRASTON)!=0;
        BOOL animation=TRUE;
        if(SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION,0,&animation,0))reduced=!animation;
    }
    void restore() {
        version=compiledVersion(module);
        upgrade=!regstr(VERSIONKEY,L"Version").empty();
        if(upgrade) {
            const auto handler=regstr(MENUPATH,nullptr);
            registerMenu=handler==MENUCLSID || regstr(MENULEGACY,nullptr)==LEGACY_MENUCLSID;
            registerStartup=startupConfigured();
        }
        settings();
        const auto now=GetTickCount64();
        menuSpring.reset(registerMenu?1.:0.,now);
        startSpring.reset(registerStartup?1.:0.,now);
        arrive.aim(1,now,470,reduced,.63);
    }
    bool begin() {
        if(installThread.joinable())installThread.join();
        stage=Stage::busy;progress=0;exitCode=0;status=L"Preparing installation…";
        progressSpring.reset(0,GetTickCount64());
        {
            std::lock_guard<std::mutex> held(mailbox.lock);
            mailbox.latest=JobSnapshot{};
            mailbox.window=win;
        }
        try{
            installThread=std::thread([m=module,e=registerMenu,b=registerStartup,v=version,mb=&mailbox]() {
                try{Job(m,e,b,v,mb).run();}
                catch(...){mb->send({Stage::failed,0,8,L"Setup encountered a local error. Please retry."});}
            });
            return true;
        }catch(...){
            stage=Stage::failed;exitCode=8;status=L"Could not start the installation task. Please retry.";
            return false;
        }
    }
};
void box(GraphicsPath& path,float x,float y,float w,float h,float r) {
    r=std::min({r,w/2,h/2});
    const float d=r*2;
    path.AddArc(x,y,d,d,180,90);
    path.AddArc(x+w-d,y,d,d,270,90);
    path.AddArc(x+w-d,y+h-d,d,d,0,90);
    path.AddArc(x,y+h-d,d,d,90,90);
    path.CloseFigure();
}
void solid(Graphics& g,Color color,float x,float y,float w,float h,float r) {
    GraphicsPath shape;
    box(shape,x,y,w,h,r);
    SolidBrush fill(color);
    g.FillPath(&fill,&shape);
}
void edged(Graphics& g,Color color,float x,float y,float w,float h,float r) {
    GraphicsPath shape;
    box(shape,x,y,w,h,r);
    Pen pen(color,1.f);
    g.DrawPath(&pen,&shape);
}
void ink(Graphics& g,const wchar_t* word,float size,float x,float y,float w,float h,Color color,
         bool strong=false,bool center=true,bool wrap=false) {
    static const wchar_t* primary=[]() {
        FontFamily available(L"Segoe UI Variable");
        return available.GetLastStatus()==Ok?L"Segoe UI Variable":L"Segoe UI";
    }();
    Font font(primary,size,strong?FontStyleBold:FontStyleRegular,UnitPixel);
    StringFormat format;
    format.SetAlignment(center?StringAlignmentCenter:StringAlignmentNear);
    format.SetLineAlignment(StringAlignmentCenter);
    format.SetTrimming(StringTrimmingEllipsisCharacter);
    if(!wrap)format.SetFormatFlags(StringFormatFlagsNoWrap);
    SolidBrush brush(color);
    g.DrawString(word,-1,&font,RectF(x,y,w,h),&format,&brush);
}
void quality(Graphics& g,double scale) {
    g.SetSmoothingMode(SmoothingModeAntiAlias);
    g.SetPixelOffsetMode(PixelOffsetModeHalf);
    g.SetInterpolationMode(InterpolationModeHighQualityBicubic);
    g.SetTextRenderingHint(TextRenderingHintAntiAliasGridFit);
    g.ScaleTransform(static_cast<REAL>(scale),static_cast<REAL>(scale));
}

Color blend(Color a,Color b,double amount) {
    const auto w=std::clamp(amount,0.,1.);
    auto mix=[&](BYTE p,BYTE q){return static_cast<BYTE>(std::lround(p+(q-p)*w));};
    return Color(mix(a.GetA(),b.GetA()),mix(a.GetR(),b.GetR()),
                 mix(a.GetG(),b.GetG()),mix(a.GetB(),b.GetB()));
}
std::wstring caption(const State& s) {
    if(s.stage==Stage::busy)return L"Installing…";
    if(s.stage==Stage::finished)return L"Done";
    if(s.stage==Stage::failed)return L"Retry";
    return s.upgrade?L"Install update":L"Install";
}
void names(State& s) {
    SetWindowTextW(s.menu,s.registerMenu?L"Add to right-click menu: On":L"Add to right-click menu: Off");
    SetWindowTextW(s.start,s.registerStartup?L"Start when I sign in: On":L"Start when I sign in: Off");
    SetWindowTextW(s.install,caption(s).c_str());
    const BOOL idle=s.stage!=Stage::busy;
    EnableWindow(s.menu,idle && s.stage!=Stage::finished);
    EnableWindow(s.start,idle && s.stage!=Stage::finished);
    EnableWindow(s.close,idle);
    EnableWindow(s.install,idle);
    if(s.linkedIn)EnableWindow(s.linkedIn,idle);
}
int px(const State& s,double dip){return static_cast<int>(dip*s.scale+.5);}
SIZE extent(const State& s) {
    return {px(s,Width)+2*px(s,ShadowGutter),px(s,Height)+2*px(s,ShadowGutter)};
}
void placement(State& s) {
    const auto size=extent(s);
    const int pad=px(s,ShadowGutter);
    SetWindowPos(s.win,nullptr,0,0,size.cx,size.cy,SWP_NOMOVE|SWP_NOZORDER|SWP_NOACTIVATE);
    MoveWindow(s.close,pad+px(s,447),pad+px(s,13),px(s,35),px(s,35),FALSE);
    MoveWindow(s.menu,pad+px(s,36),pad+px(s,278),px(s,422),px(s,57),FALSE);
    MoveWindow(s.start,pad+px(s,36),pad+px(s,336),px(s,422),px(s,56),FALSE);
    MoveWindow(s.install,pad+px(s,35),pad+px(s,420),px(s,424),px(s,55),FALSE);
    if(s.linkedIn)MoveWindow(s.linkedIn,pad+px(s,241),pad+px(s,510),px(s,121),px(s,22),FALSE);
}
void scaleToMonitor(State& s,double scale,const RECT& a) {
    const double w=static_cast<double>(a.right-a.left),h=static_cast<double>(a.bottom-a.top);
    const double limit=std::min((w-6)/(Width+2*ShadowGutter),(h-6)/(Height+2*ShadowGutter));
    s.scale=limit>.28?std::min(scale,limit):scale;
}
void surfaceUnits(Graphics& g,const State& s) {
    quality(g,s.scale);
    const auto inset=static_cast<REAL>(s.back.pad/s.scale);
    g.TranslateTransform(inset,inset);
}
bool buildBackground(State& s) {
    Graphics g(s.back.base.get());
    if(g.GetLastStatus()!=Ok)return false;
    g.Clear(Color(232,242,254));
    surfaceUnits(g,s);
    const Color top=s.contrast?Color(248,252,255):Color(213,233,255),bottom(244,248,254);
    LinearGradientBrush bg(RectF(-2,-2,Width+4.f,Height+4.f),top,bottom,LinearGradientModeVertical);
    g.FillRectangle(&bg,-1.f,-1.f,Width+2.f,Height+2.f);
    GraphicsPath sheen;
    sheen.AddEllipse(-45.f,-144.f,584.f,366.f);
    PathGradientBrush ice(&sheen);
    Color rim(0,255,255,255);
    int one=1;
    ice.SetCenterColor(Color(222,255,255,255));
    ice.SetSurroundColors(&rim,&one);
    g.FillPath(&ice,&sheen);
    for(int i=0;i<6;++i) {
        Pen white(Color(135-i*12,255,255,255),1.05f);
        const float y=57.f+i*17;
        g.DrawBezier(&white,PointF(-25,y),PointF(155,y+52+i*3),PointF(401,y+5-i*5),PointF(522,y-52-i*6));
    }
    GraphicsPath options;
    box(options,35,277,424,116,19);
    LinearGradientBrush pane(RectF(35,277,424,116),Color(248,252,255),Color(238,245,255),LinearGradientModeVertical);
    g.FillPath(&pane,&options);
    Pen rimPen(Color(223,236,251),1.f);g.DrawPath(&rimPen,&options);
    Pen divider(Color(218,232,250),1.f);g.DrawLine(&divider,53,335,441,335);
    GraphicsPath rounded;
    box(rounded,.8f,.8f,Width-1.6f,Height-1.6f,ShellRadius-.8f);
    Pen trace(Color(168,255,255,255),.9f);g.DrawPath(&trace,&rounded);
    g.Flush(FlushIntentionSync);
    return true;
}
void successBadge(Graphics& g,double amount) {
    if(amount<=0)return;
    const auto t=std::clamp(amount,0.,1.);
    const float f=static_cast<float>(amount);
    constexpr float cx=300,cy=153;
    const float diameter=24.f+24.f*f;
    SolidBrush glow(Color(static_cast<BYTE>(54*t),28,107,240));
    g.FillEllipse(&glow,cx-diameter*.58f,cy-diameter*.58f,diameter*1.16f,diameter*1.16f);
    SolidBrush white(Color(static_cast<BYTE>(255*t),248,252,255));
    g.FillEllipse(&white,cx-diameter/2,cy-diameter/2,diameter,diameter);
    SolidBrush blue(Color(static_cast<BYTE>(255*t),32,116,237));
    g.FillEllipse(&blue,cx-diameter*.42f,cy-diameter*.42f,diameter*.84f,diameter*.84f);
    Pen check(Color(static_cast<BYTE>(255*t),255,255,255),3.3f);
    check.SetStartCap(LineCapRound);check.SetEndCap(LineCapRound);check.SetLineJoin(LineJoinRound);
    const float draw=static_cast<float>(std::clamp((t-.17)/.8,0.,1.));
    if(draw<=.44f)g.DrawLine(&check,cx-9,cy,cx-9+draw*11,cy+draw*14);
    else {
        const float next=(draw-.44f)/.56f;
        PointF points[]={PointF(cx-9,cy),PointF(cx-4,cy+6),PointF(cx-4+14*next,cy+6-15*next)};
        g.DrawLines(&check,points,3);
    }
}
void paintMain(State& s,Graphics& g,ULONGLONG now) {
    const float arrive=static_cast<float>(s.arrive.value(now,470,.63));
    const float size=121.f+11.f*arrive;
    s.logo.paint(g,(Width-size)/2,44.f-11.f*arrive,size);
    successBadge(g,s.success.value(now,455,.68));
    const wchar_t* title=s.stage==Stage::busy?L"Installing FilesOrbit":
        s.stage==Stage::finished?L"FilesOrbit is Ready":L"Install FilesOrbit";
    const wchar_t* subtitle=s.stage==Stage::finished?L"Convert files right from File Explorer.":
        s.stage==Stage::busy?L"Getting your workspace ready…":L"Convert files right from File Explorer.";
    ink(g,title,33,4,176,486,54,Color(15,26,51),true);
    ink(g,subtitle,16,12,230,470,29,Color(61,84,119));
    if(s.stage==Stage::busy || s.stage==Stage::finished){
        const auto real=std::clamp(s.progressSpring.value(now,245),0.,static_cast<double>(s.progress));
        solid(g,Color(218,231,253),38,482,418,6,3);
        if(real>0) {
            const float filled=static_cast<float>(418*real/100.);
            LinearGradientBrush progress(RectF(38,482,418,6),Color(30,94,233),Color(75,150,255),LinearGradientModeHorizontal);
            GraphicsPath tick;
            box(tick,38,482,std::max(.01f,filled),6,3);
            g.FillPath(&progress,&tick);
        }
    }
    if(s.stage==Stage::idle) {
        const float shift=11.f;
        s.shield.paint(g,153,499-shift,16);
        ink(g,s.status.c_str(),14,175,493-shift,197,28,Color(74,98,132),false,false);
    } else {
        const bool footer=s.stage!=Stage::busy;
        ink(g,s.status.c_str(),13.5f,37,footer?486.f:492.f,420,footer?24.f:34.f,
            s.stage==Stage::failed?Color(151,28,48):Color(56,78,115),false,true,true);
    }
    if(s.stage!=Stage::busy) {
        ink(g,L"Developed by:",12.5f,142,510,97,21,Color(74,98,132),false,false);
        if(!s.linkedIn)ink(g,linkedInLabel,12.5f,241,510,121,21,Color(74,98,132),false,false);
    }
}
void paintButton(State& s,Graphics& g,HWND button,int id,float x,float y,ULONGLONG now) {
    const auto before=g.Save();
    g.TranslateTransform(x,y);
    const auto flags=SendMessageW(button,BM_GETSTATE,0,0);
    const bool focus=(flags&BST_FOCUS)!=0 || GetFocus()==button;
    const bool down=(flags&BST_PUSHED)!=0;
    const bool disabled=!IsWindowEnabled(button);
    if(id==Menu || id==Startup) {
        const bool isMenu=id==Menu;
        const float h=isMenu?57.f:56.f;
        if(down && !disabled)solid(g,Color(230,242,255),4,3,414,h-6,12);
        (isMenu?s.cursor:s.power).paint(g,18,h/2-10,20);
        ink(g,isMenu?L"Add to right-click menu":L"Start when I sign in",16,53,0,280,h,
            disabled?Color(94,110,135):Color(25,45,80),false,false);
        const double action=(isMenu?s.menuSpring:s.startSpring).value(now,235,.74);
        const Color a=blend(Color(130,148,178),Color(31,105,241),action);
        const Color b=blend(Color(98,119,156),Color(41,85,219),action);
        GraphicsPath track;
        box(track,360,h/2-12,42,24,12);
        LinearGradientBrush tint(RectF(360,h/2-12,42,24),a,b,LinearGradientModeVertical);
        g.FillPath(&tint,&track);
        const float knob=363.f+18.f*static_cast<float>(std::clamp(action,-.08,1.08));
        SolidBrush drop(Color(62,15,44,99)),white(Color(255,255,255));
        g.FillEllipse(&drop,knob,h/2-8,18.f,18.f);
        g.FillEllipse(&white,knob,h/2-9.5f,18.f,18.f);
        if(focus)edged(g,Color(31,91,210),3,2,416,h-4,12);
    } else if(id==Install) {
        const auto hover=s.primaryHover.value(now,165);
        const float press=static_cast<float>(std::clamp(s.primaryPress.value(now,105),0.,1.));
        const float pad=4.f*press,y0=.5f+2.f*press;
        const float height=54.f-4.f*press;
        const auto completed=s.success.value(now,455,.68);
        const auto top=disabled?Color(71,120,224):blend(Color(45,121,255),Color(70,153,255),hover);
        const auto bottom=disabled?Color(46,91,197):blend(Color(18,69,215),Color(30,100,237),hover);
        const auto a=blend(top,Color(26,130,228),completed);
        const auto b=blend(bottom,Color(18,91,201),completed);
        GraphicsPath face;
        box(face,.5f+pad,y0,423-2*pad,height,15);
        solid(g,Color(44,16,62,159),5+pad,4+2*press,414-2*pad,52-4*press,15);
        LinearGradientBrush fill(RectF(0,0,424,55),a,b,LinearGradientModeVertical);
        g.FillPath(&fill,&face);
        Pen topLine(Color(110,203,232,255),1.f);
        g.DrawLine(&topLine,17.f+pad,y0+1.6f,407.f-pad,y0+1.6f);
        ink(g,caption(s).c_str(),18,0,press,424,55,Color(255,255,255),true);
        if(focus)edged(g,Color(229,246,255),3+pad,3+2*press,418-2*pad,49-4*press,12);
    } else if(id==LinkedIn) {
        const bool active=s.hot==LinkedIn || focus || down;
        const auto linkColor=s.contrast?Color(12,36,80):
            (active?Color(16,52,125):Color(37,76,153));
        ink(g,linkedInLabel,12.5f,0,0,121,21,linkColor,false,false);
        if(focus)edged(g,linkColor,1,1,119,19,7);
        Pen underline(linkColor,1.f);
        g.DrawLine(&underline,0.f,17.f,88.f,17.f);
    } else if(id==Close) {
        if((s.hot==Close || down) && !disabled)solid(g,Color(219,233,255),0,0,35,35,11);
        s.xicon.paint(g,9,9,17);
        if(focus)edged(g,Color(35,85,224),1,1,33,33,9);
    }
    g.Restore(before);
}
bool present(State& s,ULONGLONG now) {
    SIZE size=extent(s);
    const int pad=px(s,ShadowGutter);
    auto& back=s.back;
    if(!back.canvas || back.w!=size.cx || back.h!=size.cy || back.pad!=pad || back.scale!=s.scale) {
        if(!back.resize(size.cx,size.cy,pad,s.scale) || !buildBackground(s)){back.clear();return false;}
    }
    {
        Graphics g(back.canvas.get());
        g.SetCompositingMode(CompositingModeSourceCopy);
        g.DrawImage(back.base.get(),0,0,back.w,back.h);
        g.SetCompositingMode(CompositingModeSourceOver);
        surfaceUnits(g,s);
        paintMain(s,g,now);
        paintButton(s,g,s.menu,Menu,36,278,now);
        paintButton(s,g,s.start,Startup,36,336,now);
        paintButton(s,g,s.install,Install,35,420,now);
        paintButton(s,g,s.close,Close,447,13,now);
        if(s.linkedIn && s.stage!=Stage::busy)paintButton(s,g,s.linkedIn,LinkedIn,241,510,now);
        g.Flush(FlushIntentionSync);
    }
    back.fringe.composite(back.bytes);
    POINT src{0,0};
    BLENDFUNCTION alpha{AC_SRC_OVER,0,255,AC_SRC_ALPHA};
    return UpdateLayeredWindow(s.win,nullptr,nullptr,&size,back.dc,&src,0,&alpha,ULW_ALPHA)!=FALSE;
}
void updateMotion(State& s,ULONGLONG now) {
    s.menuSpring.aim(s.registerMenu?1.:0.,now,235,s.reduced,.74);
    s.startSpring.aim(s.registerStartup?1.:0.,now,235,s.reduced,.74);
    const bool enabled=IsWindowEnabled(s.install)!=FALSE;
    s.primaryHover.aim(s.hot==Install && enabled?1.:0.,now,165,s.reduced);
    const auto p=(SendMessageW(s.install,BM_GETSTATE,0,0)&BST_PUSHED)!=0;
    s.primaryPress.aim(p && enabled?1.:0.,now,105,s.reduced);
    s.progressSpring.aim(s.progress,now,245,s.reduced);
    s.success.aim(s.stage==Stage::finished?1.:0.,now,455,s.reduced,.68);
    if(s.reduced)s.arrive.reset(1.,now);
    const bool active=s.arrive.active(now,470) || s.menuSpring.active(now,235) ||
        s.startSpring.active(now,235) || s.primaryHover.active(now,165) ||
        s.primaryPress.active(now,105) || s.progressSpring.active(now,245) ||
        s.success.active(now,455);
    if(active && !s.motionActive)s.motionActive=SetTimer(s.win,MotionTimer,16,nullptr)!=0;
    if(!active && s.motionActive){KillTimer(s.win,MotionTimer);s.motionActive=false;}
}
void queueFrame(State& s) {
    if(!s.framePending)s.framePending=PostMessageW(s.win,Present,0,0)!=FALSE;
}
// Keep real HWND buttons for keyboard, mouse and accessibility. Their visual
// state is painted by the parent in the same frame as the surrounding surface.
LRESULT CALLBACK control(HWND h,UINT msg,WPARAM w,LPARAM l,UINT_PTR,DWORD_PTR ref) {
    auto& s=*reinterpret_cast<State*>(ref);
    switch(msg) {
    case WM_PAINT:{PAINTSTRUCT p{};BeginPaint(h,&p);EndPaint(h,&p);return 0;}
    case WM_ERASEBKGND:return 1;
    case WM_PRINTCLIENT:return 0;
    case WM_SETCURSOR:
        if(GetDlgCtrlID(h)==LinkedIn && IsWindowEnabled(h)){
            SetCursor(LoadCursorW(nullptr,IDC_HAND));return TRUE;
        }
        break;
    case WM_MOUSEMOVE:{
        const int id=GetDlgCtrlID(h);
        if(s.hot!=id) {
            s.hot=id;
            TRACKMOUSEEVENT track{sizeof(track),TME_LEAVE,h,0};
            TrackMouseEvent(&track);
            queueFrame(s);
        }
        break;
    }
    case WM_MOUSELEAVE:
        if(s.hot==GetDlgCtrlID(h)){s.hot=0;queueFrame(s);}
        break;
    case WM_SETFOCUS:case WM_KILLFOCUS:case WM_ENABLE:case BM_SETSTATE:
    case WM_LBUTTONDOWN:case WM_LBUTTONUP:case WM_KEYDOWN:case WM_KEYUP:case WM_CAPTURECHANGED:{
        const auto result=DefSubclassProc(h,msg,w,l);
        queueFrame(s);
        return result;
    }
    default:break;
    }
    return DefSubclassProc(h,msg,w,l);
}
LRESULT CALLBACK wnd(HWND h,UINT msg,WPARAM w,LPARAM l) {
    auto* s=reinterpret_cast<State*>(GetWindowLongPtrW(h,GWLP_USERDATA));
    if(msg==WM_NCCREATE){
        s=static_cast<State*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);
        s->win=h;SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(s));
    }
    if(!s)return DefWindowProcW(h,msg,w,l);
    switch(msg){
    case WM_CREATE:{
        auto button=[&](int id,const wchar_t* title){
            HWND native=CreateWindowExW(0,L"BUTTON",title,WS_CHILD|WS_VISIBLE|WS_TABSTOP|BS_OWNERDRAW,
                0,0,10,10,h,reinterpret_cast<HMENU>(static_cast<INT_PTR>(id)),s->module,nullptr);
            if(native && !SetWindowSubclass(native,control,1,reinterpret_cast<DWORD_PTR>(s))){
                DestroyWindow(native);return static_cast<HWND>(nullptr);
            }
            return native;
        };
        s->menu=button(Menu,L"Add to right-click menu");
        s->start=button(Startup,L"Start when I sign in");
        s->install=button(Install,L"Install FilesOrbit");
        s->close=button(Close,L"Close installer");
        if(linkedInUrl[0])s->linkedIn=button(LinkedIn,linkedInLabel);
        if(!s->menu || !s->start || !s->install || !s->close)return -1;
        names(*s);
        return 0;
    }
    case WM_PAINT:{
        PAINTSTRUCT ps{};
        BeginPaint(h,&ps);
        EndPaint(h,&ps);
        return 0;
    }
    case WM_ERASEBKGND:return 1;
    case WM_DRAWITEM:return TRUE;
    case Present:{
        s->framePending=false;
        const auto now=GetTickCount64();
        updateMotion(*s,now);
        // If a composition call fails DWM retains the last committed complete frame.
        present(*s,now);
        return 0;
    }
    case JobChanged:{
        const auto job=s->mailbox.read();
        const auto before=s->stage;
        s->stage=job.stage;s->progress=job.progress;s->status=job.text;s->exitCode=job.result;
        if(before!=s->stage){names(*s);SetFocus(s->install);}
        queueFrame(*s);
        return 0;
    }
    case WM_COMMAND:
        if(HIWORD(w)!=BN_CLICKED)break;
        if(LOWORD(w)==Close){SendMessageW(h,WM_CLOSE,0,0);return 0;}
        if(LOWORD(w)==LinkedIn && s->linkedIn && IsWindowEnabled(s->linkedIn)){
            const auto opened=ShellExecuteW(h,L"open",linkedInUrl,nullptr,nullptr,SW_SHOWNORMAL);
            if(reinterpret_cast<INT_PTR>(opened)<=32)
                MessageBoxW(h,L"Windows could not open LinkedIn in your browser.",L"FilesOrbit Setup",MB_OK|MB_ICONINFORMATION);
            return 0;
        }
        if(s->stage==Stage::finished && LOWORD(w)==Install){DestroyWindow(h);return 0;}
        if(s->stage==Stage::busy || s->stage==Stage::finished)return 0;
        switch(LOWORD(w)){
        case Menu:s->registerMenu=!s->registerMenu;break;
        case Startup:s->registerStartup=!s->registerStartup;break;
        case Install:s->begin();break;
        default:break;
        }
        names(*s);queueFrame(*s);
        return 0;
    case WM_TIMER:
        if(w!=MotionTimer)break;
        queueFrame(*s);
        return 0;
    case WM_SETTINGCHANGE:{
        const bool before=s->contrast;
        s->settings();
        if(before!=s->contrast && s->back.canvas)buildBackground(*s);
        queueFrame(*s);
        return 0;
    }
    case WM_NCHITTEST:{
        POINT point{GET_X_LPARAM(l),GET_Y_LPARAM(l)};
        ScreenToClient(h,&point);
        const auto margin=px(*s,ShadowGutter);
        const double x=(point.x-margin)/s->scale,y=(point.y-margin)/s->scale;
        if(roundDistance(x,y,Width,Height,ShellRadius)>.6)return HTTRANSPARENT;
        if(y>=0 && y<169 && !(x>=445 && y<50))return HTCAPTION;
        return HTCLIENT;
    }
    case WM_DPICHANGED:{
        const RECT& r=*reinterpret_cast<RECT*>(l);
        const auto monitor=MonitorFromRect(&r,MONITOR_DEFAULTTONEAREST);
        MONITORINFO mi{sizeof(mi),{},{},0};
        if(GetMonitorInfoW(monitor,&mi))scaleToMonitor(*s,HIWORD(w)/96.,mi.rcWork);
        else s->scale=HIWORD(w)/96.;
        SetWindowPos(h,nullptr,r.left,r.top,0,0,SWP_NOSIZE|SWP_NOZORDER|SWP_NOACTIVATE);
        placement(*s);
        queueFrame(*s);
        return 0;
    }
    case WM_CLOSE:
        if(s->stage!=Stage::busy)DestroyWindow(h);
        return 0;
    case WM_DESTROY:
        KillTimer(h,MotionTimer);PostQuitMessage(static_cast<int>(s->exitCode));return 0;
    default:break;
    }
    return DefWindowProcW(h,msg,w,l);
}
}
int WINAPI wWinMain(HINSTANCE instance,HINSTANCE,PWSTR arguments,int) {
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    const HRESULT com=CoInitializeEx(nullptr,COINIT_APARTMENTTHREADED);
    GdiplusStartupInput input;
    ULONG_PTR token=0;
    if(GdiplusStartup(&token,&input,nullptr)!=Ok)return 9;
    int code=0;
    {
        State s;
        s.module=instance;
        s.restore();
        if(arguments && (_wcsicmp(arguments,L"/S")==0 || _wcsicmp(arguments,L"/silent")==0)) {
            try{code=static_cast<int>(Job(instance,s.registerMenu,s.registerStartup,s.version).run());}
            catch(...){code=8;}
        } else {
            s.logo.read(instance,202);s.cursor.read(instance,203);s.power.read(instance,204);
            s.shield.read(instance,205);s.xicon.read(instance,206);
            WNDCLASSEXW wc{};
            wc.cbSize=sizeof(wc);
            wc.hInstance=instance;wc.lpfnWndProc=wnd;wc.lpszClassName=CLS;
            wc.hIcon=LoadIconW(instance,MAKEINTRESOURCEW(1));wc.hIconSm=wc.hIcon;
            wc.hCursor=LoadCursorW(nullptr,IDC_ARROW);
            if(!RegisterClassExW(&wc))code=8;
            else {
                POINT p{};
                GetCursorPos(&p);
                const auto monitor=MonitorFromPoint(p,MONITOR_DEFAULTTONEAREST);
                MONITORINFO mi{sizeof(mi),{},{},0};
                GetMonitorInfoW(monitor,&mi);
                const auto a=mi.rcWork;
                HWND win=CreateWindowExW(WS_EX_CONTROLPARENT|WS_EX_APPWINDOW|WS_EX_LAYERED,CLS,L"Install FilesOrbit",
                    WS_POPUP|WS_SYSMENU,a.left,a.top,Width,Height,nullptr,nullptr,instance,&s);
                if(!win)code=8;
                else {
                    const double requested=GetDpiForWindow(win)/96.;
                    scaleToMonitor(s,requested>.3?requested:1.,a);
                    placement(s);
                    const auto size=extent(s);
                    SetWindowPos(win,nullptr,a.left+(a.right-a.left-size.cx)/2,a.top+(a.bottom-a.top-size.cy)/2,
                        size.cx,size.cy,SWP_NOZORDER|SWP_NOACTIVATE);
                    const auto now=GetTickCount64();
                    s.arrive.reset(0,now);
                    s.arrive.aim(1,now,470,s.reduced,.63);
                    const bool presented=present(s,now);
                    if(presented){
                        ShowWindow(win,SW_SHOW);
                        SetFocus(s.install);
                        queueFrame(s);
                    }else{
                        MessageBoxW(nullptr,L"Setup could not draw its window.",L"FilesOrbit Setup",MB_OK|MB_ICONERROR);
                        DestroyWindow(win);
                    }
                    MSG msg{};
                    while(presented && GetMessageW(&msg,nullptr,0,0)>0) {
                        if(msg.message==WM_KEYDOWN && msg.wParam==VK_ESCAPE){
                            SendMessageW(win,WM_CLOSE,0,0);continue;
                        }
                        if(!IsDialogMessageW(win,&msg)){TranslateMessage(&msg);DispatchMessageW(&msg);}
                    }
                    code=presented?static_cast<int>(msg.wParam):8;
                }
            }
        }
    }
    GdiplusShutdown(token);
    if(SUCCEEDED(com))CoUninitialize();
    return code;
}
