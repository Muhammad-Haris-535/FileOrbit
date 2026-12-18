"""Image text reader: select words directly on the image and copy locally."""
import io
import tkinter as tk
from tkinter import ttk
from pathlib import Path

from PIL import Image, ImageTk
from . import dialog_chrome as chrome
from .text_ocr import LANGUAGES, lines_for, select_words


class TextReader:
    def __init__(self, app, source, point=None):
        self.app, self.source = app, source
        self.pending, self.words = False, ()
        self.preview = self.photo = self.bounds = self.drag = self.region = None
        self.selected = None
        self.d = d = app.panel('Text Reader', 880, 555, point=point)

        body = ttk.Frame(d, padding=(15, 10, 15, 12))
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=3, minsize=145)
        body.columnconfigure(1, weight=2, minsize=138)
        body.rowconfigure(2, weight=1)

        title = ttk.Frame(body)
        title.grid(row=0, column=0, columnspan=2, sticky='ew')
        ttk.Label(title, text='Read text in this image', style='OrbitHeading.TLabel').pack(anchor='w')
        ttk.Label(title, text=Path(source).name[:82], style='OrbitMuted.TLabel').pack(anchor='w', pady=(3, 8))

        toolbar = ttk.Frame(body)
        toolbar.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(0, 10))
        ttk.Label(toolbar, text='Language').pack(side='left')
        self.language = tk.StringVar(d, next((label for label, key in LANGUAGES.items()
                                               if key == app.conf.get('ocr')), 'English'))
        combo = ttk.Combobox(toolbar, textvariable=self.language, values=tuple(LANGUAGES),
                             state='readonly', width=16)
        combo.pack(side='left', padx=(7, 12))
        combo.bind('<<ComboboxSelected>>', lambda e: self.scan())
        self.clear = ttk.Button(toolbar, text='Select all text', command=self.select_all, state='disabled')
        self.clear.pack(side='right')

        self.can = tk.Canvas(body, background=chrome.SOFT, highlightthickness=1,
                             highlightbackground=chrome.EDGE, cursor='crosshair', width=1, height=1)
        self.can.grid(row=2, column=0, sticky='nsew', padx=(0, 6))
        self.can.bind('<Configure>', self.paint_image)
        self.can.bind('<Button-1>', self.start_selection)
        self.can.bind('<B1-Motion>', self.drag_selection)
        self.can.bind('<ButtonRelease-1>', self.end_selection)
        self.can.bind('<Control-a>', self.select_all)

        output = ttk.Frame(body)
        output.grid(row=2, column=1, sticky='nsew', padx=(6, 0))
        output.columnconfigure(0, weight=1)
        output.rowconfigure(1, weight=1)
        self.label = ttk.Label(output, text='Recognized text', style='OrbitHeading.TLabel')
        self.label.grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 5))
        self.text = tk.Text(output, wrap='word', width=1, height=1, state='disabled',
                            background=chrome.CARD, foreground=chrome.FG, borderwidth=0,
                            padx=10, pady=7, highlightthickness=1, highlightbackground=chrome.EDGE,
                            highlightcolor=chrome.ACCENT, selectbackground=chrome.ACCENT,
                            selectforeground='white', font='TkDefaultFont', exportselection=False,
                            takefocus=True)
        self.text.grid(row=1, column=0, sticky='nsew')
        scroll = ttk.Scrollbar(output, orient='vertical', command=self.text.yview)
        scroll.grid(row=1, column=1, sticky='ns', padx=(2, 0))
        self.text.configure(yscrollcommand=scroll.set)
        self.text.bind('<Control-a>', self.select_characters)
        self.text.bind('<<Copy>>', self.copy)

        foot = ttk.Frame(body)
        foot.grid(row=3, column=0, columnspan=2, sticky='ew', pady=(10, 0))
        self.status = ttk.Label(foot, text='Reading locally…', style='OrbitMuted.TLabel', wraplength=380)
        self.status.pack(side='left', fill='x', expand=True, padx=(0, 10))
        self.copy_button = ttk.Button(foot, text='Copy text', command=self.copy, state='disabled',
                                      style='OrbitPrimary.TButton')
        self.copy_button.pack(side='right')
        d.bind('<Control-c>', self.copy)
        self.scan()

    def write_result(self, text):
        self.text.configure(state='normal')
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', text)
        self.text.configure(state='disabled')

    def scan(self):
        lang = LANGUAGES[self.language.get()]
        self.pending_lang = lang
        self.status.configure(text='Reading locally…')
        self.copy_button.state(['disabled'])
        self.clear.state(['disabled'])
        self.words, self.selected, self.drag, self.region = (), None, None, None
        self.write_result('')
        self.paint_overlays()
        if self.pending:
            return
        self.pending = True
        self.app.submit('read_image_text', (self.source, str(self.app.engine), lang),
                        lambda ok, value: self.loaded(lang, ok, value))

    def loaded(self, lang, ok, result):
        if not self.d.winfo_exists():
            return
        self.pending = False
        if lang != self.pending_lang:
            self.scan()
            return
        if not ok:
            self.status.configure(text=result)
            return
        blob, self.words, note = result
        with Image.open(io.BytesIO(blob)) as img:
            self.preview = img.copy()
        self.paint_image()
        self.update_selection(note)

    def paint_image(self, event=None):
        if self.preview is None:
            return
        dw, dh = self.can.winfo_width(), self.can.winfo_height()
        if min(dw, dh) <= 4:
            return
        im = self.preview.copy()
        im.thumbnail((dw - 12, dh - 12), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(im, master=self.can)
        self.bounds = ((dw - im.width) / 2, (dh - im.height) / 2, im.width, im.height)
        self.can.delete('all')
        self.can.create_image(*self.bounds[:2], image=self.photo, anchor='nw')
        self.paint_overlays()

    def relative(self, e, clamp=False):
        if not self.bounds:
            return
        l, t, w, h = self.bounds
        x, y = (e.x - l) / w, (e.y - t) / h
        if clamp:
            return max(0, min(1, x)), max(0, min(1, y))
        return (x, y) if 0 <= x <= 1 and 0 <= y <= 1 else None

    def start_selection(self, e):
        if not self.words:
            return
        self.can.focus_set()
        self.drag, self.region = (self.relative(e, True), e.x, e.y), None
        self.paint_overlays()

    def drag_selection(self, e):
        if not self.drag:
            return
        a, x, y = self.drag
        if abs(e.x - x) + abs(e.y - y) < 5:
            return
        self.region = a, self.relative(e, True)
        self.paint_overlays()

    def end_selection(self, e):
        if not self.drag:
            return
        active_region, self.drag = self.region, None
        if active_region:
            a, b = active_region
            self.selected = select_words(self.words, a, b)
        else:
            xy = self.relative(e)
            self.selected = select_words(self.words, xy) if xy else ()
        self.update_selection()

    def select_all(self, e=None):
        if self.words:
            self.selected = self.drag = self.region = None
            self.update_selection()
        return 'break'

    def select_characters(self, e=None):
        self.text.tag_add('sel', '1.0', 'end-1c')
        return 'break'

    def update_selection(self, note=''):
        text = lines_for(self.words, self.selected)
        self.write_result(text)
        self.copy_button.state(['!disabled'] if text else ['disabled'])
        self.clear.state(['!disabled'] if self.words else ['disabled'])
        selecting = self.selected is not None
        self.label.configure(text='Selected text' if selecting else 'Recognized text')
        if note:
            status = note
        elif selecting:
            n = len(self.selected)
            status = (f'{n:,} word' + (' selected.' if n == 1 else 's selected.')
                      if n else 'No words in that selection.')
        else:
            status = 'Click a word or drag over text to select it. Processed offline.'
        self.status.configure(text=status)
        self.paint_overlays()

    def paint_overlays(self):
        self.can.delete('overlays')
        if not self.bounds:
            return
        l, t, w, h = self.bounds
        ids = tuple(range(min(len(self.words), 700))) if self.selected is None else self.selected[:1000]
        for i in ids:
            a, b, c, d = self.words[i].box
            self.can.create_rectangle(l+a*w-1, t+b*h-1, l+c*w+1, t+d*h+1,
                outline='#777f7d' if self.selected is None else '#34423e',
                width=1 if self.selected is None else 2, tags='overlays')
        if self.region is not None:
            (a, b), (c, d) = self.region
            self.can.create_rectangle(l+a*w, t+b*h, l+c*w, t+d*h, outline='#303836',
                                      dash=(4, 2), width=2, tags='overlays')

    def copy(self, event=None):
        if self.pending:
            return 'break'
        try:
            text = self.text.get('sel.first', 'sel.last')
        except tk.TclError:
            text = lines_for(self.words, self.selected)
        if text:
            try:
                self.app.root.clipboard_clear()
                self.app.root.clipboard_append(text)
                self.status.configure(text='Copied to clipboard.')
            except tk.TclError:
                self.status.configure(text='Clipboard is busy. Try again.')
        return 'break'
