"""User-initiated recording picker and always-visible Stop control."""
from ctypes import wintypes as w
from io import BytesIO
import multiprocessing as mp
import os
from pathlib import Path
from tempfile import mkstemp
import time
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from . import dialog_chrome as theme, platform as win
from .capture_notifications import notify_recording_saved
from .capture_paths import media_folder
from .record_preview import BYTE_LIMIT, fit_size, mode_icon, preview_child, preview_frame
from .record_windows import Windows, Source, overlaps
from .record_worker import run

MODES = (('Full display', 'display'), ('Screen area', 'region'), ('App window', 'window'))
VIEW_BG = '#263330'


def begin_recording(app):
    """Open a picker, not a recording. Returns an App-managed recorder handle."""
    return Recorder(app)


def indicator_positions(monitors, source, width, height):
    """Find a visible position outside the video first, including other displays."""
    left, top, right, bottom = source.bounds
    cx, cy = (left+right)//2, (top+bottom)//2
    monitors = sorted(monitors, key=lambda m: not (m[0][0] <= cx < m[0][2] and m[0][1] <= cy < m[0][3]))
    result = []
    for _, (mx, my, mr, mb), _ in monitors:
        if mr-mx < width+16 or mb-my < height+16:
            continue
        choices = [
            ((mx+mr-width)//2, my+8), (mr-width-8, my+8), (mx+8, my+8),
            (mx+8, mb-height-8), (mr-width-8, mb-height-8),
            ((mx+mr-width)//2, mb-height-8),
        ]
        for x, y in choices:
            box = x, y, x+width, y+height
            if box not in result:
                result.append(box)
    return sorted(result, key=lambda b: overlaps(b, source.bounds))


class Recorder:
    def __init__(self, app):
        self.app, self.root = app, app.root
        self.closed = False
        self.active = False
        self.recording = False
        self.quiet = False
        self.dialog = self.indicator = self.process = self.pipe = self.temp = None
        self.stop_at = None
        self.region = None
        self.region_picker = None
        self.handle = None
        self.source = None
        self.windows = []
        self.mode = 0
        self.preview_job = self.preview_image = self.preview_photo = None
        self.preview_pipe = self.preview_process = None
        self.preview_status = ''
        self.preview_icon = {}
        if not win.WINDOWS:
            self.closed = True
            app.info('Screen recording', 'Screen recording is available on Windows.')
            return
        try:
            self.api = Windows()
            self.monitors = self.api.monitors()
            if not self.monitors:
                raise OSError('Windows did not return any available screens.')
            self.show_picker()
        except (OSError, tk.TclError, AttributeError) as exc:
            self.close()
            app.info('Screen recording', str(exc))

    def show_picker(self):
        d = self.dialog = self.app.panel('Screen recording', w=670, h=495)
        d.protocol('WM_DELETE_WINDOW', self.close)
        d.bind('<Destroy>', self._dialog_destroyed, add=True)
        pad = theme.scale_px(d)
        self.pad = pad
        body = ttk.Frame(d, padding=(pad(19), pad(10), pad(19), pad(13)))
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(4, weight=1, minsize=pad(96))
        heading = ttk.Frame(body)
        heading.grid(sticky='ew')
        ttk.Label(heading, text='Choose what to record', style='OrbitHeading.TLabel').pack(side='left')
        ttk.Label(heading, text='VIDEO ONLY', style='OrbitMuted.TLabel').pack(side='right')
        ttk.Label(body, text='See your selection before you start. Video saves to Videos.',
                  style='OrbitMuted.TLabel').grid(row=1, sticky='w', pady=(pad(2), pad(12)))

        tabs = ttk.Frame(body)
        tabs.grid(row=2, sticky='ew', pady=(0, pad(9)))
        self.mode_buttons = []
        self.mode_images = []
        for index, (label, kind) in enumerate(MODES):
            tabs.columnconfigure(index, weight=1, uniform='record-mode')
            images = [ImageTk.PhotoImage(mode_icon(kind, pad(20), color), master=d)
                      for color in (theme.INK, '#FFFFFF')]
            self.mode_images.append(images)
            tab = ttk.Button(tabs, text='  '+label, image=images[0], compound='left',
                             command=lambda i=index: self.set_mode(i, preview=True))
            tab.grid(row=0, column=index, sticky='ew', padx=(0 if index == 0 else pad(3), 0 if index == 2 else pad(3)))
            self.mode_buttons.append(tab)

        self.details = ttk.Frame(body)
        self.details.grid(row=3, sticky='ew', pady=(0, pad(9)))
        self.preview_canvas = tk.Canvas(body, background=VIEW_BG, height=pad(232), width=pad(570),
                                        borderwidth=0, highlightbackground='#455450', highlightthickness=1,
                                        takefocus=False)
        self.preview_canvas.grid(row=4, sticky='nsew')
        self.preview_canvas.bind('<Configure>', self.render_preview, add=True)

        below = ttk.Frame(body)
        below.grid(row=5, sticky='ew', pady=(pad(7), pad(5)))
        below.columnconfigure(1, weight=1)
        self.size_text = tk.StringVar(d, value='No source selected')
        ttk.Label(below, textvariable=self.size_text, font=(self.app.ui_font, 9, 'bold')).grid(row=0, column=0, sticky='w')
        self.refresh_button = ttk.Button(below, text='Refresh preview', command=self.refresh_preview)
        self.refresh_button.grid(row=0, column=2, sticky='e')
        self.message = ttk.Label(body, style='OrbitMuted.TLabel', wraplength=pad(585))
        self.message.grid(row=6, sticky='ew', pady=(0, pad(8)))

        actions = ttk.Frame(body)
        actions.grid(row=7, sticky='ew')
        ttk.Label(actions, text='Preview frames stay in memory.', style='OrbitMuted.TLabel').pack(side='left')
        ttk.Button(actions, text='Cancel', command=self.close).pack(side='right', padx=(pad(6), 0))
        self.start_button = ttk.Button(actions, text='Start recording', style='OrbitPrimary.TButton', command=self.start)
        self.start_button.pack(side='right')
        self.set_mode(0)
        # Opening Screen recording is an explicit preview gesture. Wait for
        # the capture palette to disappear, then take one local display frame.
        self.preview_job = self.root.after(95, self.refresh_preview)

    def _dialog_destroyed(self, event):
        if event.widget is self.dialog:
            self.dialog = None
            self.clear_preview()
            if not self.active and self.region_picker is None:
                self.closed = True

    def set_mode(self, mode, *, preview=False):
        if mode not in range(len(MODES)) or self.closed or self.active:
            return
        self.clear_preview()
        self.mode = mode
        for index, tab in enumerate(self.mode_buttons):
            tab.configure(style='OrbitPrimary.TButton' if index == mode else 'TButton',
                          image=self.mode_images[index][index == mode])
        self.changed()
        if preview and self.selected():
            self.refresh_preview()

    def refresh_windows(self):
        self.clear_preview()
        self.windows = self.api.windows()
        labels = [f'{index+1}. {" ".join(item.title.split())[:64]}' for index, item in enumerate(self.windows)]
        self.selection.configure(values=tuple(labels))
        self.selection.set('')
        self.update_selection()
        self.selection.focus_set()

    def changed(self, _event=None):
        for child in self.details.winfo_children():
            child.destroy()
        self.selection = None
        if self.mode == 0:
            labels = []
            for n, (bounds, _, primary) in enumerate(self.monitors, 1):
                x,y,r,b = bounds
                labels.append(f'Display {n}  ·  {r-x:,} × {b-y:,}' + ('  ·  Primary' if primary else ''))
            self.selection = ttk.Combobox(self.details, values=labels, state='readonly')
            self.selection.pack(fill='x')
            self.selection.current(0)
            self.selection.bind('<<ComboboxSelected>>', self.source_changed)
        elif self.mode == 1:
            ttk.Button(self.details, text='Change area' if self.region else 'Select area',
                       command=self.select_region).pack(side='left')
            if self.region:
                ttk.Button(self.details, text='Clear selection', command=self.clear_region).pack(side='left', padx=(7, 0))
        else:
            self.selection = ttk.Combobox(self.details, state='readonly')
            self.selection.pack(side='left', fill='x', expand=True)
            self.selection.bind('<<ComboboxSelected>>', self.source_changed)
            ttk.Button(self.details, text='Refresh windows', command=self.refresh_windows).pack(side='right', padx=(8, 0))
            self.refresh_windows()
        self.update_selection()

    def source_changed(self, _event=None):
        self.clear_preview()
        self.update_selection()
        if self.selected():
            self.refresh_preview()

    def clear_region(self):
        self.clear_preview()
        self.region = None
        self.changed()

    def select_region(self):
        if self.region_picker is not None:
            return
        from .record_region import RecordRegion
        self.clear_preview()
        self.dialog.withdraw()
        self.region_picker = True
        def picked(bounds, pixels):
            picker, self.region_picker = self.region_picker, None
            if not self.closed and self.dialog:
                if bounds:
                    self.region = bounds
                    self.preview_image = pixels
                self.dialog.deiconify()
                self.dialog.lift()
                self.changed()
                if picker and getattr(picker, 'error', None):
                    self.message.configure(text=str(picker.error))
        def launch():
            if self.closed:
                return
            try:
                result = RecordRegion(self.app, picked)
                if self.region_picker is True:
                    self.region_picker = result
            except (OSError, tk.TclError, RuntimeError) as exc:
                picked(None, None)
                if self.dialog:
                    self.message.configure(text=str(exc))
        self.root.after(105, launch)

    def selected(self):
        if self.mode == 1:
            return Source('region', 'Screen area', self.region) if self.region else None
        index = self.selection.current() if self.selection else -1
        if self.mode == 0 and 0 <= index < len(self.monitors):
            b, _, _ = self.monitors[index]
            return Source('monitor', f'Display {index+1}', b)
        if self.mode == 2 and 0 <= index < len(self.windows):
            selected = self.windows[index]
            b = self.api.bounds(selected.hwnd)
            if b and self.api.owner(selected.hwnd) == (selected.pid, selected.tid) and self.api.is_capturable(selected.hwnd):
                return Source('window', selected.title, b, selected.hwnd, selected.pid, selected.tid)
        return None

    def update_selection(self):
        source = self.selected()
        if source:
            width, height = source.size
            name = ' '.join(source.title.split())
            self.size_text.set(f'{name[:40]}   •   {width:,} × {height:,} px')
            messages = {
                'monitor': 'Records everything visible on this display.',
                'region': 'Only the outlined area will be recorded.',
                'window': 'Records only this window. Some apps do not allow capture.',
            }
            self.message.configure(text=messages[source.kind])
        else:
            self.size_text.set('No source selected')
            if self.mode == 1:
                self.message.configure(text='Select an area, then drag over the part of the screen to record.')
            else:
                self.message.configure(text='Choose an open app window, or click Refresh windows.'
                                            if self.windows else 'Open the app you want to record, then click Refresh windows.')
        enabled = 'normal' if source else 'disabled'
        self.start_button.configure(state=enabled)
        self.refresh_button.configure(state=enabled)
        self.render_preview()

    def render_preview(self, _event=None):
        if not self.dialog or not hasattr(self, 'preview_canvas'):
            return
        c = self.preview_canvas
        c.delete('all')
        width = max(c.winfo_width(), 1)
        height = max(c.winfo_height(), 1)
        if min(width, height) < 40:
            return
        midx, midy = width//2, height//2
        if self.preview_image is not None:
            resize = fit_size(self.preview_image.size, (width-8, height-8))
            bitmap = self.preview_image if self.preview_image.size == resize else self.preview_image.resize(resize, Image.Resampling.LANCZOS)
            self.preview_photo = ImageTk.PhotoImage(bitmap, master=c)
            c.create_image(midx, midy, image=self.preview_photo)
            text = 'PREVIEW  •  NOT RECORDING'
            font = (self.app.ui_font, -self.pad(9), 'bold')
            y = 13
        else:
            self.preview_photo = None
            if not self.preview_icon:
                self.preview_icon = {}
            kind = MODES[self.mode][1]
            if kind not in self.preview_icon:
                icon = mode_icon(kind, self.pad(50), '#B2C5BB')
                self.preview_icon[kind] = ImageTk.PhotoImage(icon, master=c)
            c.create_image(midx, midy-self.pad(20), image=self.preview_icon[kind])
            text = self.preview_status or ('Select an area to see its preview' if self.mode == 1 else
                                            'Select an app to see its preview' if self.mode == 2 else
                                            'Display preview')
            font = (self.app.ui_font, -self.pad(13), 'bold')
            y = midy+self.pad(21)
        if width >= 210:
            item = c.create_text(midx, y, text=text, fill='#EEF4F0', font=font,
                                 width=max(100, width-self.pad(32)))
            left, top, right, bottom = c.bbox(item)
            plate = c.create_rectangle(left-self.pad(6), top-self.pad(3), right+self.pad(6), bottom+self.pad(3),
                                       fill='#22332C', outline='')
            c.tag_lower(plate, item)

    def clear_preview(self):
        if self.preview_job is not None:
            self.root.after_cancel(self.preview_job)
            self.preview_job = None
        if self.preview_pipe is not None:
            self.preview_pipe.close()
            self.preview_pipe = None
        if self.preview_process is not None:
            p, self.preview_process = self.preview_process, None
            if p.pid is not None:
                if p.is_alive():
                    p.terminate()
                    p.join(.05)
                if not p.is_alive():
                    p.close()
        self.preview_image = self.preview_photo = None
        self.preview_status = ''

    def refresh_preview(self):
        self.clear_preview()
        if self.closed or self.active or not self.dialog:
            return
        source = self.selected()
        if not source:
            self.update_selection()
            return
        self.preview_status = 'Loading preview…'
        self.render_preview()
        if source.kind != 'window':
            # Hide all picker chrome before sampling desktop pixels. This is
            # one short local snapshot; the recording worker is never started.
            self.dialog.withdraw()
            self.preview_job = self.root.after(115, self._desktop_preview, source)
            return
        self._window_preview(source)

    def _desktop_preview(self, source):
        self.preview_job = None
        if self.closed or not self.dialog or self.active:
            return
        try:
            self.preview_image = preview_frame(source, os.getpid())
            self.preview_status = ''
        except (OSError, RuntimeError, ValueError, MemoryError):
            self.preview_status = 'Preview unavailable'
        self.dialog.deiconify()
        self.render_preview()

    def _window_preview(self, source):
        self.preview_job = None
        ctx = mp.get_context('spawn')
        self.preview_pipe, child = ctx.Pipe(duplex=False)
        p = self.preview_process = ctx.Process(target=preview_child, args=(child, source, os.getpid()),
                                               name='FilesOrbit Preview', daemon=True)
        self.preview_deadline = time.monotonic()+18
        try:
            p.start()
        except (OSError, RuntimeError):
            self.clear_preview()
            self.preview_status = 'Window preview unavailable'
            self.render_preview()
            return
        finally:
            child.close()
        self.preview_job = self.root.after(120, self._poll_preview)

    def _poll_preview(self):
        self.preview_job = None
        if self.closed or not self.dialog or self.active or not self.preview_pipe:
            return
        result = None
        try:
            exited = not self.preview_process.is_alive()
            if self.preview_pipe.poll():
                result = self.preview_pipe.recv()
            elif exited or time.monotonic() > self.preview_deadline:
                result = False, ''
        except (OSError, EOFError):
            result = False, ''
        if result is None:
            self.preview_job = self.root.after(120, self._poll_preview)
            return
        self.clear_preview()
        ok, data = result
        if ok and isinstance(data, bytes) and len(data) <= BYTE_LIMIT:
            try:
                with Image.open(BytesIO(data)) as im:
                    im.load()
                    self.preview_image = im.convert('RGB')
            except (OSError, ValueError, MemoryError):
                pass
        if self.preview_image is None:
            self.preview_status = 'Window preview unavailable'
            self.message.configure(text='No preview was returned. FilesOrbit will not substitute a display preview.')
        self.render_preview()

    def start(self):
        if self.active or self.closed:
            return
        source = self.selected()
        if not source:
            return
        self.clear_preview()
        try:
            folder = media_folder('videos')
            folder.mkdir(parents=True, exist_ok=True)
            fd, temp = mkstemp(prefix='.file-orbit-recording-', suffix='.part', dir=folder)
            os.close(fd)
            self.temp = Path(temp)
            self.source = source
            self.active = True
            self.dialog.withdraw()
            self.root.after(220, self.start_worker)
        except (OSError, tk.TclError) as exc:
            self.app.info('Screen recording', str(exc), self.dialog)

    def show_indicator(self):
        d = self.indicator = tk.Toplevel(self.root, bg='#2B3030', borderwidth=1, relief='solid')
        d.withdraw()
        d.overrideredirect(True)
        d.attributes('-topmost', True)
        d.attributes('-alpha', .98)
        d.protocol('WM_DELETE_WINDOW', self.stop)
        d.bind('<Escape>', lambda _event: self.stop())
        d.bind('<Destroy>', self._indicator_destroyed, add=True)
        dot = tk.Label(d, bg='#2B3030', fg='#FF8077', text='●', font=(self.app.ui_font, 11, 'bold'))
        dot.pack(side='left', padx=(11, 6))
        self.timer = tk.Label(d, bg='#2B3030', fg='#FFFFFF', text='Starting…', font=(self.app.ui_font, 10, 'bold'))
        self.timer.pack(side='left', padx=(0, 8))
        self.stop_button = ttk.Button(d, text='Stop', command=self.stop)
        self.stop_button.pack(side='right', padx=(5, 6), pady=4)
        d.update_idletasks()
        width, height = max(d.winfo_reqwidth(), 228), max(d.winfo_reqheight(), 42)
        choices = indicator_positions(self.api.monitors(), self.source, width, height)
        if not choices:
            raise OSError('No visible location is available for the Stop control.')
        get_ancestor = self.api.u('GetAncestor', w.HWND, w.HWND, w.UINT)
        self.handle = get_ancestor(d.winfo_id(), 2) or d.winfo_id()
        x, y, _, _ = choices[0]
        # Prepare at the final coordinates before capture, then map and verify again.
        win.place(d, width, height, x, y)
        d.deiconify()
        win.place(d, width, height, x, y)
        d.lift()
        d.update_idletasks()
        if not self.api.check_indicator(self.handle, self.source):
            if self.source.kind == 'window' or not self.api.exclude(self.handle) or not self.api.check_indicator(self.handle, self.source):
                raise OSError('Windows cannot keep the visible Stop control out of this video. '
                              'Select a smaller area or an individual window instead.')
        d.attributes('-topmost', True)

    def _indicator_destroyed(self, event):
        if event.widget is self.indicator and self.active:
            self.stop()

    def start_worker(self):
        if self.closed or not self.active:
            return
        if self.stop_at is not None:
            self.finish(('cancelled',))
            return
        try:
            self.show_indicator()
            ctx = mp.get_context('spawn')
            self.pipe, child = ctx.Pipe()
            self.process = ctx.Process(target=run, args=(child, self.source, self.handle, os.getpid(), str(self.temp)),
                                       name='FilesOrbit Recording', daemon=True)
            try:
                self.process.start()
            finally:
                child.close()
            self.pipe.send('start')
            self.begun = time.monotonic()
            if self.dialog:
                self.dialog.destroy()
            self.poll()
        except (OSError, tk.TclError, RuntimeError) as exc:
            self.finish(('error', str(exc)))

    def show(self):
        d = self.indicator or self.dialog
        if d and d.winfo_exists() and self.region_picker is None:
            d.lift()

    def poll(self):
        if not self.active or not self.process:
            return
        try:
            process_alive = self.process.is_alive()
            while self.pipe.poll():
                result = self.pipe.recv()
                if result[0] != 'ready':
                    self.finish(result)
                    return
                self.recording = True
                self.begun = time.monotonic()
        except (EOFError, OSError):
            self.finish(('error', 'The recording process closed unexpectedly.'))
            return
        if not process_alive:
            self.finish(('error', 'Windows ended the recording process unexpectedly.'))
            return
        if self.stop_at is not None:
            if time.monotonic()-self.stop_at > 8:
                self.finish(('error', 'The selected app did not finish capture. No incomplete video was published.'))
                return
        elif not self.api.check_indicator(self.handle, self.source):
            self.stop()
        elif self.recording and self.timer.winfo_exists():
            secs = int(time.monotonic()-self.begun)
            self.timer.configure(text=f'Recording  {secs//60:02}:{secs%60:02}')
        self.root.after(150, self.poll)

    def stop(self):
        if not self.active or self.stop_at is not None:
            return
        self.stop_at = time.monotonic()
        try:
            if self.indicator and self.timer.winfo_exists():
                self.timer.configure(text='Saving…')
                self.stop_button.configure(state='disabled')
        except tk.TclError:
            pass
        if self.pipe:
            try:
                self.pipe.send('stop')
            except (EOFError, OSError):
                pass

    def close(self):
        if self.closed:
            return
        if self.active:
            self.quiet = True
            self.stop()
        else:
            self.closed = True
            self.clear_preview()
            if self.region_picker and hasattr(self.region_picker, 'close'):
                self.region_picker.close()
            self.region_picker = None
            if self.dialog:
                self.dialog.destroy()

    def finish(self, result):
        self.active = False
        self.recording = False
        self.closed = True
        if self.pipe:
            self.pipe.close()
            self.pipe = None
        if self.process is not None and self.process.pid is not None:
            self.process.join(.1)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join(.3)
            if not self.process.is_alive():
                self.process.close()
        self.process = None
        if self.temp:
            try:
                self.temp.unlink(missing_ok=True)
            except OSError:
                pass
        for d in (self.indicator, self.dialog):
            if d and d.winfo_exists():
                d.destroy()
        self.indicator = self.dialog = None
        if result[0] == 'saved' and not self.quiet:
            self.saved(Path(result[1]), result[3])
        elif result[0] == 'error' and not self.quiet:
            self.app.info('Screen recording', result[1])

    def saved(self, dest, notice):
        # finish() gets here only after the worker atomically publishes the
        # completed video and the recording controls have been removed.
        notify_recording_saved(self.app, dest)
        d = self.app.panel('Recording saved', w=435, h=240)
        px = theme.scale_px(d)
        body = ttk.Frame(d, padding=(px(18), px(10), px(18), px(14)))
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='Saved to Videos', style='OrbitHeading.TLabel').pack(anchor='w')
        ttk.Label(body, text=dest.name, wraplength=px(370),
                  style='OrbitMuted.TLabel').pack(anchor='w', pady=(px(4), px(8)))
        field = ttk.Entry(body)
        field.insert(0, str(dest))
        field.state(('readonly',))
        field.pack(fill='x')
        status = ttk.Label(body, text=notice or '', style='OrbitMuted.TLabel', wraplength=px(370))
        status.pack(anchor='w', pady=(px(6), px(3)))
        buttons = ttk.Frame(body)
        buttons.pack(side='bottom', fill='x')
        ttk.Button(buttons, text='Done', command=d.destroy, width=0).pack(side='right')

        def copy_path():
            try:
                d.clipboard_clear()
                d.clipboard_append(str(dest))
                status.configure(text='Full path copied.')
            except tk.TclError:
                status.configure(text='Could not copy the path. You can select it above.')

        def show_folder():
            try:
                os.startfile(dest.parent)
            except (OSError, AttributeError) as exc:
                self.app.info('Screen recording', str(exc), d)

        ttk.Button(buttons, text='Copy path', command=copy_path, width=0).pack(side='right', padx=px(6))
        ttk.Button(buttons, text='Open folder', style='OrbitPrimary.TButton',
                   command=show_folder, width=0).pack(side='right')
