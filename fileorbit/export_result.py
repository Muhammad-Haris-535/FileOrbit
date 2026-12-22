"""Compact, keyboard-operable output receipts for real conversion jobs."""
from collections import namedtuple
import os
from pathlib import Path
import subprocess
import tkinter as tk
from tkinter import font, ttk

from PIL import Image, ImageDraw, ImageTk

from . import dialog_chrome
from . import platform as win


Result = namedtuple('Result', 'text created')

BG = dialog_chrome.PANEL
BG_RGBA = dialog_chrome.PANEL_RGBA
INK = dialog_chrome.INK
SECONDARY = dialog_chrome.MUTED
CARD = dialog_chrome.CARD
CHARCOAL = dialog_chrome.ACCENT


def result_rows(value):
    """Keep the worker's full paths and error messages, regardless of display."""
    items = value if isinstance(value, list) else [value]
    rows = []
    for item in items:
        if isinstance(item, tuple) and len(item) == 2:
            label, created = item
            rows.append(Result(str(label), bool(created)))
        elif isinstance(item, (str, os.PathLike)):
            try:
                exists = Path(item).is_file()
            except (ValueError, OSError):
                exists = False
            rows.append(Result(str(item), exists))
        else:
            rows.append(Result('An output could not be located.', False))
    return rows


def summary(rows):
    made = sum(row.created for row in rows)
    missed = len(rows) - made
    if not made:
        return ('Export not completed', f'{missed} failed' if missed else 'No files were created.', 'warning')
    saved = f'{made} file{"s" if made != 1 else ""} saved'
    if missed:
        return 'Export finished with issues', f'{saved}  ·  {missed} failed', 'warning'
    return 'Export complete', saved, 'success'


def open_target(path):
    """Use the native shell; Linux support also exercises these actions in dev."""
    if win.WINDOWS:
        os.startfile(os.fspath(path))
    else:
        subprocess.Popen(['xdg-open', os.fspath(path)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def glyph(kind, size):
    """Draw at 4× resolution; all shadows and edges survive fractional DPI."""
    q = 4
    rgba = Image.new('RGBA', (size*q, size*q))
    d = ImageDraw.Draw(rgba)
    a = size*q / 24
    box = lambda *v: tuple(round(x*a) for x in v)

    def line(points, color, width=1.6):
        pts = [box(*p) for p in points]
        w = max(1, round(width*a))
        d.line(pts, fill=color, width=w, joint='curve')
        for x, y in (pts[0], pts[-1]):
            r = w/2
            d.ellipse((round(x-r),round(y-r),round(x+r),round(y+r)), fill=color)

    if kind in ('success', 'warning'):
        good = kind == 'success'
        d.ellipse(box(.75,.75,23.25,23.25), fill='#D4F2E7' if good else '#FBEACF')
        d.ellipse(box(3.3,3.3,20.7,20.7), fill='#E9FBF3' if good else '#FFF4DF')
        color = '#087557' if good else '#8D530B'
        if good:
            line([(7.9,12.5),(10.7,15.4),(16.3,9.3)], color, 1.8)
        else:
            line([(12,8.1),(12,12.4)], color, 1.65)
            d.ellipse(box(11.15,14.7,12.85,16.4), fill=color)
    elif kind == 'file':
        d.rounded_rectangle(box(0,0,24,24), radius=round(6*a), fill='#E9EEEE')
        d.polygon([box(7.6,5.3),box(13.4,5.3),box(16.8,8.7),box(16.8,18.5),box(7.6,18.5)], fill='#F9FBFA')
        line([(7.6,5.3),(13.4,5.3),(16.8,8.7),(16.8,18.5),(7.6,18.5),(7.6,5.3)], '#52615D', 1.2)
        line([(13.4,5.3),(13.4,8.7),(16.8,8.7)], '#52615D', 1.1)
        for y in (12.1,15):
            line([(10.1,y),(14.4,y)], '#52615D', .95)
    elif kind == 'open':
        color = '#394745'
        line([(11.2,5.1),(5.2,5.1),(5.2,18.8),(18.9,18.8),(18.9,12.7)], color, 1.8)
        line([(12.4,4.7),(19.5,4.7),(19.5,11.7)], color, 1.7)
        line([(19.3,4.9),(11.5,12.6)], color, 1.7)
    elif kind == 'folder':
        line([(3.3,18.1),(3.3,6.1),(9.6,6.1),(11.7,8.6),(19.9,8.6),
              (19.9,18.1),(3.3,18.1)], '#394745', 1.75)
        line([(3.6,11),(19.5,11)], '#394745', 1.5)
    return rgba.resize((size,size), Image.Resampling.LANCZOS)



def show(app, value, owner=None, opener=None):
    """Create one compact non-modal receipt; return its actual Tk window."""
    rows = result_rows(value)
    title, subtitle, badge = summary(rows)
    created = [row for row in rows if row.created]
    single = len(rows) == 1 and bool(created)
    own = owner if owner is not None and owner.winfo_exists() else app.root
    d = tk.Toplevel(own)
    d.withdraw()
    d.title(title + '  ·  FilesOrbit')
    d.resizable(False, False)
    if own.winfo_viewable():
        d.transient(own)
    a,b,r,t,requested = win.workarea(*win.cursor(), app.root)
    chroma = bool(app.modern_panels and win.WINDOWS)
    polished = chroma or not win.WINDOWS
    scale = min(requested, max(.65, (r-a-46) / 380))
    px = lambda n: max(1, round(n*scale))
    width = px(378)
    family = app.ui_font
    if not win.WINDOWS and family not in set(font.families(d)):
        family = font.nametofont('TkDefaultFont', root=d).actual('family')
    face = (family, -px(14), 'bold')
    body_font = (family, -px(12))
    action_font = (family, -px(12), 'bold')
    background = BG if polished else d.cget('background')

    chrome = None
    if chroma:
        try:
            chrome = dialog_chrome.AlphaChrome(d,fill=BG_RGBA)
            d.overrideredirect(True)
        except (OSError, AttributeError, tk.TclError):
            if chrome:
                chrome.close()
            chrome = None
            d.overrideredirect(False)
    d.configure(background=background)
    icons = {}
    if polished:
        for key, size in ((badge,40), ('file',27), ('open',15), ('folder',15)):
            icons[key] = ImageTk.PhotoImage(glyph(key, px(size)), master=d)
    d._fileorbit_result_icons = icons   # ImageTk ownership follows the actual toplevel.

    styles = ttk.Style(d)
    name = f'OrbitReceipt{round(scale*100)}'
    neutral, primary, entry = (name + s for s in ('Neutral.TButton','Primary.TButton','File.TEntry'))
    if polished:
        dialog_chrome.button_style(app.root,styles,neutral,px,dialog_chrome.SECONDARY_SURFACES)
        dialog_chrome.button_style(app.root,styles,primary,px,dialog_chrome.PRIMARY_SURFACES)
        styles.configure(neutral,font=action_font,padding=(px(10),px(2)),foreground=CHARCOAL,background=BG)
        styles.configure(primary,font=action_font,padding=(px(13),px(2)),foreground='#ffffff',background=BG)
        styles.map(primary,foreground=[('!disabled','#ffffff')])
        styles.layout(entry,[('Entry.padding',{'sticky':'nswe','children':[
            ('Entry.textarea',{'sticky':'nswe'})]})])
        styles.configure(entry,font=body_font,padding=(px(3),px(4)),fieldbackground=CARD,
                         foreground=INK,bordercolor=CARD,lightcolor=CARD,darkcolor=CARD,borderwidth=0)
        styles.map(entry,fieldbackground=[('readonly', CARD)],foreground=[('readonly',INK)])

    def label(host, txt, f, color, bg=background):
        kw = {'fg':color} if polished else {}
        return tk.Label(host,text=txt,font=f,bg=bg,anchor='w',padx=0,pady=0,**kw)

    outer = tk.Frame(d,bg=background)
    outer.pack(fill='both',expand=True,padx=px(12),pady=(px(8),px(9)))
    header = tk.Frame(outer,bg=background)
    header.pack(fill='x',pady=(0,px(9)))
    if polished:
        tk.Label(header,image=icons[badge],bg=background,borderwidth=0,
                 highlightthickness=0).pack(side='left',padx=(0,px(9)))
        dialog_chrome.close_button(header, d.destroy, image_size=px(24)).pack(
            side='right',anchor='n',padx=(px(5),0))
    header_text = tk.Frame(header,bg=background)
    header_text.pack(side='left',fill='x',expand=True)
    label(header_text,title,face,INK).pack(fill='x',anchor='w')
    label(header_text,subtitle,body_font,SECONDARY).pack(fill='x',anchor='w',pady=(px(2),0))

    listing = None
    if single:
        card = tk.Frame(outer,bg=CARD if polished else background,
                        highlightbackground=dialog_chrome.EDGE,
                        highlightthickness=px(1) if polished else 0)
        card.pack(fill='x')
        if polished:
            tk.Label(card,image=icons['file'],bg=CARD,borderwidth=0,
                     highlightthickness=0).pack(side='left',padx=(px(7),px(7)),pady=px(4))
        item = ttk.Entry(card,font=body_font,width=1,exportselection=False,
                         style=entry if polished else 'TEntry')
        # By default show only the name. Users can scroll a long name or copy
        # its selected text; Ctrl+C without a selection copies the full path.
        name_text = Path(created[0].text).name or created[0].text
        item.insert(0,name_text)
        item.configure(state='readonly')
        item.pack(side='left',fill='x',expand=True,padx=(0,px(6)),pady=px(5))
        item._fileorbit_full_output = created[0].text
        def copy_file(_event):
            text = (item.get()[item.index('sel.first'):item.index('sel.last')]
                    if item.selection_present() else created[0].text)
            d.clipboard_clear()
            d.clipboard_append(text)
            return 'break'
        item.bind('<Control-c>',copy_file)
        item.bind('<Control-a>',lambda _ev: (item.selection_range(0,'end'),'break')[-1])
    elif rows:
        details = tk.Frame(outer,bg=CARD if polished else background,
                         highlightbackground=dialog_chrome.EDGE,
                         highlightthickness=px(1) if polished else 0)
        details.pack(fill='both',expand=True)
        opts = {'bg':CARD,'fg':INK,'selectbackground':'#384541','selectforeground':'#ffffff'} if polished else {}
        listing = tk.Listbox(details,font=body_font,height=min(len(rows),4),width=1,
                             exportselection=False,borderwidth=0,highlightthickness=1,
                             highlightbackground=CARD if polished else background,**opts)
        for row in rows:
            listing.insert('end',('Saved: ' if row.created else 'Failed: ') + row.text)
        listing.grid(row=0,column=0,sticky='nsew',padx=(px(5),0),pady=(px(3),0))
        details.grid_columnconfigure(0,weight=1)
        details.grid_rowconfigure(0,weight=1)
        if len(rows)>4:
            scroll = ttk.Scrollbar(details,orient='vertical',command=listing.yview)
            scroll.grid(row=0,column=1,sticky='ns')
            listing.configure(yscrollcommand=scroll.set)
        scroll = ttk.Scrollbar(details,orient='horizontal',command=listing.xview)
        scroll.grid(row=1,column=0,sticky='ew')
        listing.configure(xscrollcommand=scroll.set)
        def copy_row(_event):
            selected = listing.curselection()
            if selected:
                d.clipboard_clear()
                d.clipboard_append(rows[selected[0]].text)
            return 'break'
        listing.bind('<Control-c>',copy_row)

    def open_output(folder=False):
        selected = listing.curselection() if listing is not None else ()
        row = rows[selected[0]] if selected and rows[selected[0]].created else created[0]
        path = Path(row.text)
        path = path.parent if folder else path
        try:
            available = path.is_dir() if folder else path.is_file()
            if not available:
                app.info('FilesOrbit','The output folder is no longer available.' if folder else
                         'This exported file was moved or deleted.',d)
                return
            (opener or open_target)(path)
        except (OSError,ValueError):
            app.info('FilesOrbit',"Couldn't open the output folder." if folder else
                     "Couldn't open this exported file. Check its default app.",d)

    bar = tk.Frame(outer,bg=background)
    bar.pack(fill='x',pady=(px(10),0))
    if created:
        for txt, key, folder in (('Open','open',False),('Show in folder','folder',True)):
            opts = {'image':icons[key],'compound':'left','style':neutral} if polished else {}
            ttk.Button(bar,text=txt,width=0,command=lambda folder=folder:open_output(folder),**opts).pack(
                side='left',padx=(0,px(6)))
    done = ttk.Button(bar,text='Done',width=0,command=d.destroy,style=primary if polished else 'TButton')
    done.pack(side='right')
    d.protocol('WM_DELETE_WINDOW',d.destroy)
    def close(_evt):
        d.destroy()
        return 'break'
    def activate(_evt):
        widget = d.focus_get()
        (widget if isinstance(widget,ttk.Button) else done).invoke()
        return 'break'
    d.bind('<Escape>',close)
    d.bind('<Alt-F4>',close)
    d.bind('<Return>',activate)
    d.update_idletasks()
    height = min(d.winfo_reqheight(), t-b-px(28))
    x,y = a+(r-a-width)//2, b+(t-b-height)//2
    win.place(d,width,height,x,y)

    def reveal():
        if d.winfo_exists():
            d.deiconify()
            if win.WINDOWS:
                win.place(d,width,height,x,y)
            if chrome:
                chrome.refresh()
            done.focus_set()
    d.after_idle(reveal)
    return d
