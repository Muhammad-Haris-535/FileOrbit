"""Transient monitor backdrop plus crisp layered foreground, using the existing Tk pump."""
import ctypes as ct
from ctypes import wintypes as w
import uuid

from .platform import bind_winapi

from PIL import Image
from .backdrop import capture_size, softened, effect_alpha, LIGHT_BLACK

if hasattr(ct,'windll'):
    u,g,k=(ct.WinDLL(name) for name in ('user32','gdi32','kernel32'))
    timer_api=ct.WinDLL('winmm')
    LRESULT=ct.c_ssize_t
    PROC=ct.WINFUNCTYPE(LRESULT,w.HWND,w.UINT,w.WPARAM,w.LPARAM)

    class WNDCLASS(ct.Structure):
        _fields_=[('style',w.UINT),('proc',PROC),('cbClsExtra',ct.c_int),('cbWndExtra',ct.c_int),
                  ('instance',w.HINSTANCE),('icon',w.HICON),('cursor',w.HANDLE),('bg',w.HBRUSH),
                  ('menu',w.LPCWSTR),('name',w.LPCWSTR)]
    class BINFO(ct.Structure):
        _fields_=[('size',w.DWORD),('width',w.LONG),('height',w.LONG),('planes',w.WORD),
                  ('bits',w.WORD),('compression',w.DWORD),('sizeImage',w.DWORD),('xpels',w.LONG),
                  ('ypels',w.LONG),('used',w.DWORD),('important',w.DWORD)]
    class Blend(ct.Structure):
        _fields_=[('op',ct.c_ubyte),('flags',ct.c_ubyte),('alpha',ct.c_ubyte),('format',ct.c_ubyte)]
    class Track(ct.Structure):
        _fields_=[('size',w.DWORD),('flags',w.DWORD),('target',w.HWND),('hover',w.DWORD)]
    class Paint(ct.Structure):
        _fields_=[('hdc',w.HDC),('erase',w.BOOL),('rect',w.RECT),('restore',w.BOOL),('update',w.BOOL),
                  ('reserved',ct.c_ubyte*32)]
    class MonitorInfo(ct.Structure):
        _fields_=[('size',w.DWORD),('total',w.RECT),('work',w.RECT),('flags',w.DWORD)]
    class HighContrast(ct.Structure):
        _fields_=[('size',w.UINT),('flags',w.DWORD),('scheme',w.LPWSTR)]

    api=bind_winapi
    begin_period=api(timer_api,'timeBeginPeriod',w.UINT,w.UINT)
    end_period=api(timer_api,'timeEndPeriod',w.UINT,w.UINT)
    mod=api(k,'GetModuleHandleW',w.HINSTANCE,w.LPCWSTR)
    load=api(u,'LoadCursorW',w.HANDLE,w.HINSTANCE,ct.c_void_p)
    reg=api(u,'RegisterClassW',w.WORD,ct.POINTER(WNDCLASS))
    unreg=api(u,'UnregisterClassW',w.BOOL,w.LPCWSTR,w.HINSTANCE)
    create=api(u,'CreateWindowExW',w.HWND,w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,
               ct.c_int,ct.c_int,ct.c_int,ct.c_int,w.HWND,w.HMENU,w.HINSTANCE,ct.c_void_p)
    default=api(u,'DefWindowProcW',LRESULT,w.HWND,w.UINT,w.WPARAM,w.LPARAM)
    destroy=api(u,'DestroyWindow',w.BOOL,w.HWND)
    getwindow=api(u,'GetWindow',w.HWND,w.HWND,w.UINT)
    invalidate=api(u,'InvalidateRect',w.BOOL,w.HWND,ct.POINTER(w.RECT),w.BOOL)
    refresh=api(u,'UpdateWindow',w.BOOL,w.HWND)
    focus=api(u,'SetFocus',w.HWND,w.HWND)
    foreground=api(u,'SetForegroundWindow',w.BOOL,w.HWND)
    getforeground=api(u,'GetForegroundWindow',w.HWND)
    setpos=api(u,'SetWindowPos',w.BOOL,w.HWND,w.HWND,ct.c_int,ct.c_int,ct.c_int,ct.c_int,w.UINT)
    setcursor=api(u,'SetCursor',w.HANDLE,w.HANDLE)
    track=api(u,'TrackMouseEvent',w.BOOL,ct.POINTER(Track))
    getkey=api(u,'GetKeyState',ct.c_short,ct.c_int)
    update=api(u,'UpdateLayeredWindow',w.BOOL,w.HWND,w.HDC,ct.POINTER(w.POINT),ct.POINTER(w.SIZE),
               w.HDC,ct.POINTER(w.POINT),w.DWORD,ct.POINTER(Blend),w.DWORD)
    screen=api(u,'GetDC',w.HDC,w.HWND)
    release=api(u,'ReleaseDC',ct.c_int,w.HWND,w.HDC)
    begin=api(u,'BeginPaint',w.HDC,w.HWND,ct.POINTER(Paint))
    end=api(u,'EndPaint',w.BOOL,w.HWND,ct.POINTER(Paint))
    fill=api(u,'FillRect',ct.c_int,w.HDC,ct.POINTER(w.RECT),w.HBRUSH)
    stock=api(g,'GetStockObject',w.HANDLE,ct.c_int)
    setalpha=api(u,'SetLayeredWindowAttributes',w.BOOL,w.HWND,w.DWORD,ct.c_ubyte,w.DWORD)
    cursorpos=api(u,'GetCursorPos',w.BOOL,ct.POINTER(w.POINT))
    windowat=api(u,'WindowFromPoint',w.HWND,w.POINT)
    dc=api(g,'CreateCompatibleDC',w.HDC,w.HDC)
    delete_dc=api(g,'DeleteDC',w.BOOL,w.HDC)
    dib=api(g,'CreateDIBSection',w.HBITMAP,w.HDC,ct.POINTER(BINFO),w.UINT,ct.POINTER(ct.c_void_p),w.HANDLE,w.DWORD)
    select=api(g,'SelectObject',w.HANDLE,w.HDC,w.HANDLE)
    delete=api(g,'DeleteObject',w.BOOL,w.HANDLE)
    params=api(u,'SystemParametersInfoW',w.BOOL,w.UINT,w.UINT,ct.c_void_p,w.UINT)

    monitor_at=api(u,'MonitorFromPoint',w.HANDLE,w.POINT,w.DWORD)
    monitor_info=api(u,'GetMonitorInfoW',w.BOOL,w.HANDLE,ct.POINTER(MonitorInfo))
    metrics=api(u,'GetSystemMetrics',ct.c_int,ct.c_int)
    stretch_mode=api(g,'SetStretchBltMode',ct.c_int,w.HDC,ct.c_int)
    brush_origin=api(g,'SetBrushOrgEx',w.BOOL,w.HDC,ct.c_int,ct.c_int,ct.POINTER(w.POINT))
    stretch_copy=api(g,'StretchBlt',w.BOOL,w.HDC,ct.c_int,ct.c_int,ct.c_int,ct.c_int,
                     w.HDC,ct.c_int,ct.c_int,ct.c_int,ct.c_int,w.DWORD)
    stretch_pixels=api(g,'StretchDIBits',ct.c_int,w.HDC,ct.c_int,ct.c_int,ct.c_int,ct.c_int,
                       ct.c_int,ct.c_int,ct.c_int,ct.c_int,ct.c_void_p,ct.POINTER(BINFO),w.UINT,w.DWORD)
    flush_gdi=api(g,'GdiFlush',w.BOOL)

def _monitor_rect(layout):
    left,top=layout.origin
    width,height=layout.size
    x=left+max(0,width//2)
    y=top+max(0,height//2)
    handle=monitor_at(w.POINT(x,y),2) # MONITOR_DEFAULTTONEAREST
    data=MonitorInfo()
    data.size=ct.sizeof(MonitorInfo)
    if handle and monitor_info(handle,ct.byref(data)):
        r=data.total
        if r.right>r.left and r.bottom>r.top:
            return (r.left,r.top),(r.right-r.left,r.bottom-r.top)
    return layout.origin,layout.size

def _rgba_header(width,height):
    return BINFO(ct.sizeof(BINFO),width,-height,1,32,0,0,0,0,0,0)

def _tidy_scale(port):
    if stretch_mode(port,4): # HALFTONE
        brush_origin(port,0,0,None)

def _local_softened(origin,size,scale):
    """Take one reduced, local screenshot. Return only tinted, blurred BGRX pixels."""
    # Do not capture another session, protected desktop, or a remote redirect.
    if metrics(0x1000) or metrics(0x2001): # SM_REMOTESESSION, SM_REMOTECONTROL
        return None
    width,height=capture_size(*size)
    if not width or not height:
        return None
    n=width*height*4
    info=_rgba_header(width,height)
    source=screen(None)
    if not source:
        return None
    temp=bitmap=prev=None
    bits=ct.c_void_p()
    try:
        temp=dc(source)
        if not temp:
            return None
        bitmap=dib(source,ct.byref(info),0,ct.byref(bits),None,0)
        if not bitmap or not bits:
            return None
        prev=select(temp,bitmap)
        if not prev or prev==ct.c_void_p(-1).value:
            return None
        _tidy_scale(temp)
        # SRCCOPY deliberately excludes auxiliary layered/protected windows.
        if not stretch_copy(temp,0,0,width,height,source,*origin,*size,0x00CC0020):
            return None
        if not flush_gdi():
            return None
        with Image.frombytes('RGB',(width,height),ct.string_at(bits,n),'raw','BGRX') as captured:
            # Invalid/blank remote capture looks like a blackout at alpha=255.
            if not captured.getbbox():
                return None
            with softened(captured,size,scale) as image:
                return info,ct.create_string_buffer(image.tobytes('raw','BGRX'))
    finally:
        if bits:
            ct.memset(bits,0,n)
        if temp and prev and prev!=ct.c_void_p(-1).value:
            select(temp,prev)
        if bitmap:
            delete(bitmap)
        if temp:
            delete_dc(temp)
        release(None,source)

def system_visuals():
    if not hasattr(ct,'windll'):
        return True, False
    value=w.BOOL()
    motion=bool(value.value) if params(0x1042,0,ct.byref(value),0) else True
    hc=HighContrast(ct.sizeof(HighContrast),0,None)
    contrast=bool(hc.flags&1) if params(0x0042,hc.size,ct.byref(hc),0) else False
    return motion,contrast

class Layer:
    def __init__(self,root,layout,listener,*,allow_blur=True,dim_fallback=LIGHT_BLACK,title='FilesOrbit actions'):
        self.root=root
        self.screen_layout=layout
        self.layout=layout.viewport()
        self.listener=listener
        self.name='FileOrbitOverlay'+uuid.uuid4().hex
        self.module=mod(None)
        self.arrow=load(None,ct.c_void_p(32512))
        self.hand=load(None,ct.c_void_p(32649))
        self.mouse_hand=False
        self.h=self.scrim=self.mem=self.bitmap=self.old=None
        self.tracking=set()
        self.dim=-1
        self.fade=0.
        self.dim_fallback=dim_fallback
        self.backdrop=None
        self.backdrop_origin,self.backdrop_size=_monitor_rect(layout)
        self.last_focus=None
        self.coarse_timer=True
        self.shown=False
        self.had_focus=False
        self.src=w.POINT(0,0)
        self.dest=w.POINT(*self.layout.origin)
        self.size=w.SIZE(*self.layout.size)
        self.bits=ct.c_void_p()
        self.blend=Blend(0,0,255,1)
        self.proc=PROC(self._proc)
        klass=WNDCLASS(0,self.proc,0,0,self.module,None,self.arrow,None,None,self.name)
        self.registered=bool(reg(ct.byref(klass)))
        if not self.registered:
            raise OSError('Cannot register FilesOrbit overlay window.')
        try:
            self.scrim=create(0x00080000|0x00000080|0x00000008|0x08000000,
                              self.name,'',0x80000000,*self.backdrop_origin,*self.backdrop_size,
                              None,None,self.module,None)
            if not self.scrim or not setalpha(self.scrim,0,1,2):
                raise OSError('Cannot create FilesOrbit dimmer.')
            self.h=create(0x00080000|0x00000080|0x00000008,self.name,title,
                          0x80000000,self.dest.x,self.dest.y,self.size.cx,self.size.cy,
                          self.scrim,None,self.module,None)
            if not self.h:
                raise OSError('Cannot create FilesOrbit overlay window.')
            s=screen(None)
            try:
                self.mem=dc(s)
                info=BINFO(ct.sizeof(BINFO),self.size.cx,-self.size.cy,1,32,0,0,0,0,0,0)
                self.bitmap=dib(s,ct.byref(info),0,ct.byref(self.bits),None,0)
            finally:
                release(None,s)
            if not self.mem or not self.bitmap or not self.bits:
                raise OSError('Cannot create FilesOrbit composition surface.')
            self.old=select(self.mem,self.bitmap)
            # Both HWNDs are still hidden, so the backdrop can never include this wheel.
            if allow_blur:
                try:
                    self.backdrop=_local_softened(self.backdrop_origin,self.backdrop_size,layout.scale)
                except (OSError,ValueError,MemoryError):
                    self.backdrop=None
        except BaseException:
            self.close()
            raise

    def _proc(self,h,msg,wp,lp):
        try:
            dimmer=h==self.scrim
            if msg==0x0014:
                return 1
            if msg==0x0021 and dimmer:
                return 3  # MA_NOACTIVATE: the foreground popup keeps the Escape key.
            if msg==0x000f:
                ps=Paint()
                port=begin(h,ct.byref(ps))
                try:
                    if dimmer:
                        self._paint_backdrop(port,ps.rect)
                finally:
                    end(h,ct.byref(ps))
                return 0
            if msg in (0x0010,0x007e,0x02e0):
                self.root.after_idle(self.listener,'dismiss')
                return 0
            if msg==0x0006 and not dimmer:
                if wp&0xffff:
                    self.had_focus=True
                elif self.shown and self.had_focus:
                    self.root.after(40,self.inactive)
                return 0
            if msg==0x0020:
                setcursor(self.hand if self.mouse_hand else self.arrow)
                return 1
            if msg in (0x0200,0x0201,0x0204):
                x,y=ct.c_short(lp&0xffff).value,ct.c_short((lp>>16)&0xffff).value
                if dimmer:
                    x+=self.backdrop_origin[0]-self.layout.origin[0]
                    y+=self.backdrop_origin[1]-self.layout.origin[1]
                if msg==0x0200:
                    if h not in self.tracking:
                        request=Track(ct.sizeof(Track),2,h,0)
                        if track(ct.byref(request)):
                            self.tracking.add(h)
                    self.listener('motion',x,y)
                elif msg==0x0201:
                    self.root.after_idle(self.listener,'click',x,y)
                else:
                    self.root.after_idle(self.listener,'dismiss')
                return 0
            if msg==0x02a3:
                self.tracking.discard(h)
                self.root.after_idle(self.check_leave)
                return 0
            if msg==0x0100:
                self.root.after_idle(self.listener,'key',int(wp),bool(getkey(0x10)&0x8000))
                return 0
        except Exception as e:
            self.root.report_callback_exception(type(e),e,e.__traceback__)
            self.root.after_idle(self.listener,'dismiss')
        return default(h,msg,wp,lp)

    def inactive(self):
        if self.h and self.shown and getforeground()!=self.h:
            self.listener('dismiss')

    def check_leave(self):
        if self.h:
            p=w.POINT()
            if not cursorpos(ct.byref(p)) or windowat(p) not in (self.scrim,self.h):
                self.listener('leave')

    def _paint_backdrop(self,port,clip):
        if self.backdrop:
            info,mem=self.backdrop
            _tidy_scale(port)
            drawn=stretch_pixels(port,0,0,*self.backdrop_size,0,0,info.width,-info.height,
                                 mem,ct.byref(info),0,0x00CC0020)
            if drawn not in (0,-1):
                return
            self._clear_backdrop()
            a=effect_alpha(self.fade,False,self.dim_fallback)
            if setalpha(self.scrim,0,a,2):
                self.dim=a
        fill(port,ct.byref(clip),stock(4)) # BLACK_BRUSH

    def _clear_backdrop(self):
        if self.backdrop:
            ct.memset(ct.addressof(self.backdrop[1]),0,ct.sizeof(self.backdrop[1]))
            self.backdrop=None

    def _above_backdrop(self):
        # An owned top-level popup is guaranteed to stay above its owner.
        # Verify the observable stack too, instead of trusting topmost siblings.
        if getwindow(self.h,4)!=self.scrim: # GW_OWNER
            return False
        other=self.scrim
        for i in range(128):
            other=getwindow(other,3) # GW_HWNDPREV
            if other==self.h:
                return True
            if not other:
                break
        return False

    def _use_dim_only(self):
        if self.backdrop:
            self._clear_backdrop()
            self.dim=effect_alpha(self.fade,False,self.dim_fallback)
            setalpha(self.scrim,0,self.dim,2)
            invalidate(self.scrim,None,False)
            refresh(self.scrim)

    def _raise_popup(self,showing=False):
        # NOOWNERZORDER keeps the inactive owner from being raised on our behalf.
        flags=0x0001|0x0002|0x0010|0x0200 # NOSIZE|NOMOVE|NOACTIVATE|NOOWNERZORDER
        if showing:
            flags|=0x0040 # SHOWWINDOW, atomically with the z-order change
        return bool(setpos(self.h,ct.c_void_p(-1),0,0,0,0,flags))

    def paint(self,img,dim):
        if not self.h:
            return
        self.fade=dim
        a=effect_alpha(dim,self.backdrop is not None,self.dim_fallback)
        if a!=self.dim:
            if not setalpha(self.scrim,0,a,2):
                raise OSError('Windows could not update the FilesOrbit backdrop.')
            self.dim=a
        packed=img.convert('RGBa').tobytes('raw','BGRa')
        ct.memmove(self.bits,packed,len(packed))
        if not update(self.h,None,ct.byref(self.dest),ct.byref(self.size),self.mem,ct.byref(self.src),
                      0,ct.byref(self.blend),2):
            raise OSError('Windows could not draw the FilesOrbit overlay.')
        if not self.shown:
            self.coarse_timer=begin_period(1)!=0
            self.shown=True
            self.last_focus=getforeground()
            # Reveal the non-activating owner before showing its owned wheel.
            # Avoid ShowWindow on already-raised siblings: some compositors
            # re-stack a layered window when the show and raise are split.
            flags=0x0001|0x0002|0x0010|0x0040 # NOSIZE|NOMOVE|NOACTIVATE|SHOWWINDOW
            if not setpos(self.scrim,ct.c_void_p(-1),0,0,0,0,flags):
                raise OSError('Windows could not show the FilesOrbit backdrop.')
            if not self._raise_popup(showing=True):
                raise OSError('Windows could not show the FilesOrbit wheel.')
            if self.backdrop and not self._above_backdrop():
                self._use_dim_only()
            foreground(self.h)
            focus(self.h)
        elif self.backdrop and not self._above_backdrop():
            if not self._raise_popup() or not self._above_backdrop():
                self._use_dim_only()

    def pointer(self,hot):
        if bool(hot)!=self.mouse_hand:
            self.mouse_hand=bool(hot)
            setcursor(self.hand if hot else self.arrow)

    def close(self):
        self.shown=False
        if not self.coarse_timer:
            end_period(1)
            self.coarse_timer=True
        restore=self.h and getforeground()==self.h
        if self.h:
            destroy(self.h)
            self.h=None
        if self.scrim:
            destroy(self.scrim)
            self.scrim=None
        self._clear_backdrop()
        if restore and self.last_focus:
            foreground(self.last_focus)
        if self.mem and self.old:
            select(self.mem,self.old)
        if self.bitmap:
            delete(self.bitmap)
            self.bitmap=None
        if self.mem:
            delete_dc(self.mem)
            self.mem=None
        if self.registered:
            unreg(self.name,self.module)
            self.registered=False
