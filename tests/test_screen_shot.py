from datetime import datetime
import io
import os
from pathlib import Path
import struct
import sys
import tempfile
import time
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from fileorbit import screen_shot as snip


class ScreenshotDataTests(unittest.TestCase):
    def test_drag_across_negative_virtual_desktop_origin_in_both_directions(self):
        bounds = (-1920, -320, 2560, 1440)
        for start, end in [((-2010, 101), (350, -401)), ((350, -401), (-2010, 101))]:
            self.assertEqual(snip.dragged_region(start, end, bounds), (-1920, -320, 350, 101))

    def test_auto_save_uses_pictures_and_does_not_replace_or_leave_temps(self):
        when = datetime(2026, 12, 18, 12, 30, 5)
        original = Image.new("RGB", (14, 11), (140, 60, 80))
        other = Image.new("RGB", (4, 8), "green")
        with tempfile.TemporaryDirectory() as tmp:
            pictures = Path(tmp) / "Pictures"
            with patch.object(snip, "media_folder", return_value=pictures) as known:
                first = snip.save_png(original, now=when)
                second = snip.save_png(other, now=when)
                edited = snip.save_png(other, now=when, edited=True)
            self.assertEqual([call.args for call in known.call_args_list], [("pictures",)] * 3)
            self.assertEqual(first.name, "FilesOrbit Screenshot 2026-12-18 12-30-05.png")
            self.assertEqual(second.name, "FilesOrbit Screenshot 2026-12-18 12-30-05 (2).png")
            self.assertTrue(edited.name.startswith("FilesOrbit Edited Screenshot"))
            self.assertEqual(set(pictures.iterdir()), {first, second, edited})
            with Image.open(first) as saved:
                self.assertEqual(saved.size, original.size)
                self.assertEqual(saved.getpixel((0, 0)), original.getpixel((0, 0)))

    def test_save_collision_is_retried_and_failure_cleans_staging(self):
        image = Image.new("RGB", (5, 5), "coral")
        when = datetime(2026, 12, 18)
        with tempfile.TemporaryDirectory() as tmp:
            original_publish = snip.publish_new
            def race(before, after):
                if not after.stem.endswith("(2)"):
                    after.write_bytes(b"other capture")
                return original_publish(before, after)
            with patch.object(snip, "publish_new", side_effect=race):
                out = snip.save_png(image, now=when, folder=tmp)
            self.assertTrue(out.stem.endswith("(2)"))
            self.assertEqual((Path(tmp) / "FilesOrbit Screenshot 2026-12-18 00-00-00.png").read_bytes(), b"other capture")
            with patch.object(snip, "publish_new", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(OSError, "disk full"):
                    snip.save_png(image, folder=tmp)
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

    def test_bitmap_clipboard_uses_cf_dib_and_valid_owner(self):
        image = Image.new("RGB", (17, 13), (125, 40, 255))
        dib = snip._bitmap_dib(image)
        self.assertEqual(struct.unpack("<IiiHH", dib[:16]), (40, 17, 13, 1, 24))
        bmp_header = struct.pack("<2sIHHI", b"BM", len(dib) + 14, 0, 0, 54)
        with Image.open(io.BytesIO(bmp_header + dib)) as decoded:
            self.assertEqual(decoded.getpixel((6, 4)), (125, 40, 255))
        calls = []
        clipboard = SimpleNamespace(
            OpenClipboard=lambda hwnd: calls.append(("open", hwnd)),
            EmptyClipboard=lambda: calls.append(("empty",)),
            SetClipboardData=lambda fmt, data: calls.append(("set", fmt, data)),
            CloseClipboard=lambda: calls.append(("close",)),
        )
        with (patch.object(snip.win, "WINDOWS", True),
              patch.dict(sys.modules, {"pywintypes": SimpleNamespace(error=RuntimeError), "win32clipboard": clipboard})):
            snip.copy_bitmap(image, SimpleNamespace(winfo_id=lambda: 733))
        self.assertEqual(calls, [("open", 733), ("empty",), ("set", 8, dib), ("close",)])

    def test_ink_preserves_original_and_highlight_is_uniform_for_crossing_strokes(self):
        image = Image.new("RGB", (30, 30), "white")
        pen = snip.ink(image, [(3, 2), (18, 2)], "Pen", "#ff0000", 3)
        self.assertEqual(pen.getpixel((8, 2)), (255, 0, 0))
        high = snip.ink(image, [(2, 14), (25, 14), (15, 4), (15, 24)], "Highlight", "#ffff00", 2)
        self.assertEqual(high.getpixel((15, 14)), high.getpixel((10, 14)))
        self.assertEqual(high.getpixel((10, 14)), (255, 255, 159))
        self.assertEqual(image.getpixel((15, 14)), (255, 255, 255))


@unittest.skipUnless(os.environ.get("FILEORBIT_TEST_RECEIPT_UI"), "requires native Tk or Xvfb")
class ScreenshotFlowTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.app = SimpleNamespace(root=self.root, info=lambda *_a, **_kw: None, panel=self.panel)

    def panel(self, _title, width, height, **_options):
        d = tk.Toplevel(self.root)
        d.geometry(f"{width}x{height}+10+10")
        return d

    def drain(self, delay=.0):
        deadline = time.monotonic() + delay
        while True:
            self.root.update()
            if time.monotonic() >= deadline:
                return
            time.sleep(.015)

    def test_escape_no_clipboard_or_file_then_real_drag_preview_save_and_crop(self):
        bounds = (0, 0, 320, 240)
        source = Image.new("RGB", (320, 240), (90, 130, 170))
        source.putpixel((16, 23), (248, 210, 6))
        clipboard = []
        with tempfile.TemporaryDirectory() as tmp:
            pictures = Path(tmp) / "Pictures"
            with (patch.object(snip, "_desktop", side_effect=lambda _r: (bounds, source.copy())),
                  patch.object(snip.win, "WINDOWS", False),
                  patch.object(snip, "media_folder", return_value=pictures),
                  patch.object(snip, "copy_bitmap", side_effect=lambda image, _owner: clipboard.append(image.copy()))):
                cancel = snip.begin_screenshot(self.app, point=(160, 120))
                self.drain(.2)
                self.assertTrue(cancel.window.winfo_ismapped())
                cancel.canvas.event_generate("<Escape>")
                self.drain(.05)
                self.assertTrue(cancel.done)
                self.assertFalse(pictures.exists())
                self.assertEqual(clipboard, [])
                assert self.root.grab_current() is None
                handle = snip.begin_screenshot(self.app, point=(160, 120))
                self.drain(.2)
                handle.canvas.event_generate("<ButtonPress-1>", x=16, y=23)
                handle.canvas.event_generate("<B1-Motion>", x=135, y=144)
                self.drain(.08)
                self.assertIsNotNone(handle.highlight)
                handle.canvas.event_generate("<ButtonRelease-1>", x=135, y=144)
                self.drain()
                self.assertTrue(handle.done)
                self.assertIsNone(self.root.grab_current())
                initial = list(pictures.glob("*.png"))
                self.assertEqual(len(initial), 1)
                self.assertEqual(clipboard[0].size, (119, 121))
                self.assertEqual(clipboard[0].getpixel((0, 0)), (248, 210, 6))
                with Image.open(initial[0]) as saved:
                    self.assertEqual(saved.tobytes(), clipboard[0].tobytes())
                toast, = self.root.winfo_children()
                edit = next(w for w in _widgets(toast) if w.winfo_class() == "TButton" and w["text"] == "Open editor")
                edit.invoke()
                self.drain()
                d, = self.root.winfo_children()
                c = next(w for w in _widgets(d) if w.winfo_class() == "Canvas")
                crop = next(w for w in _widgets(d) if w.winfo_class() == "TRadiobutton" and w["text"] == "Crop")
                crop.invoke()
                cx, cy, _, _ = c.bbox("all")
                c.event_generate("<ButtonPress-1>", x=cx + 8, y=cy + 11)
                c.event_generate("<B1-Motion>", x=cx + 64, y=cy + 62)
                c.event_generate("<ButtonRelease-1>", x=cx + 64, y=cy + 62)
                self.drain()
                def click(label):
                    next(w for w in _widgets(d) if w.winfo_class() == "TButton" and w["text"] == label).invoke()
                click("Copy")
                self.assertEqual(clipboard[-1].size, (56, 51))
                click("Undo")
                click("Copy")
                self.assertEqual(clipboard[-1].size, (119, 121))
                click("Redo")
                click("Save a copy")
                edited, = list(pictures.glob("FilesOrbit Edited*.png"))
                with Image.open(edited) as saved:
                    self.assertEqual(saved.size, (56, 51))
                with Image.open(initial[0]) as saved:
                    self.assertEqual(saved.size, (119, 121))

    def test_recorder_region_only_passes_physical_rectangle(self):
        source = Image.new("RGB", (300, 200), "white")
        events = []
        with (patch.object(snip, "_desktop", return_value=((0, 0, 300, 200), source)),
              patch.object(snip.win, "WINDOWS", False),
              patch.object(snip, "copy_bitmap") as clipboard, patch.object(snip, "save_png") as save):
            handle = snip.pick_region(self.app, events.append, point=(150, 100))
            self.drain(.2)
            handle.canvas.event_generate("<ButtonPress-1>", x=100, y=140)
            handle.canvas.event_generate("<B1-Motion>", x=48, y=93)
            handle.canvas.event_generate("<ButtonRelease-1>", x=48, y=93)
            self.assertEqual(events, [(48, 93, 100, 140)])
            clipboard.assert_not_called()
            save.assert_not_called()


def _widgets(parent):
    for item in parent.winfo_children():
        yield item
        yield from _widgets(item)
