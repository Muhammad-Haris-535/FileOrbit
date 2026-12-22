"""A non-modal, monitor-anchored background shelf for video conversions."""
import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
import tkinter as tk
from tkinter import ttk

from . import platform as win
from .export_result import open_target
from .video_progress import SAVED_WITH_DAMAGE

BG, ROW, TEXT, MUTED = '#1b2029', '#232a36', '#f0f3fb', '#b7c3d6'

def anchor(area, width, height):
    left, top, right, bottom, scale = area
    margin = round(15 * scale)
    return max(left,right-width-margin), max(top,bottom-height-margin)

def _windows_position(w,x,y,width,height):
    user = ct.windll.user32
    user.GetAncestor.argtypes = (wt.HWND,wt.UINT)
    user.GetAncestor.restype = wt.HWND
    user.GetWindowLongW.argtypes = (wt.HWND,ct.c_int)
    user.GetWindowLongW.restype = ct.c_long
    user.SetWindowLongW.argtypes = (wt.HWND,ct.c_int,ct.c_long)
    user.SetWindowPos.argtypes = (wt.HWND,wt.HWND,ct.c_int,ct.c_int,ct.c_int,ct.c_int,wt.UINT)
    raw = w.winfo_id()
    h = user.GetAncestor(raw,2) or raw
    style = user.GetWindowLongW(h,-20)
    # TOOLWINDOW and NOACTIVATE; clear APPWINDOW so Alt+Tab/taskbar stay unchanged.
    user.SetWindowLongW(h,-20,(style | 0x08000080) & ~0x00040000)
    user.SetWindowPos(h,wt.HWND(-1),x,y,width,height,0x0010 | 0x0020 | 0x0040)

def stamp(seconds):
    n = int(max(0, seconds))
    return f'{n//3600}:{n//60%60:02}:{n%60:02}' if n>=3600 else f'{n//60}:{n%60:02}'

class Shelf:
    def __init__(self, app):
        self.app, self.rows, self.w = app, [], None
        self.origin = None

    def add(self, token, title):
        if self.w is None:
            self.origin = win.cursor()
            self.w = w = tk.Toplevel(self.app.root)
            w.withdraw()
            w.overrideredirect(True)
            w.configure(bg=BG,highlightthickness=1,highlightbackground='#3d485b')
            w.title('FilesOrbit video conversion')
            w.attributes('-topmost',True)
            if win.WINDOWS:
                w.attributes('-toolwindow',True)
            self.frame = tk.Frame(w,bg=BG,padx=10,pady=8)
            self.frame.pack(fill='both',expand=True)
            header = tk.Frame(self.frame,bg=BG)
            header.pack(fill='x',pady=(1,7))
            tk.Label(header,text='FilesOrbit  /  Video export',fg=TEXT,bg=BG,anchor='w',
                     font=('Segoe UI',10,'bold')).pack(side='left')
            self.count = tk.Label(header,fg=MUTED,bg=BG,anchor='e',font=('Segoe UI',9))
            self.count.pack(side='right')
            self.body = tk.Frame(self.frame,bg=BG)
            self.body.pack(fill='both',expand=True)
        row = Row(self,token,title)
        self.rows.append(row)
        self.layout()
        return row

    def layout(self):
        if not self.rows:
            if self.w is not None:
                self.w.destroy()
            self.w = None
            return
        ordered = sorted(self.rows, key=lambda r: {'running':0,'done':1,'queued':2}[r.state])
        for row in ordered:
            row.wrapper.pack_forget()
        for row in ordered[:4]:
            row.wrapper.pack(fill='x',pady=(0,4))
        active = sum(r.state!='done' for r in self.rows)
        hidden = max(0,len(self.rows)-4)
        self.count.configure(text=f'{active} active' + (f' · +{hidden}' if hidden else ''))
        self.w.update_idletasks()
        area = win.workarea(*self.origin,self.app.root)
        width = max(240,min(round(350 * area[-1]),area[2]-area[0]-20))
        height = min(self.w.winfo_reqheight(),area[3]-area[1]-20)
        x,y = anchor(area,width,height)
        if win.WINDOWS:
            self.w.geometry(f'{width}x{height}')
            self.w.update_idletasks()
            _windows_position(self.w,x,y,width,height)
            if self.w.state()=='withdrawn':
                self.w.deiconify()
                _windows_position(self.w,x,y,width,height)
        else:
            self.w.geometry(f'{width}x{height}{x:+d}{y:+d}')
            self.w.deiconify()

class Row:
    def __init__(self,shelf,token,title):
        self.shelf,self.token,self.state = shelf,token,'queued'
        self.timer=None
        self.mode=None
        self.last_percent=None
        self.closed=False
        self.wrapper=tk.Frame(shelf.body,bg=ROW,padx=9,pady=6)
        top=tk.Frame(self.wrapper,bg=ROW)
        top.pack(fill='x')
        short=title if len(title)<=32 else title[:22]+'…'+title[-9:]
        tk.Label(top,text=short,bg=ROW,fg=TEXT,anchor='w',font=('Segoe UI',9,'bold')).pack(side='left',fill='x',expand=True)
        self.button=tk.Button(top,text='Cancel',command=lambda:shelf.app.cancel(token),takefocus=False,
                              relief='flat',borderwidth=0,padx=5,pady=1,bg=ROW,fg=TEXT,
                              activebackground='#364258',activeforeground=TEXT,font=('Segoe UI',9))
        self.button.pack(side='right')
        self.bar=ttk.Progressbar(self.wrapper,orient='horizontal',maximum=100,mode='determinate')
        self.bar.pack(fill='x',pady=(3,3))
        self.label=tk.Label(self.wrapper,text='Queued…',bg=ROW,fg=MUTED,anchor='w',justify='left',
                            wraplength=270,font=('Segoe UI',9))
        self.label.pack(fill='x')

    def _bar(self,value):
        if value is None:
            if self.mode!='pulse':
                self.bar.configure(mode='indeterminate')
                self.bar.start(16)
                self.mode='pulse'
        else:
            if self.mode!='value':
                self.bar.stop()
                self.bar.configure(mode='determinate')
                self.mode='value'
            self.bar.configure(value=value)

    def start(self):
        self.state='running'
        self.update_video(('probing',None,0,None))
        self.shelf.layout()

    def update_video(self,event):
        if self.closed or self.state=='done':
            return
        phase,pct,elapsed,duration=event
        if phase in ('finalizing','verifying-damage'):
            note = ('Damaged frames detected · checking playback…'
                    if phase=='verifying-damage' else 'Finishing and verifying…')
            self.label.configure(text=note)
            self._bar(self.last_percent)
        elif phase=='probing':
            self.label.configure(text='Reading video…')
            self._bar(None)
        elif phase=='retrying':
            self.label.configure(text='Switching encoder…')
            self.last_percent=None
            self._bar(None)
        elif pct is not None:
            self.last_percent=pct
            self.label.configure(text=f'{pct}% converted  ·  {stamp(elapsed)} / {stamp(duration)}')
            self._bar(pct)
        else:
            label=f'{stamp(elapsed)} processed' if elapsed else 'Converting video…'
            self.label.configure(text=label)
            self._bar(None)

    def finish(self,ok,value):
        if self.closed:
            return
        self.state='done'
        self._bar(100 if ok else 0)
        damaged=ok and type(value) is tuple and len(value)==2 and value[0]==SAVED_WITH_DAMAGE
        text=('100% · Video saved. Damaged parts may have glitches or skipped frames.' if damaged else
              ('100% · Video saved' if ok else str(value)))
        self.label.configure(text=text,fg=TEXT)
        if ok:
            path=Path(value[1] if damaged else value).parent
            def show():
                try:
                    open_target(path)
                except OSError:
                    self.label.configure(text='Saved. Windows could not open the folder.')
                else:
                    self.destroy()
            self.button.configure(text='Open folder',command=show)
            self.timer=self.wrapper.after(16000 if damaged else 9000,self.destroy)
        else:
            self.button.configure(text='Dismiss',command=self.destroy)
        self.shelf.layout()

    def destroy(self):
        if self.closed:
            return
        self.closed=True
        if self.timer is not None:
            self.wrapper.after_cancel(self.timer)
        self.bar.stop()
        self.wrapper.destroy()
        self.shelf.rows.remove(self)
        self.shelf.layout()
