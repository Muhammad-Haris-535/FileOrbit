"""Windows integration for the resident app; no conversion logic."""
import ctypes as ct
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import struct
import uuid

WINDOWS=os.name=='nt'
# The packaged launcher derives this from its immutable package identity.
PACKAGE_DATA=os.environ.get('FILESORBIT_PACKAGE_DATA_ROOT') if WINDOWS else None
PACKAGED=bool(PACKAGE_DATA)
LOCAL=Path(PACKAGE_DATA or os.environ.get('LOCALAPPDATA',Path.home()/'.local/share'))
BASE=LOCAL/'FileOrbit'
RUN=r'Software\Microsoft\Windows\CurrentVersion\Run'
HANDLER=r'Software\Classes\*\shellex\ContextMenuHandlers\FileOrbitActions'

def bind_winapi(dll,name,result,*args):
    """Own a ctypes function prototype; attribute access shares a mutable cache.

    Different windows can describe ABI-identical structures with different
    Python types. Indexing gives each binding its own function wrapper, so
    opening a dialog cannot retag the resident overlay's prototypes.
    """
    f=dll[name]
    f.restype=result
    f.argtypes=args
    return f

STARTUP_LINK='FilesOrbit.lnk'
LEGACY_STARTUP_LINK='File Orbit.lnk'
STARTUP_APPROVED=r'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved'

def _startup_link():
    # Respect shell-folder redirection; don't assume an English Start Menu path.
    ident=(ct.c_ubyte*16).from_buffer_copy(uuid.UUID('b97d20bb-f46a-4c97-ba10-5e3608430854').bytes_le)
    target=ct.c_void_p()
    get=bind_winapi(ct.windll.shell32,'SHGetKnownFolderPath',ct.c_long,
                    ct.c_void_p,wt.DWORD,wt.HANDLE,ct.POINTER(ct.c_void_p))
    free=bind_winapi(ct.windll.ole32,'CoTaskMemFree',None,ct.c_void_p)
    try:
        if get(ct.byref(ident),0,None,ct.byref(target))<0 or not target:
            raise OSError('Windows did not return the current user Startup folder.')
        return Path(ct.wstring_at(target))/STARTUP_LINK
    finally:
        if target:
            free(target)

def _read_startup_value(reg,key,name):
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER,key) as h:
            return reg.QueryValueEx(h,name)[0]
    except FileNotFoundError:
        return None

def _remove_startup_value(reg,key,name):
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER,key,0,reg.KEY_SET_VALUE) as h:
            reg.DeleteValue(h,name)
    except FileNotFoundError:
        pass

def _startup_allowed(value):
    # Explorer records disabled entries with state 3 or 7 (little-endian DWORD).
    return not (isinstance(value,bytes) and len(value)>=4 and
                int.from_bytes(value[:4],'little') in (3,7))

def open_startup_settings():
    if not WINDOWS:
        return
    os.startfile('ms-settings:startupapps')

def startup(path=None,enabled=None):
    if PACKAGED:
        if enabled is not None:
            raise OSError('Manage FilesOrbit sign-in from Windows Startup settings.')
        return False
    if not WINDOWS:
        return False
    import winreg as reg
    try:
        link=_startup_link()
    except OSError:
        if enabled is not None:
            raise
        return False
    approval=STARTUP_APPROVED+r'\StartupFolder'
    legacy=link.with_name(LEGACY_STARTUP_LINK)
    if enabled is not None:
        if enabled:
            import tempfile
            import win32com.client
            from pywintypes import com_error
            launcher=Path(path)
            if not launcher.is_file():
                raise OSError('The FilesOrbit launcher could not be found.')
            link.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='fileorbit-',dir=link.parent) as temp:
                source=Path(temp)/STARTUP_LINK
                try:
                    shortcut=win32com.client.Dispatch('WScript.Shell').CreateShortcut(str(source))
                    shortcut.TargetPath=str(launcher)
                    shortcut.Arguments='--tray'
                    shortcut.WorkingDirectory=str(launcher.parent)
                    shortcut.IconLocation=f'{launcher.parent/"fileorbit.ico"},0'
                    shortcut.Save()
                except com_error as err:
                    raise OSError('Windows could not create the FilesOrbit startup shortcut.') from err
                source.replace(link)
            _remove_startup_value(reg,approval,STARTUP_LINK)
        else:
            link.unlink(missing_ok=True)
        legacy.unlink(missing_ok=True)
        _remove_startup_value(reg,approval,LEGACY_STARTUP_LINK)
        _remove_startup_value(reg,RUN,'FileOrbit')
    if link.is_file():
        return _startup_allowed(_read_startup_value(reg,approval,STARTUP_LINK))
    if legacy.is_file():
        return _startup_allowed(_read_startup_value(reg,approval,LEGACY_STARTUP_LINK))
    return bool(_read_startup_value(reg,RUN,'FileOrbit')) and _startup_allowed(
        _read_startup_value(reg,STARTUP_APPROVED+r'\Run','FileOrbit'))

def explorer_registered():
    if PACKAGED:
        return True  # Declared by the packaged Explorer extension.
    if not WINDOWS:
        return False
    import winreg as r
    try:
        product=Path(__file__).resolve().parents[1]/'product.json'
        clsid=json.loads(product.read_text(encoding='utf-8'))['bridge_clsid']
        with r.OpenKey(r.HKEY_CURRENT_USER,HANDLER) as k:
            if r.QueryValueEx(k,'')[0]!=clsid:
                return False
        with r.OpenKey(r.HKEY_CURRENT_USER,rf'Software\Classes\CLSID\{clsid}\InprocServer32') as k:
            return Path(r.QueryValueEx(k,'')[0]).is_file()
    except (OSError,ValueError,KeyError):
        return False

def dpi():
    if WINDOWS:
        ct.windll.user32.SetProcessDpiAwarenessContext(ct.c_void_p(-4))

def session():
    if not WINDOWS:
        return 'dev'
    out=wt.DWORD()
    if not ct.windll.kernel32.ProcessIdToSessionId(os.getpid(),ct.byref(out)):
        raise OSError('Cannot identify Windows session.')
    return str(out.value)

def spool():
    path=BASE/'IPC'/session()
    path.mkdir(parents=True,exist_ok=True)
    return path

def instance():
    if not WINDOWS:
        return True,None
    api=ct.WinDLL('kernel32',use_last_error=True)
    api.CreateMutexW.argtypes=[ct.c_void_p,wt.BOOL,wt.LPCWSTR]
    api.CreateMutexW.restype=wt.HANDLE
    # Profile-specific name, session-local Windows namespace.
    import hashlib
    ident=hashlib.sha256(str(LOCAL).casefold().encode()).hexdigest()[:24]
    h=api.CreateMutexW(None,False,'Local\\FileOrbit-'+ident)
    err=ct.get_last_error()
    if not h:
        raise OSError(err,'Cannot create single-instance mutex.')
    return err!=183,h

def wake_name(profile):
    """Keep the session-local names byte-compatible with the native bridge."""
    value=14695981039346656037
    key=str(profile).translate(str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'))
    for byte in key.encode('utf-16-le',errors='surrogatepass'):
        value=((value^byte)*1099511628211)&0xffffffffffffffff
    return f'Local\\FileOrbit-Wake-v1-{value:016x}'

def _events():
    api=ct.WinDLL('kernel32',use_last_error=True)
    bindings={
        'CreateEventW':(wt.HANDLE,(ct.c_void_p,wt.BOOL,wt.BOOL,wt.LPCWSTR)),
        'OpenEventW':(wt.HANDLE,(wt.DWORD,wt.BOOL,wt.LPCWSTR)),
        'SetEvent':(wt.BOOL,(wt.HANDLE,)),
        'CloseHandle':(wt.BOOL,(wt.HANDLE,)),
        'WaitForMultipleObjects':(wt.DWORD,(wt.DWORD,ct.POINTER(wt.HANDLE),wt.BOOL,wt.DWORD)),
    }
    for name,(result,args) in bindings.items():
        fn=getattr(api,name)
        fn.restype=result
        fn.argtypes=args
    return api

def wake_resident():
    if not WINDOWS:
        return False
    api=_events()
    event=api.OpenEventW(2,False,wake_name(LOCAL))  # EVENT_MODIFY_STATE
    if not event:
        return False
    try:
        return bool(api.SetEvent(event))
    finally:
        api.CloseHandle(event)

class ResidentWake:
    """Block on a Windows event, not a busy poll or a broad filesystem watcher."""
    def __init__(self,notify):
        import threading
        self.notify=notify
        self.api=_events()
        self.lock=threading.Lock()
        self.stop=self.api.CreateEventW(None,True,False,None)
        self.event=self.api.CreateEventW(None,False,False,wake_name(LOCAL))
        if not self.stop or not self.event:
            error=ct.get_last_error()
            self._dispose()
            raise OSError(error,'Could not create the resident wake event.')
        try:
            threading.Thread(target=self._wait,name='FileOrbit inbox',daemon=True).start()
        except BaseException:
            self._dispose()
            raise

    def _dispose(self):
        with self.lock:
            for handle in (self.stop,self.event):
                if handle:
                    self.api.CloseHandle(handle)
            self.stop=self.event=None

    def _wait(self):
        try:
            handles=(wt.HANDLE*2)(self.stop,self.event)
            while self.api.WaitForMultipleObjects(2,handles,False,0xffffffff)==1:
                if not self.notify():
                    break
        finally:
            self._dispose()

    def close(self):
        with self.lock:
            if self.stop:
                self.api.SetEvent(self.stop)

def signal(flag):
    path=spool()/str(uuid.uuid4())
    try:
        path.write_bytes(struct.pack('<4siiII',b'FO01',0,0,0,flag))
        path.rename(path.with_suffix('.req'))
        wake_resident()
    finally:
        path.unlink(missing_ok=True)

def same_explorer_selection():
    if not WINDOWS:
        return []
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        fg=ct.windll.user32.GetForegroundWindow()
        for window in win32com.client.Dispatch("Shell.Application").Windows():
            try:
                if int(window.HWND)==int(fg):
                    return [item.Path for item in window.Document.SelectedItems()][:101]
            except Exception:
                continue
    finally:
        pythoncom.CoUninitialize()
    return []

def cursor():
    point=wt.POINT()
    if WINDOWS and ct.windll.user32.GetCursorPos(ct.byref(point)):
        return point.x,point.y
    return 400,400

def workarea(x,y,root):
    if not WINDOWS:
        return 0,0,root.winfo_screenwidth(),root.winfo_screenheight(),1
    class INFO(ct.Structure):
        _fields_=[('cbSize',wt.DWORD),('rcMonitor',wt.RECT),('rcWork',wt.RECT),('dwFlags',wt.DWORD)]
    u=ct.windll.user32
    u.MonitorFromPoint.argtypes=[wt.POINT,wt.DWORD]
    u.MonitorFromPoint.restype=wt.HANDLE
    u.GetMonitorInfoW.argtypes=[wt.HANDLE,ct.POINTER(INFO)]
    m=u.MonitorFromPoint(wt.POINT(x,y),2)
    info=INFO()
    info.cbSize=ct.sizeof(info)
    if not u.GetMonitorInfoW(m,ct.byref(info)):
        return 0,0,root.winfo_screenwidth(),root.winfo_screenheight(),1
    a=info.rcWork
    sx,sy=wt.UINT(96),wt.UINT(96)
    f=ct.windll.shcore.GetDpiForMonitor
    f.argtypes=[wt.HANDLE,ct.c_int,ct.POINTER(wt.UINT),ct.POINTER(wt.UINT)]
    f(m,0,ct.byref(sx),ct.byref(sy))
    return a.left,a.top,a.right,a.bottom,sx.value/96

def place(w,width,height,x,y):
    w.geometry(f'{width}x{height}')
    if WINDOWS:
        u=ct.windll.user32
        u.GetParent.argtypes=[wt.HWND]
        u.GetParent.restype=wt.HWND
        u.SetWindowPos.argtypes=[wt.HWND,wt.HWND,ct.c_int,ct.c_int,ct.c_int,ct.c_int,wt.UINT]
        w.update_idletasks()
        raw=w.winfo_id()
        h=u.GetParent(raw) or raw
        u.SetWindowPos(h,None,x,y,width,height,0x0010|0x0004)
    else:
        w.geometry(f'{width}x{height}{x:+}{y:+}')
