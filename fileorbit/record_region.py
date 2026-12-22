"""Recording-specific drag selection with live dimensions and a bounded crop."""
import tkinter as tk

from . import platform as win
from .record_preview import thumbnail
from .screen_shot import _Region, dragged_region


class RecordRegion(_Region):
    def __init__(self, app, selected, point=None):
        self.measure = self.measure_back = None
        super().__init__(app, selected, False, point)

    def _show(self):
        super()._show()
        if self.canvas is not None:
            font = ('Segoe UI', -13, 'bold')
            self.canvas.itemconfigure(self.outline, outline='#D9F9E9', width=3)
            for item in self.canvas.find_withtag('help'):
                if self.canvas.type(item) == 'text':
                    self.canvas.itemconfigure(item, text='Drag over the area to record  •  release to preview  •  Esc to cancel')
                    box = self.canvas.bbox(item)
                    if box:
                        for plate in self.canvas.find_withtag('help'):
                            if self.canvas.type(plate) == 'rectangle':
                                x0, y0, x1, y1 = box
                                self.canvas.coords(plate, x0-16, y0-8, x1+16, y1+8)
            self.measure_back = self.canvas.create_rectangle(0, 0, 0, 0, fill='#20322B', outline='#668B79', state='hidden')
            self.measure = self.canvas.create_text(0, 0, anchor='nw', fill='#F3FAF7',
                                                   font=font, state='hidden')

    def _motion(self, event):
        super()._motion(event)
        if self.area is None or self.measure is None:
            return
        c = self.canvas
        l, t, r, b = self._relative(self.area)
        if r-l < 2 or b-t < 2:
            c.itemconfigure(self.measure, state='hidden')
            c.itemconfigure(self.measure_back, state='hidden')
            return
        x = min(max(10, l+7), max(10, c.winfo_width()-155))
        y = t-29 if t >= 31 else min(b+7, max(3, c.winfo_height()-26))
        c.coords(self.measure, x, y)
        c.itemconfigure(self.measure, text=f'{r-l:,} × {b-t:,} px', state='normal')
        left, top, right, bottom = c.bbox(self.measure)
        c.coords(self.measure_back, left-6, top-4, right+6, bottom+4)
        c.itemconfigure(self.measure_back, state='normal')

    def _release(self, event):
        if self.origin is None:
            return
        area = dragged_region(self.origin, self._point(event), self.bounds)
        l, t, r, b = area
        if r-l < 2 or b-t < 2:
            if self.measure is not None:
                self.canvas.itemconfigure(self.measure, state='hidden')
                self.canvas.itemconfigure(self.measure_back, state='hidden')
            super()._release(event)
            return
        # Crop and shrink while an in-memory desktop snapshot already exists.
        # No encoder, clipboard, temporary file or ongoing capture is used.
        try:
            self.image.load()
            preview = thumbnail(self.image.crop(self._relative(area)))
        except (MemoryError, OSError, RuntimeError, tk.TclError):
            preview = None
        self.close(area, preview)
