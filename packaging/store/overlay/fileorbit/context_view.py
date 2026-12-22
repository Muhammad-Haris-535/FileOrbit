"""The temporary, file-first context. The root window is never shown."""
import io
from ctypes import ArgumentError
from pathlib import Path
from time import monotonic
from tkinter import ttk

from PIL import Image
from . import core, platform
from .selection import TARGETS
from .action_copy import HELP, LABELS, LANGUAGE_NAMES
from .orbit_render import Layout, Renderer, poses, proximity, hit_tool
from .orbit_motion import (FRAME_MS, PREVIEW_MS, TOOLS_MS, STAGGER_MS, CLICK_MS,
                           CLOSE_MS, SUBMENU_MS, HoverBank, close_factor, lift,
                           pressed, smooth, submenu, tool_opening, unit)
from .winlayer import Layer, system_visuals
from .backdrop import LIGHT_BLACK, HIGH_CONTRAST_BLACK

# The neutral blackout alpha is used only if local screenshot blur is unavailable.
DESKTOP_DIM=LIGHT_BLACK
HIGH_CONTRAST_DIM=HIGH_CONTRAST_BLACK

class ContextView:
    def __init__(self,app,paths,point,actions,bounds=None):
        self.app=app
        self.paths=tuple(paths)
        self.point=point
        self.base=list(actions)
        self.history=[]
        self.page='root'
        self.hover=None
        self.keyboard=None
        self.previous=None
        self.bank=None
        self.geometry=()
        self.current=None
        self.clicking=None
        self.submenu_from=None
        self.submenu_at=None
        self.renderer=None
        self.pointer_at=None
        self.tokens=[]
        self.previews={}
        self.opened=None
        self.lift_at=None
        self.ended=None
        self.had_preview=False
        self.closed=False
        self.timer=None
        self.picker=None
        self.layer=None
        area=platform.workarea(*point,app.root)
        if bounds:
            mid=((bounds[0]+bounds[2])//2,(bounds[1]+bounds[3])//2)
            candidate=platform.workarea(*mid,app.root)
            # Bounds from another monitor must not move the scrim away from the invoking one.
            if candidate[:4]!=area[:4]:
                bounds=None
        self.screen_layout=Layout.from_screen(area,point,bounds)
        self.layout=self.screen_layout.viewport()
        self.motion,self.contrast=system_visuals()
        self.motion=self.motion and app.conf['motion']
        self.named=Path(paths[0]).name if len(paths)==1 else f'{len(paths)} files selected'
        self.started=self.now()
        self.wait=app.root.after(0,self.show)
        for i,p in enumerate(self.paths[:3] if not self.folder else ()):
            if core.family(p)=='video':
                continue
            token=app.submit('orbit_preview',(p,),lambda ok,payload,j=i:self.preview(j,ok,payload))
            self.tokens.append(token)
        if app.conf['list']:
            self.accessible()

    @staticmethod
    def now():
        return monotonic()*1000

    @property
    def folder(self):
        return 'Compress to ZIP' in self.base

    @property
    def actions(self):
        if self.page=='root':
            result=list(self.base)
            # Icon and multi-selection contexts have fewer file operations.
            # The spare slots expose existing preferences, not dummy actions.
            for extra in (() if self.folder else ('Preferences','Startup','List view','Motion','Exit FileOrbit')):
                if len(result)>=8:
                    break
                if extra not in result:
                    result.insert(-1 if 'More' in result else len(result),extra)
            return result
        if self.page=='format':
            fmt=core.FORMATS[Path(self.paths[0]).suffix.lower()[1:]]
            return ['Back',*[name for name,ext in TARGETS.items() if core.FORMATS[ext]!=fmt]]
        if self.page=='preferences':
            return ['Back','Startup','Shortcut','Motion','OCR language','List view','Exit FileOrbit']
        if self.folder:
            return ['Back','Preferences','List view']
        if any(core.family(p)=='video' for p in self.paths):
            return ['Back','Create ZIP','Preferences','List view']
        if len(self.paths)==1:
            other=(['Duplicate','Remove metadata']+(['OCR to Text'] if self.app.engine.is_file() else [])
                   if core.family(self.paths[0])=='image' else
                   ['Extract Text','Create ZIP']+(['Searchable PDF'] if self.app.engine.is_file() else []))
        else:
            other=['Create ZIP']
        return ['Back',*other,'Startup','Preferences','Exit FileOrbit']

    def label(self,key):
        if key=='Startup':
            if platform.PACKAGED:
                return 'Windows Startup settings'
            return 'Run at sign-in: '+('On' if platform.startup() else 'Off')
        if key=='Motion':
            return 'Animations: '+('On' if self.app.conf['motion'] else 'Off')
        if key=='OCR language':
            return 'Language: '+LANGUAGE_NAMES.get(self.app.conf.get('ocr'),'English')
        if key=='List view' and self.app.conf['list']:
            return LABELS['Use orbit']
        return LABELS.get(key,key)

    def action_help(self,key):
        if key=='Compress' and core.family(self.paths[0])=='pdf':
            return 'Save a smaller copy of this PDF.'
        if key=='More' and self.folder:
            return 'See view options and settings.'
        if key=='List view' and self.app.conf['list']:
            key='Use orbit'
        return HELP.get(key,'')

    def show(self):
        self.wait=None
        if self.closed or self.picker or self.ended is not None:
            return
        self.opened=self.now()
        if self.had_preview:
            self.lift_at=self.opened
        try:
            if platform.WINDOWS and self.layer is None:
                system_motion, _ = system_visuals()
                self.layer=Layer(self.app.root,self.screen_layout,self.event,
                                 allow_blur=system_motion and not self.contrast,
                                 dim_fallback=HIGH_CONTRAST_DIM if self.contrast else DESKTOP_DIM)
                self.renderer=Renderer(self.layout)
            if platform.WINDOWS:
                self.schedule()
            elif not self.picker:
                self.accessible()
        except (OSError,ArgumentError):
            # A remote desktop/compositor limitation must not hide live commands.
            self.accessible()

    def preview(self,idx,ok,value):
        if self.closed or self.ended is not None:
            return
        if ok:
            blob,metadata,count=value
            if blob:
                with Image.open(io.BytesIO(blob)) as pic:
                    self.previews[idx]=pic.convert('RGBA')
            if idx==0 and len(self.paths)==1 and core.family(self.paths[0])=='pdf':
                if count==1 and 'Split' in self.base:
                    self.base.remove('Split')
                if not count:
                    self.base=['Unlock','Duplicate','More']
                if self.page=='root':
                    self.hover=self.keyboard=self.previous=None
        if idx==0:
            self.had_preview=True
            if self.wait is not None:
                self.app.root.after_cancel(self.wait)
                self.show()
            elif self.layer:
                # The lift starts with verified content or a definite decode failure,
                # never by replaying a placeholder animation after decoding.
                self.lift_at=self.now()
        if self.picker:
            self.list_buttons()
        self.schedule()

    def schedule(self):
        if not self.closed and self.layer and self.timer is None:
            self.timer=self.app.root.after(0,self.draw)

    def hover_bank(self,n,stamp):
        if self.bank is None or len(self.bank.goal)!=n:
            self.bank=HoverBank(n,stamp)
        return self.bank

    def visuals(self,now,actions):
        n=len(actions)
        preview_age=now-self.lift_at if self.lift_at is not None else 0.
        shown=now-(self.opened if self.opened is not None else now)
        if self.motion:
            # Reveal tools at once, independently of cold JPG/PNG/PDF decoding;
            # only the authentic thumbnail lift waits for a decoded image.
            travel=lift(preview_age) if self.lift_at is not None else 0.
            ring=lift(shown*.77)
            alpha=.68+.32*smooth(shown/100)
            dim=smooth(shown/PREVIEW_MS)
            samples=[tool_opening(shown,i) for i in range(n)]
            distances=tuple(p[0] for p in samples)
            fades=tuple(p[1] for p in samples)
            anim=(shown<max(PREVIEW_MS,TOOLS_MS+24+(n-1)*STAGGER_MS) or
                  (self.lift_at is not None and preview_age<PREVIEW_MS))
        else:
            travel=(1. if self.lift_at is not None else 0.)
            ring,alpha,dim=1.,1.,1.
            distances=fades=(1.,)*n
            anim=False
        weights,tracking=self.hover_bank(n,now).read(now,self.motion)
        anim=anim or tracking
        if self.submenu_at is not None and self.motion:
            duration=now-self.submenu_at
            outgoing,incoming,shift=submenu(duration)
            fades=tuple(incoming*f for f in fades)
            distances=tuple((.74+.26*shift)*r for r in distances)
            prior=(self.submenu_from,poses(self.layout,len(self.submenu_from),
                    [1-.24*(1-outgoing)]*len(self.submenu_from),
                    [outgoing]*len(self.submenu_from)))
            if duration>=SUBMENU_MS:
                self.submenu_from=self.submenu_at=None
            else:
                anim=True
        else:
            prior=None
        return travel,ring,alpha,dim,distances,fades,weights,prior,anim

    def draw(self):
        self.timer=None
        if self.closed or not self.layer:
            return
        now=self.now()
        closing=self.ended is not None
        action_keys=self.actions
        actions=[(k,self.label(k)) for k in action_keys]
        p_idx,p_amt=None,0
        if self.clicking and not closing:
            p_idx,key,stamp=self.clicking
            dt=now-stamp
            if dt>=CLICK_MS:
                self.clicking=None
                self.act(key)
                if not self.closed and self.layer:
                    self.schedule()
                return
            p_amt=pressed(dt)
        if closing:
            elapsed=now-self.ended
            if elapsed>=CLOSE_MS:
                self.close()
                return
            f=close_factor(elapsed)
            t,r,a,d,spread,fades,weights,previous,_=self.close_pose
            travel,ring,alpha,dim=t*f,r*f,a*f,d*f
            spread=tuple(x*f for x in spread)
            fades=tuple(x*smooth(f*1.35) for x in fades)
            weights=tuple(x*f for x in weights)
            if previous:
                old,old_geom=previous
                previous=(old,poses(self.layout,len(old),[f]*len(old),
                                    [p.opacity*f for p in old_geom]))
            anim=True
        else:
            self.current=self.visuals(now,actions)
            travel,ring,alpha,dim,spread,fades,weights,previous,anim=self.current
        self.geometry=poses(self.layout,len(actions),spread,fades,weights,p_idx,p_amt)
        try:
            mouse=None
            if self.pointer_at is not None:
                mouse=hit_tool(self.geometry,*self.pointer_at,self.layout.scale)
                self.layer.pointer(mouse is not None)
            self.hover=mouse
            active=p_idx if p_idx is not None else self.keyboard if self.keyboard is not None else mouse
            help_text=None
            if not closing and active is not None and active<len(actions) and self.geometry[active].opacity>=.45:
                key=action_keys[active]
                description=self.action_help(key)
                if description:
                    help_text=(actions[active][1],description)
            images=([self.previews[i] for i in sorted(self.previews)] if 0 in self.previews else [])
            out=self.renderer.draw(actions,images,
                                   self.named,travel=travel,ring=ring,opacity=alpha,
                                   geometry=self.geometry,HighContrast=self.contrast,
                                   waiting=not self.had_preview,previous=previous,folder=self.folder,
                                   help_text=help_text,help_prompt=not closing)
            self.layer.paint(out,dim)
        except (OSError,ArgumentError):
            if closing:
                self.close()
            else:
                self.accessible()
            return
        if (anim or self.clicking) and self.timer is None:
            self.timer=self.app.root.after(max(1,round(FRAME_MS-(self.now()-now))),self.draw)

    def hover_now(self,new,keyboard=False,point=None):
        n=len(self.actions)
        before=self.keyboard if self.keyboard is not None else self.hover
        if keyboard:
            self.keyboard=new
            self.hover=None
            self.pointer_at=None
            goal=[.23 if (i-new)%n in (1,n-1) else 0. for i in range(n)]
            goal[new]=1.
            active=new
        else:
            self.keyboard=None
            self.pointer_at=point
            self.hover=hit_tool(self.geometry,*point,self.layout.scale) if point is not None else None
            active=self.hover
            if point is not None:
                goal,_=proximity(self.layout,*point,n)
            else:
                goal=(0.,)*n
                if self.layer:
                    self.layer.pointer(False)
        now=self.now()
        bank=self.hover_bank(n,now)
        if any(abs(a-b)>.014 for a,b in zip(goal,bank.goal)):
            bank.move(goal,now,self.motion)
            self.schedule()
        elif active!=before:
            self.schedule()
        elif self.pointer_at is not None and self.layer:
            self.layer.pointer(active is not None)

    def click_tool(self,i):
        if self.clicking or i<0 or i>=len(self.actions):
            return
        if not self.motion:
            self.act(self.actions[i])
        else:
            self.clicking=(i,self.actions[i],self.now())
            self.schedule()

    def event(self,event,*args):
        if self.closed or self.ended is not None:
            return
        if event=='motion':
            self.hover_now(None,point=args)
        elif event=='leave':
            self.hover_now(None)
        elif event=='dismiss':
            self.dismiss()
        elif event=='click':
            i=hit_tool(self.geometry,*args,self.layout.scale)
            self.dismiss() if i is None else self.click_tool(i)
        elif event=='key':
            key,shift=args
            if key==27:
                self.dismiss()
            elif key in (13,32):
                if self.keyboard is not None and self.keyboard<len(self.actions):
                    self.click_tool(self.keyboard)
                elif key==13:
                    self.hover_now(0,True)
            elif key==117:
                self.accessible()
            elif key in (9,35,36,37,38,39,40):
                steps=-1 if key in (37,38) or (shift and key==9) else 1
                pos=self.keyboard if self.keyboard is not None else (-1 if steps>0 else 0)
                target=0 if key==36 else (len(self.actions)-1 if key==35 else (pos+steps)%len(self.actions))
                self.hover_now(target,True)

    def swap(self,page,remember=True):
        if getattr(self,'layer',None) and self.motion:
            self.submenu_from=[(k,self.label(k)) for k in self.actions]
            self.submenu_at=self.now()
        if remember:
            self.history.append(self.page)
        self.page=page
        self.hover=self.keyboard=self.previous=self.bank=None
        if self.picker:
            self.list_buttons()
        self.schedule()

    def accessible(self):
        if self.closed:
            return
        if self.layer:
            self.layer.close()
            self.layer=None
        if self.picker:
            return
        self.picker=self.app.panel('FilesOrbit actions',355,455,point=self.point)
        self.picker.title('FilesOrbit actions')
        self.picker.protocol('WM_DELETE_WINDOW',self.close)
        self.list_buttons()

    def list_buttons(self):
        if not self.picker:
            return
        body=self.picker
        for child in body.winfo_children():
            if child not in getattr(body,'_fileorbit_chrome_widgets',()):
                child.destroy()
        main=ttk.Frame(body,padding=15)
        main.pack(fill='both',expand=True)
        ttk.Label(main,text=self.named,wraplength=295).pack(anchor='w',pady=(0,8))
        idle='Point to an action, or use Tab, to see what it does.'
        footer=ttk.Label(main,text=idle,wraplength=295,style='OrbitMuted.TLabel')
        footer.pack(side='bottom',fill='x',pady=(8,0))
        first=None
        choice={}
        body.bind('<Escape>',lambda e:self.swap(self.history.pop(),False) if self.history else self.close())
        def show_help(key):
            footer.configure(text=self.action_help(key) or idle)
        def fallback(event):
            # Keep keyboard help visible when the pointer moves away.
            focus=event.widget.focus_get()
            if focus in choice:
                show_help(choice[focus])
            else:
                footer.configure(text=idle)
        for key in self.actions:
            widget=ttk.Button(main,text=self.label(key),command=lambda k=key:self.act(k))
            choice[widget]=key
            widget.pack(fill='x',pady=2)
            widget.bind('<Enter>',lambda e,k=key:show_help(k),add='+')
            widget.bind('<Leave>',fallback,add='+')
            widget.bind('<FocusIn>',lambda e,k=key:show_help(k),add='+')
            widget.bind('<Return>',lambda e,w=widget:(w.invoke(),'break')[1],add='+')
            if first is None:
                first=widget
        if first:
            show_help(choice[first])
            first.focus_set()

    def act(self,k):
        if k=='Back':
            if self.history:
                self.swap(self.history.pop(),False)
            else:
                self.dismiss()
        elif k=='Change Format':
            self.swap('format')
        elif k=='More':
            self.swap('more')
        elif k=='Preferences':
            self.swap('preferences')
        elif k=='Startup':
            if platform.PACKAGED:
                try:
                    platform.open_startup_settings()
                except OSError as e:
                    self.close()
                    self.app.info('FilesOrbit',str(e))
                return
            if self.app.launcher:
                try:
                    platform.startup(self.app.launcher,not platform.startup())
                except (OSError,ValueError) as e:
                    self.close()
                    self.app.info('FilesOrbit',str(e))
                    return
            self.list_buttons() if self.picker else self.schedule()
        elif k=='Motion':
            self.app.conf['motion']=not self.app.conf['motion']
            self.motion=system_visuals()[0] and self.app.conf['motion']
            self.persist()
        elif k=='OCR language':
            langs=('eng','urd','eng+urd')
            old=self.app.conf['ocr']
            self.app.conf['ocr']=langs[(langs.index(old)+1)%3] if old in langs else 'eng'
            self.persist()
        elif k=='List view':
            self.app.conf['list']=not self.app.conf['list']
            if self.app.conf['list']:
                self.accessible()
                self.persist()
            else:
                self.persist()
                if self.picker and platform.WINDOWS:
                    self.picker.destroy()
                    self.picker=None
                    self.show()
        elif k=='Shortcut':
            self.close()
            self.app.change_shortcut()
        elif k=='Exit FileOrbit':
            self.close()
            self.app.exit()
        else:
            self.close()
            self.app.root.after_idle(self.app.choose,k,list(self.paths),self.point)

    def persist(self):
        try:
            self.app.save_settings()
        except OSError as e:
            self.close()
            self.app.info('FilesOrbit',str(e))
            return
        self.list_buttons() if self.picker else self.schedule()

    def dismiss(self):
        if self.closed or self.ended is not None:
            return
        if not self.motion or not self.layer:
            self.close()
        else:
            now=self.now()
            self.close_pose=self.current or self.visuals(now,[(k,self.label(k)) for k in self.actions])
            self.ended=now
            self.clicking=None
            self.schedule()

    def close(self):
        if self.closed:
            return
        self.closed=True
        # Detach before native teardown: stale callbacks or a failed render
        # must not leave the IPC pump waiting on a dead overlay.
        if self.app.context is self:
            self.app.context=None
        for attr in ('timer','wait'):
            id=getattr(self,attr)
            if id is not None:
                self.app.root.after_cancel(id)
                setattr(self,attr,None)
        if self.layer:
            self.layer.close()
            self.layer=None
        if self.picker and self.picker.winfo_exists():
            self.picker.destroy()
            self.picker=None
        for t in self.tokens:
            self.app.cancel(t,False)
        self.tokens.clear()
        self.previews.clear()
        self.renderer=None
