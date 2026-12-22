"""FileOrbit desktop entry point and real offline workflow UI."""
from collections import deque
import io
import json
import multiprocessing as mp
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import sys
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import uuid

from PIL import Image, ImageTk
from . import core as c
from . import jobs
from .preview_worker import PreviewLane
from . import platform as win
from .selection import capabilities, decode_overlay_request, TARGETS
from .video_formats import VIDEO_EXTS
from .video_progress import EVENT as VIDEO_PROGRESS_EVENT
from .video_toast import Shelf as VideoShelf, Row as VideoProgressRow
from .context_view import ContextView
from . import dialog_chrome, export_result
from .capture_palette import CaptureTools, shortcut_text
from .feedback_panel import Feedback
from .hotkeys import (HotkeyWindow, CONTROL_ALT, CAPTURE_MODIFIERS, SELECTION_SLOTS,
                      CAPTURE_SLOTS, DEFAULT_CAPTURE_KEY, capture_key_code,
                      normalize_capture_key, key_code)
from .winlayer import system_visuals

PRODUCT=json.loads((Path(__file__).resolve().parent.parent/'product.json').read_text(encoding='utf-8'))
NAME=PRODUCT['name']
VERSION=PRODUCT['version']
FILTERS=[('Supported images and PDFs','*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.avif *.ico *.pdf'),('Videos',' '.join('*.'+ext for ext in sorted(VIDEO_EXTS))),('All files','*')]
ACCENT='#3264E8'

def tk_image(data):
    with Image.open(io.BytesIO(data)) as image:
        return ImageTk.PhotoImage(image.copy())

class App:
    def __init__(self, root):
        self.root=root
        self.root.withdraw()
        self.modern_panels=not (win.WINDOWS and system_visuals()[1])
        self.ui_font=dialog_chrome.style(root) if self.modern_panels else 'Segoe UI'
        root.title(NAME)
        root.protocol('WM_DELETE_WINDOW',root.withdraw)
        self.conf=self.load_settings()
        self.tray=None
        self.context=None
        self.browsing=False
        self.active={}
        self.queue=deque()
        self.requests=deque()
        self.events=SimpleQueue()
        self.spool=win.spool() if win.WINDOWS else None
        self.preview_lane=PreviewLane() if win.WINDOWS else None
        self.inbox=None
        self.inbox_ready=True
        self.next_spool_check=0.
        self.tick_id=None
        self.in_tick=False
        self.fast_tick=False
        self.closing=False
        self.capture_exiting=False
        self.capture_retry=None
        self.hotkey_host=None
        self.capture_key_active=False
        self.hotkey=False
        self.capture=CaptureTools(self)
        self.feedback=Feedback(self,PRODUCT)
        app_dir=Path(__file__).resolve().parent.parent
        installed=app_dir.parent.name=='versions' and (app_dir/'runtime'/'FileOrbitRuntime.exe').is_file()
        self.launcher=str(app_dir.parents[1]/'FileOrbit.exe') if installed else None
        self.engine=app_dir/'ocr'/'tesseract.exe' if installed else Path(os.getenv('FILEORBIT_TEST_OCR','/nonexistent'))
        if win.WINDOWS:
            self.start_tray()
            try:
                self.hotkey_host=HotkeyWindow(root)
            except OSError:
                # The tray is still a way to reach all actions when Windows
                # has unavailable global keyboard registration.
                self.hotkey_host=None
            self.bind_hotkey()
            self.capture_key_active=self.bind_capture_shortcut()
            self.root.after_idle(self.start_inbox)
        self.tick_id=self.root.after(0,self.tick)

    def load_settings(self):
        default={'version':1,'list':False,'motion':True,'ocr':'eng','hotkey':'Space','capture_key':DEFAULT_CAPTURE_KEY,'theme':'Light'}
        try:
            payload=json.loads((win.BASE/'settings.json').read_text(encoding='utf-8'))
            if payload.get('version')==1:
                default.update({k:v for k,v in payload.items() if k in default and type(v)==type(default[k])})
        except (OSError,ValueError,AttributeError):
            pass
        default['capture_key']=normalize_capture_key(default['capture_key'])
        return default

    def save_settings(self):
        win.BASE.mkdir(parents=True,exist_ok=True)
        p=win.BASE/'settings.json'
        tmp=p.with_name('settings-'+uuid.uuid4().hex+'.tmp')
        try:
            tmp.write_text(json.dumps(self.conf),encoding='utf-8')
            os.replace(tmp,p)
        finally:
            tmp.unlink(missing_ok=True)

    def start_tray(self):
        import pystray
        with Image.open(Path(__file__).resolve().parent.parent/'Brand'/'FileOrbit-64.png') as icon:
            im=icon.convert('RGBA')
        def item(label, fn, default=False):
            def execute(icon,item):
                self.events.put(fn)
                self.wake_from_thread(False)
            return pystray.MenuItem(label,execute,default=default)
        self.tray=pystray.Icon(NAME,im,NAME,pystray.Menu(
            item('Open files',self.browse,True),item('Capture tools',self.capture.open),item('Active jobs',self.active_jobs),
            item('Help',self.help),item('Exit',self.exit)))
        self.tray.run_detached()

    def bind_hotkey(self):
        host=self.hotkey_host
        result=bool(host and host.bind(SELECTION_SLOTS,CONTROL_ALT,
                                      key_code(self.conf['hotkey']) or 32,self.open_keyboard_selection))
        self.hotkey=bool(host and SELECTION_SLOTS in host.bindings.active)
        return result

    def open_keyboard_selection(self):
        if self.closing or self.capture_exiting or self.browsing:
            return
        paths=win.same_explorer_selection()
        self.open_context(paths,win.cursor()) if paths else self.browse()

    def bind_capture_shortcut(self,value=None,*,commit=None):
        host=self.hotkey_host
        code=capture_key_code(value if value is not None else self.conf['capture_key'])
        if not host or code is None:
            return False
        return host.bind(CAPTURE_SLOTS,CAPTURE_MODIFIERS,code,self.capture.open,commit=commit)

    def set_capture_shortcut(self,value):
        if capture_key_code(value) is None:
            return False,'Choose an available function key.'
        old=self.conf['capture_key']
        def persist():
            self.conf['capture_key']=normalize_capture_key(value)
            try:
                self.save_settings()
            except OSError:
                self.conf['capture_key']=old
                raise
        try:
            if win.WINDOWS:
                if not self.bind_capture_shortcut(value,commit=persist):
                    return False,'That key is already in use or unavailable. Choose another.'
                self.capture_key_active=True
            else:
                persist()
        except OSError:
            return False,'The shortcut setting could not be saved.'
        return True,''

    def start_inbox(self):
        if self.closing:
            return
        try:
            self.inbox=win.ResidentWake(self.wake_from_thread)
        except (OSError,RuntimeError):
            # Old bridge versions, manual IPC requests and a refused event all
            # still work through the low-frequency recovery check.
            self.inbox=None

    def wake_from_thread(self,inbox=True):
        if self.closing:
            return False
        try:
            self.root.after(0,self.expedite,inbox)
            return True
        except (RuntimeError,tk.TclError):
            return False

    def expedite(self,inbox=False):
        if self.closing:
            return
        if inbox:
            self.inbox_ready=True
        if self.in_tick:
            self.fast_tick=True
            return
        if self.tick_id is not None:
            self.root.after_cancel(self.tick_id)
        self.tick_id=self.root.after(0,self.tick)

    def tick(self):
        self.tick_id=None
        if self.closing:
            return
        self.in_tick=True
        self.fast_tick=False
        try:
            self.work_tick()
        finally:
            self.in_tick=False
            if not self.closing:
                # Decoder/jobs active: responsive completion. Sign-in idle:
                # no idle directory scans beyond the recovery cadence below.
                busy=self.active or self.queue or self.requests or (self.preview_lane and self.preview_lane.busy)
                delay=0 if self.fast_tick else (33 if busy else 125)
                self.tick_id=self.root.after(delay,self.tick)

    def work_tick(self):
        while True:
            try:
                fn=self.events.get_nowait()
            except Empty:
                break
            fn()
            if self.closing:
                return
        now=time.monotonic()
        if self.spool and (self.inbox_ready or now>=self.next_spool_check):
            self.inbox_ready=False
            self.next_spool_check=now+.5
            try:
                files=sorted((p for p in self.spool.glob('*.req') if not p.is_symlink()),key=lambda p:p.stat().st_mtime)[:32]
            except OSError:
                files=[]
            for p in files:
                try:
                    if time.time()-p.stat().st_mtime<120 and p.stat().st_size<=2_000_000:
                        self.requests.append(decode_overlay_request(p.read_bytes()))
                except (OSError,ValueError):
                    pass
                finally:
                    try:
                        p.unlink()
                    except OSError:
                        pass
        if any(req[2]==2 for req in self.requests):
            self.requests=deque(req for req in self.requests if req[2]!=2)
            self.exit(force=True)
            return
        if getattr(self,'capture_exiting',False):
            return
        if self.requests and self.context is None and not self.browsing and not self.feedback.prompt:
            paths,point,flag,bounds=self.requests.popleft()
            if flag==2:
                self.exit(force=True)
                return
            if flag==1:
                self.browse()
            else:
                self.open_context(paths,point,bounds)
        if self.closing:
            return
        if self.preview_lane:
            self.preview_lane.tick()
        for token,(proc,pipe,deadline,callback,dialog,dirs) in list(self.active.items()):
            if token not in self.active:
                continue
            result=None
            try:
                for _ in range(16):
                    if not pipe.poll():
                        break
                    event=pipe.recv()
                    if event[0]==VIDEO_PROGRESS_EVENT:
                        if isinstance(dialog,VideoProgressRow):
                            dialog.update_video(event[1])
                        continue
                    result=event
                    break
            except (EOFError,OSError):
                result=(False,'The worker exited unexpectedly.')
            if result is None and (time.monotonic()>deadline or (not proc.is_alive() and not pipe.poll())):
                result=(False,'The worker stopped or reached its time limit.')
            if result is not None:
                self.retire(token,result)
                callback(*result)
        while self.queue and len(self.active)<2:
            self.start_job(*self.queue.popleft())

    def submit(self,task,args,callback,owner=None,show=False,dirs=()):
        token=uuid.uuid4().hex
        if task=='orbit_preview' and self.preview_lane and not show:
            self.preview_lane.submit(token,args,callback)
            self.expedite()
            return token
        dialog=None
        if show:
            if task=='video_convert':
                if getattr(self,'video_shelf',None) is None:
                    self.video_shelf=VideoShelf(self)
                dialog=self.video_shelf.add(token,Path(args[0]).name)
            else:
                dialog=Progress(self,owner or self.root,token)
        self.queue.append((token,task,args,callback,dialog,dirs))
        self.expedite()
        return token

    def start_job(self,token,task,args,callback,dialog,dirs):
        ctx=mp.get_context('spawn')
        recv,send=ctx.Pipe(duplex=False)
        proc=ctx.Process(target=jobs.worker,args=(send,task,args,f'.fileorbit-{token}-'),daemon=True)
        try:
            proc.start()
        except (OSError,RuntimeError):
            send.close()
            recv.close()
            if isinstance(dialog,VideoProgressRow):
                dialog.finish(False,'Could not start an offline worker.')
            elif dialog:
                dialog.destroy()
            callback(False,'Could not start an offline worker.')
            return
        send.close()
        self.active[token]=(proc,recv,time.monotonic()+(3600 if task in ('zip_folder','video_convert') else (100 if dialog else 45)),callback,dialog,dirs)
        if isinstance(dialog,VideoProgressRow):
            dialog.start()
        elif dialog:
            dialog.label.configure(text='Processing locally…')

    def retire(self,token,result=None):
        proc,pipe,deadline,callback,dialog,dirs=self.active.pop(token)
        proc.join(.08)
        if proc.is_alive():
            proc.terminate()
            proc.join(.5)
        if not proc.is_alive():
            proc.close()
        pipe.close()
        for folder in dirs:
            for p in Path(folder).glob(f'.fileorbit-{token}-*.tmp'):
                try:
                    p.unlink()
                except OSError:
                    pass
        if result is not None and isinstance(dialog,VideoProgressRow):
            dialog.finish(*result)
        elif dialog:
            dialog.destroy()
        return callback

    def cancel(self,token,notify=True):
        if self.preview_lane:
            callback=self.preview_lane.cancel(token)
            if callback is not None:
                if notify:
                    callback(False,'Cancelled.')
                self.expedite()
                return
        if token in self.active:
            callback=self.retire(token)
        else:
            found=next((i for i in self.queue if i[0]==token),None)
            if not found:
                return
            self.queue.remove(found)
            callback,dialog=found[3:5]
            if dialog:
                dialog.destroy()
        if notify:
            callback(False,'Cancelled. Files already finished in a batch are retained.')

    def active_jobs(self):
        self.info(NAME,f'{len(self.active)} running, {len(self.queue)} queued. Use Cancel on a job window to stop it.')

    def help(self):
        self.info(NAME,(f'Windows 11: Show more options → {NAME}.\n'
                        f'Windows 10: {NAME} in the classic menu.\n'
                        f'Capture tools: {shortcut_text(self.conf)} or use the tray menu.\n'
                        'PDF-to-Word layout is approximate. Text reading and captures stay on this device.'))

    def change_shortcut(self):
        old=self.conf['hotkey']
        key=simpledialog.askstring(NAME,'Ctrl+Alt plus Space or one letter/digit:',initialvalue=old,parent=self.root)
        if key is None:
            return
        key=key.strip()
        if key.upper()!='SPACE' and not (len(key)==1 and key.isascii() and key.isalnum()):
            self.info(NAME,'Enter Space or one ASCII letter/digit.')
            return
        self.conf['hotkey']=key
        if win.WINDOWS and not self.bind_hotkey():
            self.conf['hotkey']=old
            self.bind_hotkey()
            self.info(NAME,'That shortcut is already in use.')
            return
        self.save_settings()

    def browse(self):
        if self.browsing or self.feedback.before_use(self._browse):
            return
        self._browse()

    def _browse(self):
        self.browsing=True
        try:
            paths=filedialog.askopenfilenames(parent=self.root,title='Choose files for FilesOrbit',filetypes=FILTERS)
        finally:
            self.browsing=False
        if paths:
            self.open_context(paths,win.cursor())

    def panel(self,title,w=600,h=430,parent=None,point=None):
        d=tk.Toplevel(parent or self.root)
        d.withdraw()
        d.title(title+'  ·  '+NAME)
        a,b,r,t,scale=win.workarea(*(point or win.cursor()),self.root)
        custom=self.modern_panels and win.WINDOWS and dialog_chrome.apply(d,title)
        themed=custom or (self.modern_panels and not win.WINDOWS)
        if themed and not custom:
            dialog_chrome.install_caption(d,title)
        w=min(round(w*scale),r-a-(64 if custom else 24))
        h=min(round((h+(40 if themed else 0))*scale),t-b-(68 if custom else 40))
        x,y=a+(r-a-w)//2,b+(t-b-h)//2
        win.place(d,w,h,x,y)
        d.minsize(min(w,350),min(h,250))
        d.bind('<Escape>',lambda e:dialog_chrome.request_close(d))
        def reveal():
            if d.winfo_exists():
                d.deiconify()
                if win.WINDOWS:
                    # Set exact physical coordinates, including left/top-of-primary monitors.
                    win.place(d,w,h,x,y)
                if custom:
                    d._fileorbit_chrome.refresh()
                if themed:
                    d.focus_set()
        d.after_idle(reveal)
        return d

    def info(self,title,text,owner=None):
        own=owner if owner and owner.winfo_exists() else self.root
        messagebox.showinfo(title,text,parent=own)

    def open_context(self,paths,point,bounds=None):
        def show():
            self._open_context(paths,point,bounds)
        if not self.feedback.before_use(show):
            show()

    def _open_context(self,paths,point,bounds):
        self.capture.close_ring()
        paths=list(map(str,paths))
        acts=capabilities(paths)
        if not acts:
            self.info(NAME,'Choose one local folder or video, or up to 100 supported images and PDFs.')
            return
        if self.context:
            self.context.close()
        self.context=ContextView(self,paths,point,acts,bounds)

    def save_as(self,src,ext,suffix='',parent=None):
        p=Path(src)
        dest=p.parent if os.access(p.parent,os.W_OK) else Path.home()/'Documents'
        proposal=jobs.output_name(dest,p.stem,ext,suffix)
        result=filedialog.asksaveasfilename(parent=parent or self.root,title='Save As',
                    initialdir=str(dest),initialfile=proposal.name,defaultextension='.'+ext,
                    filetypes=[(ext.upper()+' file','*.'+ext)],confirmoverwrite=True)
        if result and Path(result).suffix.lower()!=('.'+ext).lower():
            self.info(NAME,f'Use the .{ext} filename extension.',parent)
            return ''
        return result

    def export(self,task,args,owner=None,dirs=()):
        def done(ok,value):
            if task=='video_convert':
                return  # The shelf owns success, failure and cancellation.
            if not ok:
                self.info(NAME,value,owner)
                return
            export_result.show(self,value,owner)
        if not dirs:
            dirs=tuple({str(Path(x).parent) for x in args if isinstance(x,str) and Path(x).is_absolute()})
        return self.submit(task,args,done,owner,True,dirs)

    def choose(self,action,paths,point=None):
        src=paths[0]
        ext=Path(src).suffix[1:].lower()
        image=c.family(src)=='image'
        if action=='Convert to MP4':
            dst=self.save_as(src,'mp4','-converted' if ext=='mp4' else '')
            if dst:
                self.export('video_convert',(src,dst))
        elif action=='Convert Video':
            VideoFormat(self,src,point)
        elif action=='Text Reader':
            from .text_reader import TextReader
            TextReader(self,src,point)
        elif action=='Compress to ZIP':
            folder=Path(src)
            dst=jobs.output_name(folder.parent,folder.name,'zip')
            self.export('zip_folder',(src,str(dst)))
        elif action in TARGETS:
            dst=self.save_as(src,TARGETS[action])
            if dst:
                self.export('convert',(src,dst))
        elif action in ('To PDF','Duplicate','To Word','Create ZIP','Extract Text','OCR to Text','Remove metadata','Searchable PDF'):
            task,args,ext2,suf={
                'To PDF':('pdf',(paths,),'pdf',''),
                'Duplicate':('duplicate',(src,),ext,'-copy'),
                'To Word':('word',(src,),'docx',''),
                'Create ZIP':('zip',(paths,),'zip',''),
                'Extract Text':('text',(src,),'txt',''),
                'OCR to Text':('ocr',(src,),'txt','-ocr'),
                'Remove metadata':('convert',(src,),ext,'-clean'),
                'Searchable PDF':('searchable',(src,),'pdf','-searchable')
            }[action]
            dst=self.save_as(src,ext2,suf)
            if dst:
                extra=(str(self.engine),self.conf['ocr']) if task in ('word','ocr','searchable') else ()
                self.export(task,(*args,dst,*extra))
        elif action=='Compress' and image:
            Compression(self,src,point)
        elif action in ('Combine to PDF','Merge'):
            Arrange(self,paths,point)
        elif action in ('Crop','Resize','Rotate'):
            EditImage(self,src,action,point)
        elif action=='To Images':
            PdfPanel(self,src,action,point)
        elif action in ('Compress','Split','Organize','Protect','Unlock'):
            PdfPanel(self,src,action,point)
        elif action in ('Convert All','Compress All','Separate PDFs','Resize All','Rotate All','Rename Copies'):
            Batch(self,paths,action,point)

    def exit(self,force=False):
        if self.closing:
            return
        if getattr(self,'capture_exiting',False) and not force:
            return
        if (self.active or self.queue) and not force and not messagebox.askyesno(NAME,'Cancel active work and exit?',parent=self.root):
            return
        capture=getattr(self,'capture',None)
        if capture and not capture.before_exit():
            # The recording may need one final write after Stop. Do not
            # terminate Tk or the tray until the existing file is finalized.
            self.capture_exiting=True
            if self.capture_retry is None:
                def retry():
                    self.capture_retry=None
                    self.exit(force=True)
                self.capture_retry=self.root.after(150,retry)
            return
        if getattr(self,'capture_retry',None) is not None:
            self.root.after_cancel(self.capture_retry)
            self.capture_retry=None
        self.closing=True
        if self.inbox:
            self.inbox.close()
        if self.context:
            self.context.close()
        if self.preview_lane:
            self.preview_lane.close()
        for token in list(self.active):
            self.cancel(token,False)
        if self.tray:
            self.tray.stop()
        if getattr(self,'hotkey_host',None):
            self.hotkey_host.close()
            self.hotkey_host=None
        self.root.destroy()

class Progress:
    def __init__(self,app,owner,token):
        self.w=app.panel('Active job',350,150,owner)
        self.w.protocol('WM_DELETE_WINDOW',lambda:app.cancel(token))
        self.w.bind('<Escape>',lambda e:app.cancel(token))
        content=ttk.Frame(self.w,padding=(18,16))
        content.pack(fill='both',expand=True)
        self.label=ttk.Label(content,text='Queued…',style='OrbitMuted.TLabel')
        self.label.pack(anchor='w',pady=(0,8))
        self.bar=ttk.Progressbar(content,mode='indeterminate',length=200)
        self.bar.pack(fill='x',pady=(0,13))
        self.bar.start(15)
        ttk.Button(content,text='Cancel job',command=lambda:app.cancel(token)).pack(anchor='e')
    def destroy(self):
        if self.w.winfo_exists():
            self.bar.stop()
            self.w.destroy()

class VideoFormat:
    def __init__(self,app,src,point):
        from .video import OUTPUTS
        self.app,self.src=app,src
        self.formats={spec[0]:ext for ext,spec in OUTPUTS.items()}
        self.d=d=app.panel('Convert video',510,285,point=point)
        f=ttk.Frame(d,padding=22)
        f.pack(fill='both',expand=True)
        ttk.Label(f,text='Convert video',style='OrbitHeading.TLabel').pack(anchor='w')
        ttk.Label(f,text=Path(src).name,style='OrbitMuted.TLabel',wraplength=420).pack(anchor='w',pady=(5,14))
        ttk.Label(f,text='Output format').pack(anchor='w')
        self.format=tk.StringVar(master=d,value=next(iter(self.formats)))
        selector=ttk.Combobox(f,state='readonly',values=tuple(self.formats),textvariable=self.format)
        selector.pack(fill='x',pady=(5,10))
        ttk.Label(f,text='Saves the main video and first audio track as a new file. Your original stays unchanged.',
                  style='OrbitMuted.TLabel',wraplength=420).pack(anchor='w')
        ttk.Button(f,text='Save converted video',style='OrbitPrimary.TButton',command=self.export).pack(anchor='e',pady=(12,0))
        selector.focus_set()

    def export(self):
        ext=self.formats[self.format.get()]
        suffix='-converted' if Path(self.src).suffix.lower()=='.'+ext else ''
        out=self.app.save_as(self.src,ext,suffix,self.d)
        if out:
            src=self.src
            self.d.destroy()
            self.app.export('video_convert',(src,out))


class Compression:
    def __init__(self,app,src,point):
        self.app,self.src=app,src
        self.fmt=c.FORMATS[Path(src).suffix[1:].lower()]
        self.d=app.panel('Compress image',720,535,point=point)
        d=self.d
        self.pending=self.token=None
        self.version=0
        self.measured=None
        self.source_size=Path(src).stat().st_size
        self.mode=tk.StringVar(value='Target size')
        self.value=tk.StringVar(value='200')
        self.unit=tk.StringVar(value='KB')
        self.smaller=tk.BooleanVar(value=False)
        footer=ttk.Frame(d,padding=(18,10))
        footer.pack(side='bottom',fill='x')
        self.save=ttk.Button(footer,text='Compress & Save As',command=self.export,state='disabled',
                             **({'style':'OrbitPrimary.TButton'} if app.modern_panels else {}))
        self.save.pack(side='right',padx=4)
        guide=ttk.Frame(d,padding=(20,12))
        guide.pack(fill='both',expand=True)
        ttk.Label(guide,text='Compress image',style='OrbitHeading.TLabel').pack(anchor='w')
        ttk.Label(guide,text=f'{Path(src).name}  ·  {self.source_size:,} bytes',
                  style='OrbitMuted.TLabel').pack(anchor='w',pady=(3,0))
        modes=ttk.Frame(guide)
        modes.pack(fill='x',pady=(12,7))
        for mode in ('Target size','Reduce by %','Quality','Automatic'):
            if mode=='Quality' and self.fmt not in ('JPEG','AVIF','WEBP'):
                continue
            ttk.Radiobutton(modes,text=mode,value=mode,variable=self.mode,command=self.mode_change).pack(side='left',padx=(0,10))
        controls=ttk.Frame(guide)
        controls.pack(fill='x')
        self.entry=ttk.Entry(controls,width=10,textvariable=self.value)
        self.entry.pack(side='left')
        self.units=ttk.Combobox(controls,textvariable=self.unit,values=('KB','MB'),width=5,state='readonly')
        self.units.pack(side='left',padx=6)
        ttk.Checkbutton(controls,text='Allow smaller dimensions',variable=self.smaller).pack(side='left',padx=8)
        chips=ttk.Frame(guide)
        chips.pack(fill='x',pady=(8,10))
        for label,num,unit in [('50 KB',50,'KB'),('100 KB',100,'KB'),('200 KB',200,'KB'),('500 KB',500,'KB'),('1 MB',1,'MB')]:
            ttk.Button(chips,text=label,width=8,command=lambda n=num,u=unit:self.chip(n,u)).pack(side='left',padx=(0,3))
        frames=ttk.Frame(guide)
        frames.pack(fill='both',expand=True)
        self.before=ttk.Label(ttk.Labelframe(frames,text='Before',padding=6),anchor='center')
        self.after=ttk.Label(ttk.Labelframe(frames,text='After',padding=6),anchor='center')
        for i,label in enumerate((self.before,self.after)):
            label.master.grid(row=0,column=i,sticky='nsew',padx=4)
            label.pack(fill='both',expand=True)
            frames.columnconfigure(i,weight=1,uniform='preview')
        frames.rowconfigure(0,weight=1)
        self.status=ttk.Label(guide,text='',wraplength=640,style='OrbitMuted.TLabel')
        self.status.pack(anchor='w',pady=5)
        for v in (self.value,self.unit,self.smaller):
            v.trace_add('write',lambda *_:self.change())
        d.bind('<Escape>',lambda e:self.close())
        d.protocol('WM_DELETE_WINDOW',self.close)
        self.change()

    def chip(self,n,u):
        self.mode.set('Target size')
        self.mode_change()
        self.unit.set(u)
        self.value.set(str(n))

    def mode_change(self):
        m=self.mode.get()
        self.entry.configure(state='disabled' if m=='Automatic' else 'normal')
        self.units.configure(state='readonly' if m=='Target size' else 'disabled')
        self.unit.set({'Target size':'KB','Reduce by %':'%','Quality':'Quality','Automatic':'Auto'}[m])
        if m=='Reduce by %':
            self.value.set('60')
        elif m=='Quality':
            self.value.set('85')
        else:
            self.value.set('200')
        self.change()

    def prefs(self):
        return self.mode.get(),self.value.get(),self.unit.get(),self.smaller.get()

    def change(self):
        self.version+=1
        self.measured=None
        self.save.configure(state='disabled')
        if self.pending:
            self.d.after_cancel(self.pending)
            self.pending=None
        if self.token:
            self.app.cancel(self.token,False)
            self.token=None
        self.before.configure(image='')
        self.after.configure(image='')
        m,v,u,_=self.prefs()
        self.cap=None
        try:
            if m in ('Reduce by %','Target size'):
                self.cap=c.cap_bytes(v,u,self.source_size)
            if m=='Quality' and (not v.isascii() or not v.isdigit() or len(v)>2 or not 12<=int(v)<=95):
                raise c.UserError('Enter a quality between 12 and 95.')
        except c.UserError as e:
            self.status.configure(text=str(e))
            return
        message=f'Target: ≤ {self.cap:,} bytes. ' if self.cap else ''
        self.status.configure(text=message+'Measuring a full-resolution candidate…')
        self.pending=self.d.after(210,self.preview)

    def preview(self):
        self.pending=None
        version=self.version
        def display(ok,value):
            self.token=None
            if not self.d.winfo_exists() or version!=self.version:
                return
            if not ok:
                self.status.configure(text=value)
                return
            count,size,fits,note,before,after=value
            self.images=(tk_image(before),tk_image(after))
            self.before.configure(image=self.images[0])
            self.after.configure(image=self.images[1])
            self.measured=(count,fits)
            change=(self.source_size-count)/self.source_size*100
            savings=f'{abs(change):.1f}% '+('smaller' if change>=0 else 'larger')
            dims=f'{size[0]} × {size[1]}'
            limit=f' Target: {self.cap:,} bytes.' if self.cap else ''
            if not fits:
                note='Target not met. Allow smaller dimensions or adjust the target.'
            self.status.configure(text=f'Measured: {count:,} bytes ({savings}) · {dims}.{limit} {note}')
            if fits:
                self.save.configure(state='normal')
        self.token=self.app.submit('compress_preview',(self.src,*self.prefs()),display)

    def export(self):
        if not self.measured or not self.measured[1]:
            return
        ext=Path(self.src).suffix[1:].lower()
        output=self.app.save_as(self.src,ext,'-compressed',self.d)
        if output:
            self.app.export('compress_save',(self.src,output,*self.prefs()),self.d)

    def close(self):
        if self.pending:
            self.d.after_cancel(self.pending)
            self.pending=None
        if self.token:
            self.app.cancel(self.token,False)
        self.d.destroy()

class Arrange:
    def __init__(self,app,paths,point):
        self.app=app
        self.paths=list(paths)
        self.d=d=app.panel('Combine to PDF',570,420,point=point)
        f=ttk.Frame(d,padding=18)
        f.pack(fill='both',expand=True)
        ttk.Label(f,text='Arrange pages',style='OrbitHeading.TLabel').pack(anchor='w')
        ttk.Label(f,text='Drag files into order or use the arrow buttons. PDFs stay native pages.',
                  style='OrbitMuted.TLabel').pack(anchor='w',pady=(4,12))
        self.list=tk.Listbox(f,activestyle='dotbox',exportselection=False)
        self.list.pack(fill='both',expand=True)
        self.list.bind('<Button-1>',self.start_drag)
        self.list.bind('<B1-Motion>',self.drag)
        self.drag_index=None
        row=ttk.Frame(f)
        row.pack(fill='x',pady=8)
        for label,fn in [('Add files',self.add),('Remove',self.remove),('Move up',lambda:self.move(-1)),('Move down',lambda:self.move(1))]:
            ttk.Button(row,text=label,command=fn).pack(side='left',padx=2)
        ttk.Button(row,text='Save As',command=self.export,
                   **({'style':'OrbitPrimary.TButton'} if app.modern_panels else {})).pack(side='right')
        self.refresh()

    def refresh(self,select=0):
        self.list.delete(0,'end')
        for i,p in enumerate(self.paths,1):
            self.list.insert('end',f'{i:02d}    {Path(p).name}')
        if self.paths:
            self.list.selection_set(select)

    def start_drag(self,e):
        self.drag_index=self.list.nearest(e.y)

    def drag(self,e):
        if self.drag_index is None or not self.paths:
            return
        i=self.list.nearest(e.y)
        if i!=self.drag_index:
            item=self.paths.pop(self.drag_index)
            self.paths.insert(i,item)
            self.drag_index=i
            self.refresh(i)
        return 'break'

    def add(self):
        entries=filedialog.askopenfilenames(parent=self.d,filetypes=FILTERS)
        if len(self.paths)+len(entries)>100:
            self.app.info(NAME,'Choose at most 100 files.',self.d)
            return
        if entries and not capabilities(entries):
            self.app.info(NAME,'Only supported images and PDFs can be combined.',self.d)
            return
        self.paths.extend(entries)
        self.refresh()

    def remove(self):
        if self.list.curselection():
            self.paths.pop(self.list.curselection()[0])
            self.refresh()

    def move(self,d):
        if not self.list.curselection():
            return
        a=self.list.curselection()[0]
        b=a+d
        if 0<=b<len(self.paths):
            self.paths[a],self.paths[b]=self.paths[b],self.paths[a]
            self.refresh(b)

    def export(self):
        if not self.paths:
            self.app.info(NAME,'Add at least one file.',self.d)
            return
        if any(c.family(p)=='pdf' for p in self.paths):
            if not messagebox.askokcancel(NAME,'Combining PDFs can invalidate signatures and may omit bookmarks or interactive features. Originals are not changed.',parent=self.d):
                return
        out=self.app.save_as(self.paths[0],'pdf','-combined',self.d)
        if out:
            self.app.export('pdf',(self.paths[:],out),self.d)

class EditImage:
    def __init__(self,app,src,action,point):
        self.app,self.src,self.action=app,src,action
        self.d=d=app.panel(action+' image',620,565,point=point)
        self.dim=None
        self.src_image=None
        self.drag_start=None
        self.form=ttk.Frame(d,padding=15)
        self.form.pack(fill='both',expand=True)
        preview_colors = dict(bg=dialog_chrome.SOFT,highlightbackground=dialog_chrome.EDGE,
                              highlightthickness=1) if app.modern_panels else dict(highlightthickness=0)
        self.can=tk.Canvas(self.form,height=320,**preview_colors)
        self.can.pack(fill='both',expand=True)
        self.can.bind('<Button-1>',self.down)
        self.can.bind('<B1-Motion>',self.drag)
        self.can.bind('<Configure>',lambda e:self.repaint())
        self.controls=ttk.Frame(self.form)
        self.controls.pack(fill='x',pady=5)
        self.status=ttk.Label(self.form,text='Reading image…',style='OrbitMuted.TLabel')
        self.status.pack(anchor='w',pady=(3,5))
        self.do=ttk.Button(self.form,text='Save As',command=self.export,state='disabled',
                           **({'style':'OrbitPrimary.TButton'} if app.modern_panels else {}))
        self.do.pack(anchor='e')
        self.app.submit('inspect',(src,True),self.loaded)

    def loaded(self,ok,result):
        if not self.d.winfo_exists():
            return
        if not ok:
            self.status.configure(text=result)
            return
        blob,meta,self.dim=result
        self.src_image=Image.open(io.BytesIO(blob)).copy()
        self.status.configure(text=meta)
        w,h=self.dim
        self.vals=[]
        if self.action in ('Crop','Resize'):
            defs=(('Left',0),('Top',0),('Right',w),('Bottom',h)) if self.action=='Crop' else (('Width',w),('Height',h))
            for j,(label,val) in enumerate(defs):
                v=tk.StringVar(value=str(val))
                self.vals.append(v)
                ttk.Label(self.controls,text=label).grid(row=0,column=j*2,padx=(3,0))
                ttk.Entry(self.controls,textvariable=v,width=7).grid(row=0,column=j*2+1,padx=(0,6))
                v.trace_add('write',lambda *_:self.repaint())
            if self.action=='Resize':
                self.lock=tk.BooleanVar(value=True)
                self.no_up=tk.BooleanVar(value=True)
                ttk.Checkbutton(self.controls,text='Lock ratio (from width)',variable=self.lock).grid(row=1,column=0,columnspan=3,sticky='w')
                ttk.Checkbutton(self.controls,text='No upscale',variable=self.no_up).grid(row=1,column=3,columnspan=3,sticky='w')
        else:
            self.trans={'90° left':'ROTATE_90','90° right':'ROTATE_270','180°':'ROTATE_180','Flip horizontal':'FLIP_LEFT_RIGHT','Flip vertical':'FLIP_TOP_BOTTOM'}
            self.rot=tk.StringVar(value='90° right')
            ttk.Combobox(self.controls,textvariable=self.rot,values=tuple(self.trans),state='readonly').pack(side='left')
            self.rot.trace_add('write',lambda *_:self.repaint())
        self.do.configure(state='normal')
        self.repaint()

    def repaint(self):
        if self.src_image is None:
            return
        im=self.src_image
        if self.action=='Rotate':
            im=im.transpose(getattr(Image.Transpose,self.trans[self.rot.get()]))
        im=im.copy()
        cw,ch=self.can.winfo_width(),self.can.winfo_height()
        im.thumbnail((max(1,cw-8),max(1,ch-8)))
        self.photo=ImageTk.PhotoImage(im)
        self.x0,self.y0=(cw-im.width)//2,(ch-im.height)//2
        self.pw,self.ph=im.size
        self.can.delete('all')
        self.can.create_image(self.x0,self.y0,image=self.photo,anchor='nw')
        if self.action=='Crop':
            try:
                l,t,r,b=map(lambda v:int(v.get()),self.vals)
            except ValueError:
                return
            w,h=self.dim
            x1,y1=self.x0+l*self.pw/w,self.y0+t*self.ph/h
            x2,y2=self.x0+r*self.pw/w,self.y0+b*self.ph/h
            self.can.create_rectangle(x1,y1,x2,y2,outline=ACCENT,width=3)
            for ratio in (1/3,2/3):
                x=x1+(x2-x1)*ratio
                y=y1+(y2-y1)*ratio
                self.can.create_line(x,y1,x,y2,fill='white',dash=(3,3))
                self.can.create_line(x1,y,x2,y,fill='white',dash=(3,3))
            self.handles={}
            for ix,x in enumerate((x1,(x1+x2)/2,x2)):
                for iy,y in enumerate((y1,(y1+y2)/2,y2)):
                    if (ix,iy)!=(1,1):
                        self.handles[ix,iy]=(x,y)
                        self.can.create_rectangle(x-4,y-4,x+4,y+4,fill='white',outline=ACCENT)

    def xy(self,e):
        w,h=self.dim
        return (max(0,min(w,round((e.x-self.x0)*w/self.pw))),
                max(0,min(h,round((e.y-self.y0)*h/self.ph))))

    def down(self,e):
        if self.action!='Crop' or not self.dim:
            return
        self.drag_start=self.xy(e)
        self.handle=next((key for key,(x,y) in getattr(self,'handles',{}).items() if abs(e.x-x)<=8 and abs(e.y-y)<=8),None)

    def drag(self,e):
        if self.action!='Crop' or self.drag_start is None:
            return
        x,y=self.xy(e)
        a,b=self.drag_start
        if self.handle:
            try:
                l,t,r,bt=(int(v.get()) for v in self.vals)
            except ValueError:
                return
            i,j=self.handle
            values=(min(x,r-1) if i==0 else l,min(y,bt-1) if j==0 else t,
                    max(x,l+1) if i==2 else r,max(y,t+1) if j==2 else bt)
        else:
            values=min(a,x),min(b,y),max(a,x),max(b,y)
        for item,val in zip(self.vals,values):
            item.set(str(val))

    def export(self):
        try:
            if self.action in ('Crop','Resize'):
                result=tuple(int(v.get()) for v in self.vals)
                if self.action=='Resize':
                    w,h=result
                    ow,oh=self.dim
                    if self.lock.get():
                        h=max(1,round(w*oh/ow))
                    if self.no_up.get() and (w>ow or h>oh):
                        raise ValueError
                    if not 1<=w<=16384 or not 1<=h<=16384 or w*h>c.Image.MAX_IMAGE_PIXELS:
                        raise ValueError
                    result=w,h
                else:
                    l,t,r,b=result
                    if not 0<=l<r<=self.dim[0] or not 0<=t<b<=self.dim[1]:
                        raise ValueError
            else:
                result=self.trans[self.rot.get()]
        except ValueError:
            self.status.configure(text='Enter valid dimensions within the image limits.')
            return
        out=self.app.save_as(self.src,Path(self.src).suffix[1:].lower(),{'Crop':'-cropped','Resize':'-resized','Rotate':'-rotated'}[self.action],self.d)
        if out:
            self.app.export('transform',(self.src,out,self.action.lower(),result),self.d)

class PdfPanel:
    def __init__(self,app,src,action,point):
        self.app,self.src,self.action=app,src,action
        self.d=d=app.panel(action,500,338,point=point)
        f=ttk.Frame(d,padding=20)
        f.pack(fill='both',expand=True)
        ttk.Label(f,text=action,style='OrbitHeading.TLabel').pack(anchor='w')
        ttk.Label(f,text=Path(src).name,style='OrbitMuted.TLabel').pack(anchor='w',pady=(3,8))
        self.range=tk.StringVar(value='All')
        self.format=tk.StringVar(value='PNG')
        self.dpi=tk.StringVar(value='150')
        self.rotate=tk.StringVar(value='0')
        self.password=tk.StringVar()
        self.confirm=tk.StringVar()
        self.count=None
        if action in ('To Images','Split','Organize'):
            ttk.Label(f,text='Pages in output order (All or e.g. 3,1-2)').pack(anchor='w',pady=(8,0))
            ttk.Entry(f,textvariable=self.range).pack(fill='x',pady=(4,0))
        if action=='To Images':
            ttk.Label(f,text='Format and DPI').pack(anchor='w',pady=(8,0))
            row=ttk.Frame(f)
            row.pack(fill='x',pady=(4,0))
            ttk.Combobox(row,textvariable=self.format,state='readonly',values=('PNG','JPG'),width=7).pack(side='left')
            ttk.Combobox(row,textvariable=self.dpi,values=('96','150','300'),width=7).pack(side='left',padx=5)
        if action=='Organize':
            ttk.Label(f,text='Rotate all chosen pages clockwise').pack(anchor='w',pady=(8,0))
            ttk.Combobox(f,textvariable=self.rotate,state='readonly',values=('0','90','180','270'),
                         width=8).pack(anchor='w',pady=(4,0))
        if action in ('Protect','Unlock'):
            ttk.Label(f,text='Password').pack(anchor='w',pady=(8,0))
            ttk.Entry(f,textvariable=self.password,show='•').pack(fill='x',pady=(4,6))
        if action=='Protect':
            ttk.Label(f,text='Confirm password').pack(anchor='w')
            ttk.Entry(f,textvariable=self.confirm,show='•').pack(fill='x',pady=(4,0))
        self.note=ttk.Label(f,wraplength=440,style='OrbitMuted.TLabel')
        self.note.pack(anchor='w',pady=8)
        if action not in ('To Images','Unlock'):
            self.note.configure(text='PDF edits may invalidate signatures or omit bookmarks or interactive features. The original is preserved.')
        elif action=='Unlock':
            self.note.configure(text='Enter the authorized password. The unlocked copy has no password.')
        self.save=ttk.Button(f,text='Save' if action in ('To Images','Split') else 'Save As',command=self.export,
                             state='disabled' if action in ('To Images','Split','Organize') else 'normal',
                             **({'style':'OrbitPrimary.TButton'} if app.modern_panels else {}))
        self.save.pack(anchor='e',pady=5)
        if action in ('To Images','Split','Organize'):
            app.submit('inspect',(src,),self.loaded)

    def loaded(self,ok,result):
        if not self.d.winfo_exists():
            return
        self.count=result[2] if ok else 0
        if self.count:
            self.save.configure(state='normal')
        else:
            self.note.configure(text=result if not ok else 'Unlock the PDF first.')

    def export(self):
        a=self.action
        try:
            if self.count:
                indices=c.pages_from(self.range.get(),self.count)
            if a=='To Images':
                dpi=int(self.dpi.get())
                if not 36<=dpi<=400:
                    raise c.UserError('DPI must be between 36 and 400.')
            pw=self.password.get()
            if a in ('Protect','Unlock') and not pw:
                raise c.UserError('Enter a password.')
            if a=='Protect' and pw!=self.confirm.get():
                raise c.UserError('Passwords do not match.')
        except (ValueError,OverflowError) as e:
            self.note.configure(text=str(e) if isinstance(e,c.UserError) else 'Enter a valid DPI.')
            return
        if a=='To Images':
            fmt=self.format.get().lower()
            dst=(self.app.save_as(self.src,fmt,f'-p{indices[0]+1:03}',self.d) if len(indices)==1
                 else filedialog.askdirectory(parent=self.d,mustexist=True))
            if dst:
                self.app.export('pages',(self.src,dst,indices,dpi,fmt),self.d,
                                dirs=(str(Path(dst).parent) if len(indices)==1 else dst,))
        elif a=='Split':
            folder=filedialog.askdirectory(parent=self.d,mustexist=True)
            if folder:
                self.app.export('split',(self.src,folder,self.range.get()),self.d,dirs=(folder,))
        else:
            suffix={'Protect':'-protected','Unlock':'-unlocked','Organize':'-organized','Compress':'-optimized'}[a]
            dst=self.app.save_as(self.src,'pdf',suffix,self.d)
            if dst:
                self.app.export('pdfedit',(self.src,dst,self.range.get(),int(self.rotate.get()),
                                           pw if a=='Unlock' else None,pw if a=='Protect' else None,a=='Compress'),
                                self.d,dirs=(str(Path(dst).parent),))

class Batch:
    def __init__(self,app,paths,action,point):
        self.app,self.paths,self.action=app,paths,action
        self.d=d=app.panel(action,505,370,point=point)
        f=ttk.Frame(d,padding=18)
        f.pack(fill='both',expand=True)
        ttk.Label(f,text=f'{action} · {len(paths)} files',style='OrbitHeading.TLabel').pack(anchor='w')
        self.lst=tk.Listbox(f,height=6)
        self.lst.pack(fill='both',expand=True,pady=8)
        for p in paths:
            self.lst.insert('end',Path(p).name)
        spec={
            'Convert All':('convert','Output format','JPG',tuple(TARGETS)),
            'Compress All':('compress','Maximum KB per file','200',()),
            'Separate PDFs':('pdf','One PDF per selected image','',()),
            'Resize All':('resize','Scale percentage (1–200)','50',()),
            'Rotate All':('rotate','Direction','90° right',('90° right','90° left','180°')),
            'Rename Copies':('rename','Prefix, followed by a three-digit sequence','Copy-',())
        }
        self.kind,label,default,options=spec[action]
        self.value=tk.StringVar(value=default)
        ttk.Label(f,text=label).pack(anchor='w')
        if options:
            ttk.Combobox(f,textvariable=self.value,state='readonly',values=options).pack(anchor='w',pady=(4,0))
        elif self.kind!='pdf':
            ttk.Entry(f,textvariable=self.value).pack(anchor='w',pady=(4,0))
        self.err=ttk.Label(f,style='OrbitError.TLabel')
        self.err.pack(anchor='w')
        ttk.Button(f,text='Choose destination',command=self.export,
                   **({'style':'OrbitPrimary.TButton'} if app.modern_panels else {})).pack(anchor='e')

    def export(self):
        k,v=self.kind,self.value.get()
        try:
            if k=='resize':
                v=int(v)
                if not 1<=v<=200:
                    raise ValueError
            elif k=='compress':
                c.cap_bytes(v,'KB')
            elif k=='convert':
                v=TARGETS[v]
            elif k=='rotate':
                v={'90° right':'ROTATE_270','90° left':'ROTATE_90','180°':'ROTATE_180'}[v]
        except (ValueError,KeyError):
            self.err.configure(text='Enter a valid value.')
            return
        folder=filedialog.askdirectory(parent=self.d,mustexist=True)
        if folder:
            self.app.export('batch',(self.paths,folder,self.kind,v),self.d,dirs=(folder,))

def main():
    mp.freeze_support()
    win.dpi()
    tray='--tray' in sys.argv
    stop='--stop' in sys.argv
    primary,handle=win.instance()
    if not primary:
        if not tray or stop:
            win.signal(2 if stop else 1)
        return
    if stop:
        return
    root=tk.Tk()
    root.withdraw()
    app=App(root)
    if not tray:
        root.after_idle(app.browse)
    root.mainloop()

if __name__=='__main__':
    main()
