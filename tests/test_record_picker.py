"""Recording source picker tests on a synthetic, isolated GUI surface."""
import io
import os
from pathlib import Path
import time
import tkinter as tk
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw, ImageGrab
from fileorbit import dialog_chrome, screen_record, screen_shot
from fileorbit.record_preview import fit_size, mode_icon, preview_child, preview_frame
from fileorbit.record_windows import Source


def fixture_image(size=(1024, 768)):
    image = Image.new('RGB', size, '#193A55')
    d = ImageDraw.Draw(image)
    d.rectangle((45, 42, max(50, size[0]-45), max(50, size[1]-60)), fill='#2C5875', outline='#90A9B9', width=3)
    d.rectangle((90, 170, max(100, size[0]-110), max(175, size[1]-160)), fill='#387A72')
    d.rectangle((110, 200, max(120, size[0]-150), max(205, size[1]-210)), fill='#244643')
    d.text((115, 115), 'FILE ORBIT   /   SYNTHETIC PREVIEW TEST', fill='#FFFFFF')
    d.text((125, 245), 'No personal desktop content', fill='#D1E8DF')
    return image


class ImageTests(TestCase):
    def test_preserves_aspect_ratio_and_never_expands_source(self):
        self.assertEqual(fit_size((1920, 1080), (560, 300)), (533, 300))
        self.assertEqual(fit_size((300, 600), (400, 400)), (200, 400))
        self.assertEqual(fit_size((100, 30), (400, 400)), (100, 30))

    def test_icons_are_distinct_and_scale_with_transparency(self):
        icons = [mode_icon(name, 20, '#FFFFFF') for name in ('display', 'region', 'window')]
        self.assertEqual(len({i.tobytes() for i in icons}), 3)
        for im in icons:
            self.assertEqual(im.size, (20,20))
            self.assertEqual(im.getpixel((0,0))[3], 0)

    def test_preview_calls_provider_once_and_shrinks_before_return(self):
        source = Source('window', ' synthetic', (0,0,1280,720), 5, 6, 7)
        provider = Mock()
        grabber = Mock()
        provider.return_value = grabber
        grabber.frame.return_value = fixture_image((1280,720))
        im = preview_frame(source, 90, api_factory=lambda: 'fake native', grabber_factory=provider)
        provider.assert_called_once_with('fake native', source, 90)
        grabber.frame.assert_called_once()
        grabber.close.assert_called_once()
        self.assertEqual(im.size,(920,518))

    def test_select_only_provider_failure_has_no_desktop_fallback(self):
        source = Source('window', ' synthetic', (0,0,1280,720), 5, 6, 7)
        conn = Mock()
        with patch('fileorbit.record_preview.preview_frame',side_effect=OSError('preview blocked')) as provider:
            preview_child(conn,source,90)
        provider.assert_called_once_with(source,90)
        conn.send.assert_called_once_with((False,'preview blocked'))
        conn.close.assert_called_once()

    def test_preview_worker_transmits_one_image_as_in_memory_bytes(self):
        source = Source('window','test', (0,0,360,240), 1,2,3)
        conn = Mock()
        with patch('fileorbit.record_preview.preview_frame',return_value=fixture_image((360,240))):
            preview_child(conn,source,90)
        conn.send.assert_called_once()
        ok, payload = conn.send.call_args.args[0]
        self.assertTrue(ok)
        with Image.open(io.BytesIO(payload)) as image:
            self.assertEqual(image.size,(360,240))


class FakeAPI:
    monitor = ((0,0,1024,768),(0,0,1024,740),True)
    target = Source('window', 'Synthetic fixture window', (34,65,434,335), 37, 15, 18)
    def monitors(self):
        return [self.monitor]
    def windows(self):
        return [self.target]
    def bounds(self, _hwnd):
        return self.target.bounds
    def owner(self, _hwnd):
        return (self.target.pid, self.target.tid)
    def is_capturable(self, _hwnd):
        return True


@skipUnless(os.environ.get('DISPLAY') or os.name=='nt', 'Tk display not available')
class PickerUI(TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.ui_font = dialog_chrome.style(self.root)
        self.rec = None
        self.addCleanup(self.cleanup)

    def panel(self, title, w=670, h=495, **_kwargs):
        d = tk.Toplevel(self.root, bg=dialog_chrome.PANEL)
        d.title(title)
        d.geometry(f'{w}x{h}+155+100')
        dialog_chrome.install_caption(d, title)
        return d

    def info(self, title, text, owner=None):
        self.fail(f'{title}: {text}')

    def cleanup(self):
        if self.rec:
            self.rec.close()
        self.root.update()
        self.root.destroy()

    def drain(self, seconds=0):
        end = time.monotonic()+seconds
        while True:
            self.root.update()
            if time.monotonic() >= end:
                return
            time.sleep(.012)

    def create(self):
        with patch.object(screen_record.win,'WINDOWS',True), patch.object(screen_record,'Windows',FakeAPI):
            self.rec = screen_record.begin_recording(self)
        return self.rec

    def save_synthetic_evidence(self, name, widget=None):
        location = os.getenv('FILEORBIT_RECORDING_TEST_EVIDENCE')
        if not location:
            return
        if widget is not None:
            r = (widget.winfo_rootx(), widget.winfo_rooty(),
                 widget.winfo_rootx()+widget.winfo_width(), widget.winfo_rooty()+widget.winfo_height())
        else:
            r = None
        ImageGrab.grab(bbox=r).save(Path(location)/name)

    def test_display_preview_does_not_record_or_show_picker_in_its_frame(self):
        r = self.create()
        self.assertEqual([b['text'].strip() for b in r.mode_buttons], ['Full display','Screen area','App window'])
        self.assertFalse(r.active)
        def capture(source, _pid):
            self.assertEqual(source.kind, 'monitor')
            self.assertEqual(r.dialog.state(),'withdrawn')
            return fixture_image()
        with patch.object(screen_record,'preview_frame',side_effect=capture) as snap, patch.object(r,'start_worker') as writer:
            self.drain(.33)
            snap.assert_called_once()
            writer.assert_not_called()
        self.assertEqual(r.dialog.state(),'normal')
        self.assertIsNotNone(r.preview_image)
        self.assertIn('1,024 × 768 px', r.size_text.get())
        self.assertFalse(r.active)
        self.assertIsNone(r.temp)
        self.save_synthetic_evidence('full-display-preview.png', r.dialog)

    def test_real_drag_reselect_clear_and_independent_start(self):
        r = self.create()
        r.set_mode(1)
        self.assertTrue(r.start_button.instate(['disabled']))
        with patch.object(screen_shot,'_desktop',return_value=((0,0,1024,768),fixture_image())):
            for count, (px,py) in enumerate(((435,340),(536,382)), 1):
                r.select_region()
                self.drain(.35)
                overlay = r.region_picker
                c = overlay.canvas
                c.event_generate('<ButtonPress-1>', x=105,y=110, rootx=105,rooty=110)
                c.event_generate('<B1-Motion>', x=px,y=py, rootx=px,rooty=py)
                self.drain(.07)
                self.assertEqual(c.itemcget(overlay.measure,'text'), f'{px-105:,} × {py-110:,} px')
                self.assertEqual(c.itemcget(overlay.outline,'state'),'normal')
                if count == 2:
                    self.save_synthetic_evidence('region-live-outline.png')
                c.event_generate('<ButtonRelease-1>', x=px,y=py, rootx=px,rooty=py)
                self.drain()
                self.assertEqual(r.region,(105,110,px,py))
                self.assertIsNotNone(r.preview_image)
                self.assertIsNone(r.temp)
                self.assertFalse(r.active)
                self.assertTrue(r.start_button.instate(['!disabled']))
            self.save_synthetic_evidence('region-preview.png', r.dialog)
            r.clear_region()
            self.assertIsNone(r.preview_image)
            self.assertTrue(r.start_button.instate(['disabled']))

    def test_window_selection_is_targeted_and_visual_when_provider_returns_pixels(self):
        r = self.create()
        r.set_mode(2)
        self.assertTrue(r.start_button.instate(['disabled']))
        r.selection.current(0)
        payload = io.BytesIO()
        fixture_image((400,270)).save(payload,'JPEG')
        def child_result(source):
            self.assertEqual(source,FakeAPI.target)
            r.preview_pipe = Mock()
            r.preview_pipe.poll.return_value = True
            r.preview_pipe.recv.return_value = True, payload.getvalue()
            r.preview_process = Mock()
            r.preview_process.pid = None
            r._poll_preview()
        with patch.object(r,'_window_preview',side_effect=child_result), patch.object(screen_record,'preview_frame') as desktop:
            r.selection.event_generate('<<ComboboxSelected>>')
            self.drain()
            desktop.assert_not_called()
        self.assertFalse(r.active)
        self.assertIsNotNone(r.preview_image)
        self.assertEqual(r.preview_image.size,(400,270))
        self.assertIn('400 × 270 px', r.size_text.get())
        self.assertTrue(r.start_button.instate(['!disabled']))
        self.save_synthetic_evidence('app-window-preview-fixture.png', r.dialog)
