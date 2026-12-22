"""The three explicitly user-triggered FilesOrbit capture tools."""
import tkinter as tk
from tkinter import ttk

from . import dialog_chrome as chrome, platform
from .capture_ring import CaptureRing
from .hotkeys import CAPTURE_KEYS, normalize_capture_key


def shortcut_text(config):
    return normalize_capture_key(config.get('capture_key'))


def _exists(w):
    try:
        return bool(w and w.winfo_exists())
    except tk.TclError:
        return False


def _enter_button(button):
    def invoke(_):
        button.invoke()
        return 'break'
    button.bind('<Return>',invoke)


class CaptureTools:
    def __init__(self,app):
        self.app=app
        self.dialog=None
        self.settings=None
        self.shot=None
        self.recorder=None

    def _raise(self,d):
        if _exists(d):
            d.deiconify()
            d.lift()
            first=getattr(d,'_first_action',None)
            if _exists(first):
                first.focus_set()
            else:
                d.focus_set()
            return True
        return False

    def open(self):
        if self.app.closing or getattr(self.app,'capture_exiting',False):
            return
        feedback=getattr(self.app,'feedback',None)
        if not self.recorder and not self.shot and not _exists(self.settings) and not self.dialog:
            if feedback and feedback.before_use(self._open):
                return
        self._open()

    def _open(self):
        if self.recorder and getattr(self.recorder,'active',False):
            self.recorder.show()
            return
        if self.recorder and not getattr(self.recorder,'closed',True):
            # Don't open another picker on top of the current target selection.
            self.recorder.show()
            return
        if self._raise(self.settings):
            return
        if self.dialog and not self.dialog.closed:
            self.close_ring()
            return
        if self.shot:
            self.shot.close()
            self.shot=None
        if self.app.context:
            self.app.context.close()
        actions=(self.take_screenshot,self.record_screen,self.open_settings)
        self.dialog=CaptureRing(self.app,platform.cursor(),
                                tuple(lambda a=a:self._choose(a) for a in actions),
                                self.close_ring)

    def close_ring(self):
        ring,self.dialog=self.dialog,None
        if ring:
            ring.close()

    def _choose(self,action):
        # Tear down the native layer and dimmer before capturing any content.
        self.close_ring()
        if not self.app.closing and not getattr(self.app,'capture_exiting',False):
            self.app.root.after_idle(action)

    def take_screenshot(self):
        if self.app.closing or getattr(self.app,'capture_exiting',False):
            return
        from .screen_shot import begin_screenshot
        self.shot=begin_screenshot(self.app)

    def record_screen(self):
        if self.app.closing or getattr(self.app,'capture_exiting',False):
            return
        from .screen_record import begin_recording
        self.recorder=begin_recording(self.app)

    def open_settings(self):
        if self._raise(self.settings):
            return
        app=self.app
        self.settings=d=app.panel('Capture settings',455,375,point=platform.cursor())
        pad=chrome.scale_px(d)
        body=ttk.Frame(d,padding=(pad(18),pad(10),pad(18),pad(13)))
        body.pack(fill='both',expand=True)
        ttk.Label(body,text='Capture settings',style='OrbitHeading.TLabel').pack(anchor='w')
        ttk.Label(body,text='Pick a function key to open the capture wheel. FilesOrbit reserves it while running.',
                  style='OrbitMuted.TLabel',wraplength=pad(386)).pack(anchor='w',pady=(pad(5),pad(15)))
        row=ttk.Frame(body)
        row.pack(fill='x',pady=(0,pad(11)))
        ttk.Label(row,text='Shortcut').pack(side='left')
        selected=tk.StringVar(d,shortcut_text(app.conf))
        combo=ttk.Combobox(row,textvariable=selected,values=CAPTURE_KEYS,state='readonly',width=7)
        combo.pack(side='left',padx=(pad(20),0))
        d._first_action=combo
        startup=None
        if platform.PACKAGED:
            ttk.Button(body,text='Open Windows Startup settings',
                       command=platform.open_startup_settings).pack(anchor='w',pady=(0,pad(10)))
        elif app.launcher and platform.WINDOWS:
            try:
                before=platform.startup()
            except OSError:
                before=False
            startup=tk.BooleanVar(d,before)
            ttk.Checkbutton(body,text='Run FilesOrbit at sign-in',variable=startup).pack(anchor='w',pady=(0,pad(10)))
        ttk.Label(body,text='Screenshots save to Pictures. Recordings save to Videos.',
                  wraplength=pad(390),style='OrbitMuted.TLabel').pack(anchor='w',pady=(pad(5),pad(9)))
        status=ttk.Label(body,text='',wraplength=pad(390),style='OrbitMuted.TLabel')
        status.pack(anchor='w',fill='x')
        def save():
            if (selected.get()!=shortcut_text(app.conf) or
                    (platform.WINDOWS and not app.capture_key_active)):
                ok,note=app.set_capture_shortcut(selected.get())
                if not ok:
                    status.configure(text=note)
                    return
            if startup is not None:
                try:
                    if bool(startup.get())!=platform.startup():
                        platform.startup(app.launcher,bool(startup.get()))
                except (OSError,ValueError):
                    status.configure(text='Shortcut saved. The Windows sign-in setting could not be changed.')
                    return
            d.destroy()
        save_button=ttk.Button(body,text='Save settings',style='OrbitPrimary.TButton',command=save)
        _enter_button(save_button)
        save_button.pack(anchor='e',pady=(pad(12),0))

    def before_exit(self):
        self.close_ring()
        if _exists(self.settings):
            self.settings.destroy()
        self.settings=None
        if self.shot:
            self.shot.close()
            self.shot=None
        if self.recorder:
            if not getattr(self.recorder,'closed',False):
                self.recorder.close()
            return not getattr(self.recorder,'active',False)
        return True
