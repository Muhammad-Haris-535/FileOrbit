"""Message-only Windows hotkeys. No polling other apps or low-level hooks."""
import ctypes as ct
from ctypes import wintypes as wt
from types import SimpleNamespace
from tkinter import TclError
import uuid

from .platform import bind_winapi

CONTROL_ALT=0x0001|0x0002
CAPTURE_MODIFIERS=0
DEFAULT_CAPTURE_KEY='F8'
# F10 activates the native menu; Windows reserves F12 for debuggers.
_CAPTURE_CODES={f'F{n}':0x6F+n for n in (*range(1,10),11)}
CAPTURE_KEYS=tuple(_CAPTURE_CODES)
NOREPEAT=0x4000
WM_HOTKEY=0x0312
SELECTION_SLOTS=(4890,4892)
CAPTURE_SLOTS=(4891,4893)


def key_code(value):
    value=str(value).strip()
    if not value.isascii():
        return None
    key=value.upper()
    if key=='SPACE':
        return 32
    if len(key)==1 and ('A'<=key<='Z' or '0'<=key<='9'):
        return ord(key)
    return None


def key_label(code):
    return 'Space' if code==32 else chr(code)


def capture_key_code(value):
    if not isinstance(value,str) or not value.isascii():
        return None
    return _CAPTURE_CODES.get(value.strip().upper())


def normalize_capture_key(value):
    # Migrate earlier capture chords (and broken settings) to a single key.
    return value.strip().upper() if capture_key_code(value) is not None else DEFAULT_CAPTURE_KEY


class Bindings:
    """Keep the previous shortcut working until its replacement succeeds."""
    def __init__(self, register, unregister):
        self.register=register
        self.unregister=unregister
        self.active={}
        self.callbacks={}
        self.events={}

    def bind(self, slots, modifiers, code, callback, commit=None):
        if code is None:
            return False
        old=self.active.get(slots)
        if old and old[1:]==(modifiers,code):
            if commit is not None:
                commit()
            self.callbacks[old[0]]=callback
            return True
        ident=slots[1] if old and old[0]==slots[0] else slots[0]
        if not self.register(ident,modifiers|NOREPEAT,code):
            return False
        try:
            if commit is not None:
                commit()
        except BaseException:
            self.unregister(ident)
            raise
        if old:
            self.unregister(old[0])
            self.callbacks.pop(old[0],None)
            self.events.pop(old[0],None)
        self.active[slots]=(ident,modifiers,code)
        self.callbacks[ident]=callback
        self.events[ident]=(modifiers,code,object())
        return True

    def event_token(self,ident,packed):
        event=self.events.get(ident)
        modifiers=(packed&0xFFFF)&~NOREPEAT
        code=(packed>>16)&0xFFFF
        if event and event[:2]==(modifiers,code):
            return event[2]
        return None

    def dispatch(self,ident,token):
        # A deferred WM_HOTKEY may outlive the registration or its slot may
        # already have been recycled. Neither case should open stale UI.
        event=self.events.get(ident)
        if event and event[2] is token:
            self.callbacks[ident]()

    def close(self):
        for ident in tuple(self.callbacks):
            self.unregister(ident)
        self.active.clear()
        self.callbacks.clear()
        self.events.clear()


def native():
    user=ct.WinDLL('user32',use_last_error=True)
    system=ct.WinDLL('kernel32',use_last_error=True)
    result=ct.c_ssize_t
    callback=ct.WINFUNCTYPE(result,wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM)

    class WindowClass(ct.Structure):
        _fields_=[
            ('style',wt.UINT),('callback',callback),('class_extra',ct.c_int),
            ('window_extra',ct.c_int),('instance',wt.HINSTANCE),
            ('icon',wt.HICON),('cursor',wt.HANDLE),('background',wt.HBRUSH),
            ('menu',wt.LPCWSTR),('name',wt.LPCWSTR),
        ]

    def u(name,result,*args):
        return bind_winapi(user,name,result,*args)
    return SimpleNamespace(
        callback=callback,
        WindowClass=WindowClass,
        module=bind_winapi(system,'GetModuleHandleW',wt.HINSTANCE,wt.LPCWSTR),
        register_class=u('RegisterClassW',wt.ATOM,ct.POINTER(WindowClass)),
        unregister_class=u('UnregisterClassW',wt.BOOL,wt.LPCWSTR,wt.HINSTANCE),
        create_window=u('CreateWindowExW',wt.HWND,wt.DWORD,wt.LPCWSTR,wt.LPCWSTR,wt.DWORD,
                        ct.c_int,ct.c_int,ct.c_int,ct.c_int,wt.HWND,wt.HMENU,wt.HINSTANCE,ct.c_void_p),
        destroy_window=u('DestroyWindow',wt.BOOL,wt.HWND),
        default=u('DefWindowProcW',result,wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM),
        register_key=u('RegisterHotKey',wt.BOOL,wt.HWND,ct.c_int,wt.UINT,wt.UINT),
        unregister_key=u('UnregisterHotKey',wt.BOOL,wt.HWND,ct.c_int),
    )


class HotkeyWindow:
    """Give Tk a real HWND to dispatch WM_HOTKEY even with all UI hidden."""
    def __init__(self, root):
        self.root=root
        self.api=native()
        self.hwnd=None
        self.registered=False
        self.name='FileOrbitHotkeys_'+uuid.uuid4().hex
        self.instance=self.api.module(None)
        self.proc=self.api.callback(self.message)
        self.bindings=Bindings(self.register,self.unregister)
        cls=self.api.WindowClass(0,self.proc,0,0,self.instance,None,None,None,
                                 None,self.name)
        if not self.api.register_class(ct.byref(cls)):
            raise OSError(ct.get_last_error(),'Unable to register FilesOrbit hotkeys window.')
        self.registered=True
        self.hwnd=self.api.create_window(0,self.name,'',0,0,0,0,0,
                                         ct.c_void_p(-3),None,self.instance,None)
        if not self.hwnd:
            error=ct.get_last_error()
            self.close()
            raise OSError(error,'Unable to start FilesOrbit hotkeys.')

    def register(self,ident,mods,code):
        return self.api.register_key(self.hwnd,ident,mods,code)

    def unregister(self,ident):
        if self.hwnd:
            self.api.unregister_key(self.hwnd,ident)

    def message(self,hwnd,msg,wparam,lparam):
        if msg==WM_HOTKEY:
            ident=int(wparam)
            token=self.bindings.event_token(ident,int(lparam))
            if token is not None:
                try:
                    self.root.after_idle(self.bindings.dispatch,ident,token)
                except (RuntimeError, OSError, ValueError, TclError):
                    pass
            return 0
        return self.api.default(hwnd,msg,wparam,lparam)

    def bind(self,slots,modifiers,code,callback,commit=None):
        return self.bindings.bind(slots,modifiers,code,callback,commit=commit)

    def close(self):
        self.bindings.close()
        if self.hwnd:
            self.api.destroy_window(self.hwnd)
            self.hwnd=None
        if self.registered:
            self.api.unregister_class(self.name,self.instance)
            self.registered=False
