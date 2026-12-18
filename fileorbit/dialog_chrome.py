"""Rounded FileOrbit dialog chrome with real Tk widgets and an alpha backing.

The visible form remains an ordinary native Tk window for access to tab order,
controls, file picker ownership and the clipboard. Its opaque interior sits
inside a second, non-activating layered surface containing only chrome. The
backing has no taskbar entry, never receives input and repaints only on resize.
"""

from functools import lru_cache
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageDraw, ImageFilter, ImageTk

from .platform import bind_winapi

RADIUS = 32
PANEL = '#F3F5F5'
PANEL_RGBA = (243, 245, 245, 255)
INK = FG = '#232A29'
MUTED = '#545F5D'
CARD = '#FCFDFD'
EDGE = '#DCE4E2'
ACCENT = '#303836'
SOFT = '#E8EEEC'
FOCUS = '#596E65'
ERROR = '#8C3540'

# Ordered base, pressed, focused, hovered, disabled. Image state ordering is
# deliberate: focus remains visible while hovering, not only away from a control.
SECONDARY_SURFACES = (
    (('#FCFDFD', '#EEF2F1'), '#D1DAD7'),
    (('#DCE5E1', '#D4DEDA'), '#A5B5AE'),
    (('#FCFDFD', '#EDF2EF'), FOCUS),
    (('#F8FCFA', '#E3EBE7'), '#A7B7B0'),
    (('#EEF1F0', '#EAEFEC'), '#D9E1DE'),
)
PRIMARY_SURFACES = (
    (('#404A46', '#2B3430'), '#2B3430'),
    (('#2D3833', '#1F2823'), '#171F1A'),
    (('#46544D', '#303C36'), '#75998A'),
    (('#4C5853', '#353F3A'), '#293531'),
    (('#E3EAE7', '#DDE4E1'), '#D3DED8'),
)
FIELD_SURFACES = (
    ((CARD, '#F5F8F7'), '#CCD8D2'),
    (('#EDF4F0', '#E7F0EB'), '#A2B6AC'),
    ((CARD, '#F5F8F7'), FOCUS),
    ((CARD, '#EDF3F0'), '#A2B6AC'),
    (('#EDF1EF', '#EAF0ED'), '#DBE3DF'),
)
CLOSE_SURFACES = (
    ((SOFT, '#E2EAE6'), '#D9E3DE'),
    (('#D7E2DC', '#CFDBD4'), '#A7B8AD'),
    (('#F0F5F2', '#E3ECE7'), FOCUS),
    (('#F8FCFA', '#DBE8E0'), '#A9BFB3'),
    (('#EFF2F0', '#E8EFEB'), '#D9E3DE'),
)


@lru_cache(maxsize=6)
def backdrop(size, scale, fill=PANEL_RGBA, radius=RADIUS, content_inset=0):
    """Logical form size in physical pixels; render AA once per distinct size."""
    w, h = size
    margin = max(12, round(24 * scale))
    sw, sh = w + 2 * margin, h + 2 * margin
    # Render the same solid fill behind the opaque Tk interior. Its corners
    # never intersect the antialiased outline because that interior is inset.
    factor = 2 if sw * sh > 2_000_000 else 3
    mask = Image.new('L', (sw * factor, sh * factor))
    x = margin * factor
    ImageDraw.Draw(mask).rounded_rectangle(
        (x, x, (margin + w) * factor - 1, (margin + h) * factor - 1),
        radius=min(round(radius * scale * factor), min(w, h) * factor // 2),
        fill=255)
    mask = mask.resize((sw, sh), Image.Resampling.LANCZOS)
    shade = Image.new('L', (sw, sh))
    shade.paste(mask, (0, round(4 * scale)))
    shade = shade.filter(ImageFilter.GaussianBlur(max(2, 8 * scale)))
    shade = shade.point(lambda a: round(a * .35))
    picture = Image.new('RGBA', (sw, sh), (23, 30, 27, 0))
    picture.putalpha(shade)
    face = Image.new('RGBA', (sw, sh), fill)
    face.putalpha(mask)
    picture.alpha_composite(face)
    if content_inset:
        # Some WC/X11 compositor pairs can raise a separately layered
        # window over its Tk form. An empty center means the AA frame can
        # never obscure controls or consume their clicks in either stack.
        inside=margin+content_inset
        if w>2*content_inset and h>2*content_inset:
            picture.paste((0,0,0,0),(inside,inside,margin+w-content_inset,margin+h-content_inset))
    return margin, (sw, sh), picture.convert('RGBa').tobytes('raw', 'BGRa')


@lru_cache(maxsize=1)
def native():
    import ctypes as C
    from ctypes import wintypes as W
    u, g, k = (C.WinDLL(name) for name in ('user32','gdi32','kernel32'))

    class Bitmap(C.Structure):
        _fields_ = [('n', W.DWORD), ('w', W.LONG), ('h', W.LONG),
                    ('p', W.WORD), ('b', W.WORD), ('c', W.DWORD),
                    ('len', W.DWORD), ('x', W.LONG), ('y', W.LONG),
                    ('used', W.DWORD), ('important', W.DWORD)]

    class Blend(C.Structure):
        _fields_ = [(key, C.c_ubyte) for key in ('op', 'flags', 'alpha', 'format')]

    bind = bind_winapi

    hwnd, dc, ptr, num, word = W.HWND, W.HDC, C.c_void_p, C.c_int, W.DWORD
    return SimpleNamespace(
        C=C, W=W, Bitmap=Bitmap, Blend=Blend,
        mod=bind(k, 'GetModuleHandleW', W.HMODULE, W.LPCWSTR),
        create=bind(u, 'CreateWindowExW', hwnd, word, W.LPCWSTR, W.LPCWSTR, word,
                    num, num, num, num, hwnd, W.HMENU, W.HINSTANCE, ptr),
        destroy=bind(u, 'DestroyWindow', W.BOOL, hwnd),
        parent=bind(u, 'GetAncestor', hwnd, hwnd, W.UINT),
        rect=bind(u, 'GetWindowRect', W.BOOL, hwnd, C.POINTER(W.RECT)),
        dpi=bind(u, 'GetDpiForWindow', W.UINT, hwnd),
        visible=bind(u, 'IsWindowVisible', W.BOOL, hwnd),
        show=bind(u, 'ShowWindow', W.BOOL, hwnd, num),
        pos=bind(u, 'SetWindowPos', W.BOOL, hwnd, hwnd, num, num, num, num, W.UINT),
        dc=bind(g, 'CreateCompatibleDC', dc, dc),
        delete_dc=bind(g, 'DeleteDC', W.BOOL, dc),
        dib=bind(g, 'CreateDIBSection', W.HBITMAP, dc, C.POINTER(Bitmap), W.UINT,
                 C.POINTER(ptr), W.HANDLE, word),
        select=bind(g, 'SelectObject', W.HANDLE, dc, W.HANDLE),
        delete=bind(g, 'DeleteObject', W.BOOL, W.HANDLE),
        update=bind(u, 'UpdateLayeredWindow', W.BOOL, hwnd, dc, C.POINTER(W.POINT),
                    C.POINTER(W.SIZE), dc, C.POINTER(W.POINT), word, C.POINTER(Blend), word))


class AlphaChrome:
    def __init__(self, window, fill=PANEL_RGBA, radius=RADIUS):
        self.window = window
        self.fill, self.radius = fill, radius
        self.win = n = native()
        # LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE, WS_POPUP.
        self.handle = n.create(0x080800a0, 'STATIC', '', 0x80000000,
                               0, 0, 1, 1, None, None, n.mod(None), None)
        self.mem = n.dc(None)
        self.bitmap = self.before = self.pending = self.last = None
        if not self.handle or not self.mem:
            self.close()
            raise OSError('Could not create alpha chrome')
        for event in ('<Configure>', '<Map>', '<FocusIn>'):
            window.bind(event, self.changed, add='+')
        window.bind('<Unmap>', self.unmap, add='+')
        window.bind('<Destroy>', self.cleanup, add='+')

    def changed(self, event):
        if event.widget is self.window and self.handle and self.pending is None:
            self.pending = self.window.after_idle(self.refresh)

    def unmap(self, event):
        if event.widget is self.window and self.handle:
            self.win.show(self.handle, 0)

    def cleanup(self, event):
        if event.widget is self.window:
            self.close()

    def close(self):
        if self.pending is not None:
            self.window.after_cancel(self.pending)
            self.pending = None
        n = self.win
        if self.bitmap:
            n.select(self.mem, self.before)
            n.delete(self.bitmap)
            self.bitmap = None
        if self.mem:
            n.delete_dc(self.mem)
            self.mem = None
        if self.handle:
            n.destroy(self.handle)
            self.handle = None

    def refresh(self):
        self.pending = None
        if not self.handle or not self.window.winfo_exists():
            return
        n, d = self.win, self.window
        raw = d.winfo_id()
        h = n.parent(raw, 2) or raw   # GA_ROOT, the actual Tk wrapper
        r = n.W.RECT()
        if not n.visible(h) or not n.rect(h, n.C.byref(r)):
            return
        scale = (n.dpi(h) or 96) / 96
        # The visible content HWND begins 12 DIP inside the rounded shell.
        # 12 DIP exceeds the 32 DIP radius's ~9.4 DIP cut on the diagonal.
        inset = round(12 * scale)
        size = r.right - r.left + 2 * inset, r.bottom - r.top + 2 * inset
        key = (size, scale)
        if self.last != key:
            margin, (w, hpx), pixels = backdrop(size, scale, self.fill, self.radius, inset)
            info = n.Bitmap(n.C.sizeof(n.Bitmap), w, -hpx, 1, 32, 0, 0, 0, 0, 0, 0)
            bits = n.C.c_void_p()
            new = n.dib(None, n.C.byref(info), 0, n.C.byref(bits), None, 0)
            if not new or not bits:
                return
            old = n.select(self.mem, new)
            if self.bitmap:
                n.delete(self.bitmap)
            else:
                self.before = old
            self.bitmap = new
            n.C.memmove(bits, pixels, len(pixels))
            dest = n.W.POINT(r.left - inset - margin, r.top - inset - margin)
            first = n.W.POINT(0, 0)
            dims = n.W.SIZE(w, hpx)
            blend = n.Blend(0, 0, 255, 1)
            if n.update(self.handle, None, n.C.byref(dest), n.C.byref(dims),
                        self.mem, n.C.byref(first), 0, n.C.byref(blend), 2):
                self.last = key
        if self.last == key:
            margin = max(12, round(24 * scale))
            x, y = r.left - inset - margin, r.top - inset - margin
            # Place directly behind the real form, below any native child
            # dialogs such as Save As. Do not switch activation.
            n.pos(self.handle, h, x, y, 0, 0, 0x0051)


def scale_px(window):
    scale = max(.75, min(4.0, window.winfo_fpixels('1i') / 96.0))
    return lambda size: max(1, round(size * scale))


def rounded_surface(size, tone, edge, radius=9, border=1):
    """Tiny high-DPI texture that remains sharp when stretched by ttk."""
    q = 4
    w, h = (size, size) if isinstance(size, int) else size
    w, h = w*q, h*q
    mask = Image.new('L', (w, h))
    rim = ImageDraw.Draw(mask)
    rim.rounded_rectangle((0, 0, w-1, h-1), radius=radius*q, fill=255)
    stops = tone if isinstance(tone, tuple) else (tone, tone)
    face = Image.new('RGBA', (w, h), edge)
    # Draw a gradient inside the rim; the 9-slice preserves the top glint.
    inner = Image.new('L', (w, h))
    b = border*q
    ImageDraw.Draw(inner).rounded_rectangle((b,b,w-1-b,h-1-b),
                                          radius=max(0,(radius-border)*q),fill=255)
    gradient = Image.linear_gradient('L').resize((w,h),Image.Resampling.BILINEAR)
    from PIL import ImageOps
    tint = ImageOps.colorize(gradient,*stops).convert('RGBA')
    face.paste(tint,(0,0),inner)
    face.putalpha(mask)
    return face.resize((w//q,h//q),Image.Resampling.LANCZOS)


def icon(kind, width, height, color=FG):
    q = 4
    high = Image.new('RGBA',(width*q,height*q))
    draw = ImageDraw.Draw(high)
    u = min(width,height) / 24
    cx,cy = width*q/2,height*q/2
    def trace(*points):
        points = [(round(cx+x*u*q),round(cy+y*u*q)) for x,y in points]
        stroke = max(1,round(1.8*u*q))
        draw.line(points,fill=color,width=stroke,joint='curve')
        r = stroke/2
        for x,y in (points[0],points[-1]):
            draw.ellipse((round(x-r),round(y-r),round(x+r),round(y+r)),fill=color)
    if kind == 'close':
        trace((-4,-4),(4,4))
        trace((4,-4),(-4,4))
    elif kind == 'chevron':
        trace((-4.8,-2.0),(0,2.4),(4.8,-2.0))
    elif kind == 'orbit':
        a = 7.5*u*q
        draw.ellipse((cx-a,cy-a,cx+a,cy+a),outline=color,width=max(1,round(1.7*u*q)))
        a = 2.3*u*q
        draw.ellipse((cx+1*u*q-a,cy-6.5*u*q-a,cx+1*u*q+a,cy-6.5*u*q+a),
                     fill=color)
    return high.resize((width,height),Image.Resampling.LANCZOS)


def _image_cache(window):
    root = window._root()
    return root.__dict__.setdefault('_fileorbit_style_images', {})


def _surface(window, styles, name, px, palette, size=32, radius=9):
    cache = _image_cache(window)
    if name not in cache:
        images = [ImageTk.PhotoImage(rounded_surface(
            px(size), tone, edge, px(radius), px(2 if i == 2 else 1)), master=window)
                  for i, (tone,edge) in enumerate(palette)]
        styles.element_create(name, 'image', images[0], ('disabled', images[4]),
                              ('pressed', images[1]), ('focus', images[2]),
                              ('active', images[3]), border=px(radius+1),
                              padding=px(1), sticky='nswe')
        cache[name] = images
    return name


def button_style(window, styles, name, px, palette, size=32, radius=9):
    """Keep ttk.Button activation, tab order and disabled semantics."""
    surface = _surface(window, styles, name + '.orbitface', px, palette, size, radius)
    styles.layout(name, [(surface, {'sticky':'nswe','children':[
        ('Button.padding',{'sticky':'nswe','children':[
            ('Button.label',{'sticky':'nswe'})]})]})])


def request_close(window):
    """X, Escape and the WM close request take exactly the same action."""
    command = window.protocol('WM_DELETE_WINDOW')
    if command:
        window.tk.call(command)
    else:
        window.destroy()
    return 'break'


def close_button(parent, command, *, image_size=None):
    px = scale_px(parent)
    size = image_size or px(24)
    images = _image_cache(parent)
    key = ('close-glyph', size)
    if key not in images:
        images[key] = ImageTk.PhotoImage(icon('close',size,size), master=parent)
    # The literal accessible label stays "Close"; only the X is painted.
    button = ttk.Button(parent, text='Close', image=images[key], compound='image',
                        style='OrbitClose.TButton', width=0, command=command)
    button.bind('<Return>', lambda _: (button.invoke(), 'break')[1])
    return button


def install_caption(window, title):
    """In-form title and accessible X. Can also run with a system frame."""
    window.configure(background=PANEL)
    px = scale_px(window)
    title_bar = ttk.Frame(window,padding=(px(9),px(4),px(4),px(5)))
    title_bar.pack(fill='x',side='top')
    images = _image_cache(window)
    size = px(19)
    key = ('orbit-glyph', size)
    if key not in images:
        images[key] = ImageTk.PhotoImage(icon('orbit',size,size,MUTED), master=window)
    text = ttk.Label(title_bar,text=title,style='OrbitTitle.TLabel',
                     image=images[key],compound='left',padding=(px(4),0))
    text.pack(side='left',fill='x')
    xbutton = close_button(title_bar,lambda:request_close(window))
    xbutton.pack(side='right')
    ttk.Separator(window).pack(fill='x',padx=px(10))
    window.bind('<Alt-F4>',lambda _:request_close(window))
    return title_bar, text


def apply(window, title):
    """Install chrome while the window is hidden. Returns False on fallback."""
    try:
        chrome = AlphaChrome(window)
    except (OSError, AttributeError, tk.TclError):
        return False
    try:
        window.overrideredirect(True)
        title_bar, text = install_caption(window, title)
        drag = []

        def start(e):
            h = chrome.win.parent(window.winfo_id(), 2) or window.winfo_id()
            r = chrome.win.W.RECT()
            if chrome.win.rect(h, chrome.win.C.byref(r)):
                drag[:] = [h, r.left - e.x_root, r.top - e.y_root]

        def move(e):
            if drag:
                h, tx, ty = drag
                chrome.win.pos(h, None, tx + e.x_root, ty + e.y_root, 0, 0, 0x0015)

        for part in (title_bar, text):
            part.bind('<ButtonPress-1>', start)
            part.bind('<B1-Motion>', move)
        grip=tk.Canvas(window, width=16, height=16, background=PANEL,
                       highlightthickness=0, cursor='bottom_right_corner')
        for offset in (6,10,14):
            grip.create_line(offset, 14, 14, offset, fill='#879B92')
        grip.place(relx=1, rely=1, anchor='se')
        resize_state=[]
        def resize_start(e):
            h=chrome.win.parent(window.winfo_id(),2) or window.winfo_id()
            r=chrome.win.W.RECT()
            if chrome.win.rect(h,chrome.win.C.byref(r)):
                resize_state[:]=[h,e.x_root,e.y_root,r.right-r.left,r.bottom-r.top]
        def resize_move(e):
            if resize_state:
                h,x,y,w0,h0=resize_state
                mw,mh=window.minsize()
                chrome.win.pos(h,None,0,0,max(mw,w0+e.x_root-x),max(mh,h0+e.y_root-y),0x0016)
        grip.bind('<ButtonPress-1>',resize_start)
        grip.bind('<B1-Motion>',resize_move)
        window._fileorbit_chrome = chrome
        window._fileorbit_chrome_widgets = (title_bar,grip)
        return True
    except tk.TclError:
        chrome.close()
        window.overrideredirect(False)
        return False


def style(root):
    from tkinter import font
    fonts = set(font.families(root))
    family = ('Segoe UI Variable Text' if 'Segoe UI Variable Text' in fonts
              else 'Segoe UI' if 'Segoe UI' in fonts else 'TkDefaultFont')
    t = ttk.Style(root)
    if 'clam' not in t.theme_names():
        return family
    t.theme_use('clam')
    if getattr(root,'_fileorbit_styled',False):
        return family
    px = scale_px(root)
    t.configure('.', background=PANEL, foreground=FG, selectbackground=ACCENT,
                selectforeground='#FFFFFF', font=(family, 10), insertcolor=FG)
    t.configure('OrbitTitle.TLabel',font=(family,10,'bold'),foreground=MUTED)
    t.configure('OrbitHeading.TLabel',font=(family,17,'bold'),foreground=INK)
    t.configure('OrbitMuted.TLabel',foreground=MUTED)
    t.configure('OrbitError.TLabel',foreground=ERROR)
    t.configure('TSeparator',background=EDGE,lightcolor=EDGE,darkcolor=EDGE,bordercolor=EDGE)
    t.configure('TLabelframe',bordercolor=EDGE,lightcolor=CARD,darkcolor=EDGE,
                relief='solid',borderwidth=1)
    for name,palette,bg,fg,pad,font_spec,size in (
        ('TButton',SECONDARY_SURFACES,PANEL,FG,(px(12),px(4)),(family,10,'bold'),32),
        ('OrbitPrimary.TButton',PRIMARY_SURFACES,PANEL,'#FFFFFF',(px(15),px(4)),(family,10,'bold'),32),
        ('OrbitClose.TButton',CLOSE_SURFACES,PANEL,FG,0,(family,10),29),
    ):
        button_style(root,t,name,px,palette,size)
        t.configure(name,padding=pad,background=bg,foreground=fg,font=font_spec)
        t.map(name,foreground=[('disabled','#65746C'),('!disabled',fg)])
    field = _surface(root,t,'OrbitField.area',px,FIELD_SURFACES)
    arrows = [ImageTk.PhotoImage(icon('chevron',px(21),px(22),color),master=root)
              for color in (ACCENT,'#748078')]
    t.element_create('OrbitField.downarrow','image',arrows[0],('disabled',arrows[1]),
                     sticky='')
    _image_cache(root)['OrbitField.downarrow'] = arrows
    # Stick to the Combobox's native post, focus, mouse and key bindings;
    # only replace its paint elements. Editable DPI remains editable.
    t.layout('TCombobox',[(field,{'sticky':'nswe','children':[
        ('Combobox.padding',{'sticky':'nswe','children':[
            ('OrbitField.downarrow',{'side':'right','sticky':''}),
            ('Combobox.textarea',{'sticky':'nswe'}),
        ]})
    ]})])
    t.layout('TEntry',[(field,{'sticky':'nswe','children':[
        ('Entry.padding',{'sticky':'nswe','children':[
            ('Entry.textarea',{'sticky':'nswe'})
        ]})
    ]})])
    for name in ('TCombobox','TEntry'):
        t.configure(name,padding=(px(9),px(4),px(6),px(4)),fieldbackground=CARD)
        t.map(name,foreground=[('disabled','#65746C')])
    # This styles the stock pop-down Listbox, preserving arrows/Enter/Escape
    # and respecting the same focus handoff as an unstyled Combobox.
    t.configure('TCombobox',postoffset=(0,px(4),0,0))
    t.configure('ComboboxPopdownFrame',background=CARD,bordercolor=EDGE,
                lightcolor=EDGE,darkcolor=EDGE,borderwidth=1,relief='solid')
    t.configure('TProgressbar',background=FOCUS,troughcolor=SOFT,
                bordercolor=EDGE,lightcolor=FOCUS,darkcolor=FOCUS)
    for name in ('TCheckbutton','TRadiobutton'):
        t.configure(name,indicatorbackground=CARD,indicatorforeground=ACCENT,
                    indicatormargin=(0,0,px(5),0),focuscolor=FOCUS)
        t.map(name,indicatorbackground=[('disabled',SOFT),('selected','#DDE8E2')])
    for prop,value in {
        'background':CARD,'foreground':FG,'selectBackground':ACCENT,
        'selectForeground':'#FFFFFF','highlightColor':FOCUS,
        'highlightBackground':EDGE,'borderWidth':0,'highlightThickness':1,
        'font':(family,10),'selectBorderWidth':px(3)
    }.items():
        root.option_add('*Listbox.'+prop,value)
        root.option_add('*TCombobox*Listbox.'+prop,value)
    root._fileorbit_styled=True
    return family
