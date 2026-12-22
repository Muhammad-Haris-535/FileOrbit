"""User-triggered regional snips, clipboard, and a small local-image editor."""

import ctypes as ct
import io
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageEnhance, ImageGrab, ImageTk

from . import dialog_chrome, platform as win
from .capture_paths import fresh_path, media_folder, publish_new, timestamped_stem

_MAX_PIXELS = 45_000_000


def _desktop(root):
    if win.WINDOWS:
        metrics = win.bind_winapi(ct.WinDLL("user32"), "GetSystemMetrics", ct.c_int, ct.c_int)
        x, y, w, h = (metrics(i) for i in (76, 77, 78, 79))
    else:
        x, y, w, h = 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()
    if w < 1 or h < 1 or w * h > _MAX_PIXELS:
        raise OSError("This desktop is too large or unavailable for a screenshot.")
    image = ImageGrab.grab(all_screens=True, include_layered_windows=True) if win.WINDOWS else ImageGrab.grab()
    if image.size != (w, h):
        raise OSError("The display layout changed. Open Screenshot again.")
    return (x, y, x + w, y + h), image.convert("RGB")


def dragged_region(start, end, bounds):
    """Normalize a drag, including negative virtual origins and both drag directions."""
    left, top, right, bottom = bounds
    xs = sorted(max(left, min(right, x)) for x in (start[0], end[0]))
    ys = sorted(max(top, min(bottom, y)) for y in (start[1], end[1]))
    return (xs[0], ys[0], xs[1], ys[1])


class _Region:
    def __init__(self, app, callback, select_pixels, point):
        self.root = app.root
        self.callback = callback
        self.select_pixels = select_pixels
        self.point = point
        self.window = None
        self.image = None
        self.photo = None
        self.highlight = None
        self.origin = None
        self.canvas = None
        self.outline = None
        self.start_job = self.root.after(165, self._show)
        self.paint_job = None
        self.area = None
        self.error = None
        self.done = False

    def _show(self):
        self.start_job = None
        try:
            self.bounds, self.image = _desktop(self.root)
            x, y, right, bottom = self.bounds
            w, h = right - x, bottom - y
            d = self.window = tk.Toplevel(self.root)
            d.withdraw()
            d.configure(bg="#17181b")
            d.overrideredirect(True)
            d.attributes("-topmost", True)
            c = self.canvas = tk.Canvas(d, borderwidth=0, highlightthickness=0, bg="#17181b", cursor="crosshair", takefocus=True)
            c.pack(fill="both", expand=True)
            self.photo = ImageTk.PhotoImage(ImageEnhance.Brightness(self.image).enhance(.54), master=d)
            c.create_image(0, 0, image=self.photo, anchor="nw")
            self.bright_id = c.create_image(0, 0, anchor="nw", state="hidden")
            self.outline = c.create_rectangle(0, 0, 0, 0, outline="#ffffff", width=2, state="hidden")
            px, py = self.point or (win.cursor() if win.WINDOWS else self.root.winfo_pointerxy())
            a, b, r, _, scale = win.workarea(px, py, self.root)
            tx = (a + r) // 2 - x
            ty = round(55 * scale) + b - y
            font = max(11, round(13 * scale))
            msg = "Drag to select an area   •   Esc to cancel"
            tag = c.create_text(tx, ty, fill="#ffffff", text=msg, font=("Segoe UI", -font, "bold"), tags="help")
            lx, ly, rx, ry = c.bbox(tag)
            plate = c.create_rectangle(lx - 15, ly - 8, rx + 15, ry + 8,
                                       fill="#24252a", outline="#64676e", tags="help")
            c.tag_lower(plate, tag)
            c.bind("<ButtonPress-1>", self._press)
            c.bind("<B1-Motion>", self._motion)
            c.bind("<ButtonRelease-1>", self._release)
            d.bind("<Escape>", lambda _event: self.close())
            d.bind("<Destroy>", self._destroyed, add="+")
            d.protocol("WM_DELETE_WINDOW", self.close)
            d.geometry(f"{w}x{h}")
            d.deiconify()
            win.place(d, w, h, x, y)
            d.update_idletasks()
            c.grab_set()
            c.focus_force()
        except (OSError, MemoryError, RuntimeError, tk.TclError) as exc:
            self.error = exc
            self.close()

    def _destroyed(self, event):
        if event.widget is self.window and not self.done:
            self.window = None
            self.close(notify=False)

    def _point(self, event):
        return win.cursor() if win.WINDOWS else (event.x_root, event.y_root)

    def _press(self, event):
        self.origin = self._point(event)
        self.canvas.itemconfigure("help", state="hidden")
        self.canvas.itemconfigure(self.outline, state="normal")

    def _motion(self, event):
        if self.origin is None:
            return
        self.area = dragged_region(self.origin, self._point(event), self.bounds)
        self.canvas.coords(self.outline, *self._relative(self.area))
        if self.paint_job is None:
            self.paint_job = self.window.after(45, self._paint)

    def _relative(self, area):
        x, y, _, _ = self.bounds
        l, t, r, b = area
        return l - x, t - y, r - x, b - y

    def _paint(self):
        self.paint_job = None
        if self.area is None or self.window is None:
            return
        l, t, r, b = self._relative(self.area)
        if l == r or t == b:
            self.canvas.itemconfigure(self.bright_id, state="hidden")
            return
        # For exceptionally large selections, use the live outline alone.
        if (r - l) * (b - t) > 8_000_000:
            self.canvas.itemconfigure(self.bright_id, state="hidden")
            self.highlight = None
            return
        self.highlight = ImageTk.PhotoImage(self.image.crop((l, t, r, b)), master=self.window)
        self.canvas.coords(self.bright_id, l, t)
        self.canvas.itemconfigure(self.bright_id, image=self.highlight, state="normal")

    def _release(self, event):
        if self.origin is None:
            return
        area = dragged_region(self.origin, self._point(event), self.bounds)
        self.origin = None
        l, t, r, b = area
        if r - l < 2 or b - t < 2:
            self.area = None
            self.canvas.itemconfigure(self.outline, state="hidden")
            self.canvas.itemconfigure(self.bright_id, state="hidden")
            self.canvas.itemconfigure("help", state="normal")
            return
        pixels = self.image.crop(self._relative(area)) if self.select_pixels else None
        self.close(area, pixels)

    def close(self, area=None, pixels=None, *, notify=True):
        if self.done:
            return
        self.done = True
        callback, self.callback = self.callback, None
        if self.start_job is not None:
            self.root.after_cancel(self.start_job)
            self.start_job = None
        d, self.window = self.window, None
        if d is not None:
            try:
                if self.paint_job is not None:
                    d.after_cancel(self.paint_job)
                if d.grab_current() is self.canvas:
                    self.canvas.grab_release()
                d.destroy()
            except tk.TclError:
                pass
        self.canvas = self.photo = self.highlight = self.image = None
        if notify and callback is not None:
            callback(area, pixels)


def pick_region(app, callback, *, point=None):
    """Return a cancellable overlay; deliver physical Win32 coordinates or None."""
    def selected(area, _pixels):
        if handle.error:
            app.info("Couldn't open region selection", str(handle.error))
        callback(area)
    handle = _Region(app, selected, False, point)
    return handle


def _bitmap_dib(image):
    with io.BytesIO() as output:
        image.convert("RGB").save(output, "BMP")
        return output.getvalue()[14:]


def copy_bitmap(image, owner):
    """Set CF_DIB on Windows with a real HWND and a bounded busy retry."""
    if not win.WINDOWS:
        raise OSError("Bitmap clipboard is available on Windows.")
    import pywintypes
    import win32clipboard

    payload = _bitmap_dib(image)
    hwnd = int(owner.winfo_id())
    for attempt in range(5):
        try:
            win32clipboard.OpenClipboard(hwnd)
            break
        except pywintypes.error as exc:
            if attempt == 4:
                raise OSError("The Windows clipboard is busy.") from exc
            time.sleep(.025)
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(8, payload)  # CF_DIB
    except pywintypes.error as exc:
        raise OSError("Windows didn't accept the screenshot on the clipboard.") from exc
    finally:
        win32clipboard.CloseClipboard()


def save_png(image, *, edited=False, folder=None, now=None):
    folder = Path(folder) if folder is not None else media_folder("pictures")
    folder.mkdir(parents=True, exist_ok=True)
    stem = timestamped_stem("FilesOrbit Edited Screenshot" if edited else "FilesOrbit Screenshot", now)
    fd, staging = tempfile.mkstemp(prefix=".fileorbit-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as path:
            image.save(path, format="PNG", compress_level=3)
        for _ in range(20):
            candidate = fresh_path(folder, stem, ".png")
            try:
                return publish_new(staging, candidate)
            except FileExistsError:
                continue
        raise OSError("Couldn't reserve a new screenshot name.")
    finally:
        Path(staging).unlink(missing_ok=True)


def begin_screenshot(app, *, point=None):
    """Start a snip after closing the palette; Escape never copies or saves."""
    def selected(area, image):
        if handle.error:
            app.info("Couldn't open Screenshot", str(handle.error))
        if area is None or image is None:
            return
        copied = False
        path = None
        problems = []
        try:
            copy_bitmap(image, app.root)
            copied = True
        except (OSError, ImportError) as exc:
            problems.append(f"Copy: {exc}")
        try:
            path = save_png(image)
        except OSError as exc:
            problems.append(f"Save: {exc}")
        _result(app, image, copied, path, problems, point)
    handle = _Region(app, selected, True, point)
    return handle


def _result(app, image, copied, path, problems, point):
    d = app.panel("Screenshot", 395, 142, point=point)
    px = dialog_chrome.scale_px(d)
    body = ttk.Frame(d, padding=(px(12), px(8)))
    body.pack(fill="both", expand=True)
    preview = image.copy()
    preview.thumbnail((px(81), px(64)), Image.Resampling.LANCZOS)
    thumbnail = ImageTk.PhotoImage(preview, master=d)

    def edit():
        start = point or (win.cursor() if win.WINDOWS else (d.winfo_rootx(), d.winfo_rooty()))
        d.destroy()
        ScreenshotEditor(app, image, point=start)

    thumb = ttk.Button(body, image=thumbnail, command=edit)
    thumb.image = thumbnail
    thumb.pack(side="left", anchor="n", padx=(0, px(12)))
    detail = ttk.Frame(body)
    detail.pack(side="left", fill="both", expand=True)
    status = ("Copied and saved to Pictures" if copied and path else
              "Saved to Pictures" if path else "Copied to clipboard" if copied else "Screenshot selected")
    ttk.Label(detail, text=status, style="OrbitMuted.TLabel", wraplength=px(230)).pack(anchor="w")
    if problems:
        ttk.Button(detail, text="View details", command=lambda: app.info("Screenshot", "\n".join(problems), owner=d)).pack(anchor="w", pady=(4, 0))
    ttk.Button(detail, text="Open editor", command=edit, style="OrbitPrimary.TButton").pack(anchor="w", pady=(px(7), 0))

    if win.WINDOWS:
        def dock():
            if not d.winfo_exists():
                return
            _, _, right, bottom, _ = win.workarea(*(point or win.cursor()), app.root)
            width, height = d.winfo_width(), d.winfo_height()
            win.place(d, width, height, right - width - px(24), bottom - height - px(24))
            chrome = getattr(d, "_fileorbit_chrome", None)
            if chrome:
                chrome.refresh()
        app.root.after(90, dock)


def ink(image, points, mode, color, width):
    """One undoable vector stroke; highlight uses a single uniform-opacity mask."""
    output = image.copy()
    width = max(1, width)
    radius = width / 2
    mask = Image.new("L", image.size)
    draw = ImageDraw.Draw(mask)
    alpha = 96 if mode == "Highlight" else 255
    if len(points) > 1:
        draw.line(points, fill=alpha, width=width, joint="curve")
    for x, y in (points[0], points[-1]):
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=alpha)
    output.paste(color, mask=mask)
    return output


class ScreenshotEditor:
    COLORS = {"Coral": "#ff654e", "Yellow": "#ffe16c", "Mint": "#66efbf",
              "White": "#ffffff", "Ink": "#17191c"}

    def __init__(self, app, original, *, point=None):
        self.app = app
        self.d = d = app.panel("Screenshot editor", 810, 570, point=point)
        self.image = original
        self.history = []
        self.redo = []
        self.points = None
        self.preview = None
        self.photo = None
        self.x = self.y = 0
        self.shown_w = self.shown_h = 1
        self.mode = tk.StringVar(d, "Pen")
        self.color = tk.StringVar(d, "Coral")
        px = dialog_chrome.scale_px(d)
        self.status = tk.StringVar(d, "Pen: draw on the screenshot. The original stays unchanged.")
        bar = ttk.Frame(d, padding=(px(11), px(7)))
        bar.pack(fill="x")
        for tool in ("Pen", "Highlight", "Crop"):
            ttk.Radiobutton(bar, text=tool, variable=self.mode, value=tool, command=self._mode).pack(side="left", padx=(0, 7))
        ttk.Combobox(bar, values=list(self.COLORS), textvariable=self.color, state="readonly",
                     width=7).pack(side="left", padx=2)
        self.undo_btn = ttk.Button(bar, text="Undo", command=self.undo)
        self.undo_btn.pack(side="left", padx=(8, 2))
        self.redo_btn = ttk.Button(bar, text="Redo", command=self._redo)
        self.redo_btn.pack(side="left", padx=2)
        top_status = ttk.Label(d, textvariable=self.status, style="OrbitMuted.TLabel",
                               padding=(px(12), px(4)), wraplength=px(630))
        top_status.pack(anchor="w")
        footer = ttk.Frame(d, padding=(px(11), px(8)))
        footer.pack(side="bottom", fill="x")
        ttk.Button(footer, text="Copy", command=self.copy).pack(side="right", padx=(7, 0))
        ttk.Button(footer, text="Save a copy", command=self.save, style="OrbitPrimary.TButton").pack(side="right")
        self.canvas = c = tk.Canvas(d, bg="#16171a", highlightthickness=0, bd=0, cursor="crosshair")
        c.pack(fill="both", expand=True, padx=px(12), pady=(0, px(2)))
        c.bind("<Configure>", lambda _e: self._render())
        c.bind("<ButtonPress-1>", self._press)
        c.bind("<B1-Motion>", self._motion)
        c.bind("<ButtonRelease-1>", self._release)
        for combo, action in (("<Control-z>", self.undo), ("<Control-y>", self._redo),
                              ("<Control-c>", self.copy), ("<Control-Shift-S>", self.save)):
            d.bind(combo, lambda _e, fn=action: self._accelerator(fn))
        self._controls()

    def _accelerator(self, action):
        action()
        return "break"

    def _controls(self):
        self.undo_btn.configure(state="normal" if self.history else "disabled")
        self.redo_btn.configure(state="normal" if self.redo else "disabled")

    def _render(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if min(w, h) < 3:
            return
        self.points = None
        ratio = min((w - 2) / self.image.width, (h - 2) / self.image.height, 1)
        self.shown_w = max(1, round(self.image.width * ratio))
        self.shown_h = max(1, round(self.image.height * ratio))
        self.x, self.y = (w - self.shown_w) // 2, (h - self.shown_h) // 2
        self.photo = ImageTk.PhotoImage(self.image.resize((self.shown_w, self.shown_h), Image.Resampling.LANCZOS), master=self.d)
        self.canvas.delete("all")
        self.canvas.create_image(self.x, self.y, image=self.photo, anchor="nw")
        self.preview = None

    def _mode(self):
        self.points = None
        self.canvas.delete("preview")
        mode = self.mode.get()
        if mode == "Highlight":
            self.color.set("Yellow")
        elif mode == "Pen":
            self.color.set("Coral")
        self.status.set({"Pen": "Draw on the screenshot.", "Highlight": "Drag to highlight without covering the text.",
                         "Crop": "Drag over the area you want to keep. Undo restores the previous image."}[mode])

    def _event(self, event):
        return (max(0, min(self.shown_w, event.x - self.x)) + self.x,
                max(0, min(self.shown_h, event.y - self.y)) + self.y)

    def _pixels(self, point, edge=False):
        x, y = point
        iw, ih = self.image.size
        return (max(0, min(iw - (not edge), round((x - self.x) * iw / self.shown_w))),
                max(0, min(ih - (not edge), round((y - self.y) * ih / self.shown_h))))

    def _press(self, event):
        if not (self.x <= event.x < self.x + self.shown_w and self.y <= event.y < self.y + self.shown_h):
            return
        self.points = [(event.x, event.y)]
        if self.mode.get() == "Crop":
            self.preview = self.canvas.create_rectangle(event.x, event.y, event.x, event.y,
                                                        outline="#ffffff", dash=(4, 3), width=2, tags="preview")

    def _motion(self, event):
        if self.points is None:
            return
        point = self._event(event)
        mode = self.mode.get()
        if mode == "Crop":
            if self.preview is not None:
                self.canvas.coords(self.preview, *self.points[0], *point)
        elif point != self.points[-1] and len(self.points) < 6000:
            self.canvas.create_line(*self.points[-1], *point, fill=self.COLORS[self.color.get()],
                                    width=14 if mode == "Highlight" else 3,
                                    stipple="gray50" if mode == "Highlight" else "", capstyle="round", tags="preview")
            self.points.append(point)

    def _release(self, event):
        if self.points is None:
            return
        points, self.points = self.points, None
        last = self._event(event)
        mode = self.mode.get()
        self.canvas.delete("preview")
        if mode == "Crop":
            start = self._pixels(points[0], edge=True)
            end = self._pixels(last, edge=True)
            box = dragged_region(start, end, (0, 0, *self.image.size))
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:
                return
            revised = self.image.crop(box)
        else:
            points.append(last)
            # Maintain roughly the same apparent stroke width in the editor preview.
            width = round((14 if mode == "Highlight" else 3) * self.image.width / self.shown_w)
            revised = ink(self.image, [self._pixels(p) for p in points], mode, self.COLORS[self.color.get()], width)
        self.history.append(self.image)
        self.redo.clear()
        while len(self.history) > 1 and (len(self.history) > 8 or sum(i.width * i.height * 3 for i in self.history) > 128_000_000):
            del self.history[0]
        self.image = revised
        self._render()
        self._controls()

    def undo(self):
        if self.history:
            self.redo.append(self.image)
            self.image = self.history.pop()
            self._render()
            self._controls()

    def _redo(self):
        if self.redo:
            self.history.append(self.image)
            self.image = self.redo.pop()
            self._render()
            self._controls()

    def copy(self):
        try:
            copy_bitmap(self.image, self.d)
            self.status.set("Edited screenshot copied to clipboard.")
        except (OSError, ImportError) as exc:
            self.status.set(str(exc))

    def save(self):
        try:
            path = save_png(self.image, edited=True)
            self.status.set(f"Saved in Pictures: {path.name}")
        except OSError as exc:
            self.status.set(f"Couldn't save a copy: {exc}")
