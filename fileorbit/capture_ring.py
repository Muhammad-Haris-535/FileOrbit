"""Three capture actions on the same neutral glass wheel used in Explorer."""
import ctypes as ct
from functools import lru_cache
from time import monotonic
import tkinter as tk

from PIL import Image, ImageTk

from . import platform
from .backdrop import HIGH_CONTRAST_BLACK, LIGHT_BLACK
from .orbit_motion import HoverBank, FRAME_MS, smooth, tool_opening
from .orbit_render import BASE, Layout, Renderer, hit_tool, poses, proximity
from .winlayer import Layer, system_visuals


ACTIONS = (
    ('Capture screenshot', 'Screenshot'),
    ('Capture recording', 'Screen recording'),
    ('Capture settings', 'Settings'),
)


@lru_cache(maxsize=1)
def logo():
    with Image.open(BASE / 'Brand' / 'FileOrbit-256.png') as source:
        mark = source.convert('RGBA')
    mask = mark.getchannel('A')
    bounds = mask.point(lambda a: 255 if a > 6 else 0).getbbox()
    return mark.crop(bounds) if bounds else mark


def screen_layout(root, point):
    x1, y1, x2, y2, scale = platform.workarea(*point, root)
    # No file preview travels from the mouse on this wheel. A centered anchor
    # keeps the layered surface compact even for a hotkey pressed at an edge.
    center = ((x1 + x2) // 2, (y1 + y2) // 2)
    return Layout.from_screen((x1, y1, x2, y2, scale * .84), center)


class CaptureRing:
    def __init__(self, app, point, actions, dismiss):
        self.app, self.root = app, app.root
        self.actions, self.dismiss = actions, dismiss
        self.screen = screen_layout(self.root, point)
        self.layout = self.screen.viewport()
        self.render = Renderer(self.layout)
        self.geometry = poses(self.layout, len(ACTIONS))
        self.layer = self.popup = self.canvas = None
        self.motion, self.contrast = system_visuals()
        self.motion = bool(app.conf.get('motion', True)) and (self.motion or not platform.WINDOWS)
        self.closed = False
        self.timer = None
        self.keyboard = None
        self.started = self.now()
        self.bank = HoverBank(len(ACTIONS), self.started)
        if platform.WINDOWS:
            try:
                self.layer = Layer(self.root, self.screen, self.event,
                                   allow_blur=self.motion and not self.contrast,
                                   dim_fallback=HIGH_CONTRAST_BLACK if self.contrast else LIGHT_BLACK,
                                   title='FilesOrbit capture tools')
            except (OSError, ct.ArgumentError):
                pass
        if not self.layer:
            self.make_fallback()
        self.draw()

    @staticmethod
    def now():
        return monotonic() * 1000

    def make_fallback(self):
        p = self.popup = tk.Toplevel(self.root)
        p.withdraw()
        p.title('FilesOrbit capture tools')
        p.overrideredirect(True)
        p.attributes('-topmost', True)
        key = '#010203'
        self.transparent = False
        if platform.WINDOWS:
            try:
                p.attributes('-transparentcolor', key)
                self.transparent = True
            except tk.TclError:
                pass
        x, y = self.layout.origin
        w, h = self.layout.size
        platform.place(p,w,h,x,y)
        self.canvas = tk.Canvas(p, width=w, height=h, highlightthickness=0,
                                background=key if self.transparent else '#262628')
        self.canvas.pack(fill='both', expand=True)
        self.sprite = self.canvas.create_image(0, 0, anchor='nw')
        self.canvas.bind('<Motion>', lambda e: self.event('motion', e.x, e.y))
        self.canvas.bind('<Leave>', lambda e: self.event('leave'))
        self.canvas.bind('<Button-1>', lambda e: self.event('click', e.x, e.y))
        self.canvas.bind('<Button-3>', lambda e: self.dismiss())
        keys = {'Escape': 27, 'Return': 13, 'space': 32, 'Tab': 9, 'ISO_Left_Tab': 9,
                'Left': 37, 'Up': 38, 'Right': 39, 'Down': 40, 'Home': 36, 'End': 35,
                '1':49, '2':50, '3':51}
        def keydown(event):
            self.event('key', keys.get(event.keysym, 0), bool(event.state & 1))
            return 'break'
        p.bind('<KeyPress>', keydown)
        p.bind('<FocusOut>', lambda e: self.root.after_idle(self.fallback_blur))
        p.deiconify()
        self.canvas.focus_force()

    def fallback_blur(self):
        if not self.closed and self.popup and self.popup.focus_displayof() is not self.canvas:
            self.dismiss()

    def schedule(self):
        if not self.closed and self.timer is None:
            self.timer = self.root.after(0, self.draw)

    def draw(self):
        self.timer = None
        if self.closed:
            return
        now = self.now()
        elapsed = now - self.started
        weights, tracking = self.bank.read(now, self.motion)
        if self.motion:
            steps = [tool_opening(elapsed * 1.6, i) for i in range(len(ACTIONS))]
            dists, fades = zip(*steps)
            alpha, dim = .60 + .4 * smooth(elapsed / 180), smooth(elapsed / 220)
        else:
            dists, fades = None, None
            alpha = dim = 1.
        self.geometry = poses(self.layout, len(ACTIONS), dists, fades, weights)
        picture = self.render.draw(ACTIONS, (), '', ring=alpha, opacity=alpha,
                                   geometry=self.geometry, HighContrast=self.contrast, center_logo=logo())
        if self.layer:
            try:
                self.layer.paint(picture, dim)
            except (OSError, ct.ArgumentError):
                self.layer.close()
                self.layer = None
                self.make_fallback()
        if self.canvas:
            if self.transparent:
                plane = Image.new('RGBA', picture.size, (29, 29, 31, 255))
                plane.alpha_composite(picture)
                plane.paste((1, 2, 3, 255), mask=picture.getchannel('A').point(lambda a: 255 if a < 30 else 0))
            else:
                plane = Image.new('RGBA', picture.size, (38, 38, 40, 255))
                plane.alpha_composite(picture)
            self.photo = ImageTk.PhotoImage(plane, master=self.popup)
            self.canvas.itemconfigure(self.sprite, image=self.photo)
        if self.motion and (elapsed < 305 or tracking):
            self.timer = self.root.after(max(1, round(FRAME_MS - (self.now() - now))), self.draw)

    def event(self, kind, *args):
        if self.closed:
            return
        if kind == 'dismiss':
            self.dismiss()
        elif kind == 'click':
            index = hit_tool(self.geometry, *args, self.layout.scale)
            if index is None:
                self.dismiss()
            else:
                self.actions[index]()
        elif kind in ('motion', 'leave'):
            self.keyboard = None
            goal, _ = proximity(self.layout, *args, len(ACTIONS)) if args else ((0.,) * len(ACTIONS), None)
            hot = bool(args and hit_tool(self.geometry, *args, self.layout.scale) is not None)
            if self.layer:
                self.layer.pointer(hot)
            elif self.canvas:
                self.canvas.configure(cursor='hand2' if hot else 'arrow')
            if goal != self.bank.goal:
                self.bank.move(goal, self.now(), self.motion)
                self.schedule()
        elif kind == 'key':
            key, shift = args
            if key == 27:
                self.dismiss()
            elif key in (49, 50, 51):
                self.actions[key - 49]()
            elif key in (13, 32):
                index = self.keyboard
                if index is not None:
                    self.actions[index]()
                else:
                    self.focus(0)
            elif key in (9, 35, 36, 37, 38, 39, 40):
                step = -1 if key in (37, 38) or (key == 9 and shift) else 1
                index = self.keyboard
                index = (-1 if step > 0 else 0) if index is None else index
                self.focus(0 if key == 36 else len(ACTIONS) - 1 if key == 35 else (index + step) % len(ACTIONS))

    def focus(self, index):
        self.keyboard = index
        self.bank.move([1. if i == index else 0. for i in range(len(ACTIONS))], self.now(), self.motion)
        self.schedule()

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.layer:
            self.layer.close()
            self.layer = None
        if self.popup:
            self.popup.destroy()
            self.popup = self.canvas = None
