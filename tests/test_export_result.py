import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from PIL import Image

from fileorbit import dialog_chrome, export_result
from fileorbit.app import App


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class ResultDataTests(unittest.TestCase):
    def test_multi_status_does_not_hide_worker_failures(self):
        data = [('path/converted.jpg', True), ('input.png: file data is damaged', False)]
        rows = export_result.result_rows(data)
        self.assertEqual(rows, [('path/converted.jpg', True), ('input.png: file data is damaged', False)])
        self.assertEqual(export_result.summary(rows),
                         ('Export finished with issues', '1 file saved  ·  1 failed', 'warning'))
        self.assertEqual(export_result.summary([])[0], 'Export not completed')

    def test_glyphs_use_transparent_antialiased_pixels(self):
        for icon in ('success', 'warning', 'file', 'open', 'folder'):
            image = export_result.glyph(icon, 31)
            self.assertEqual(image.size, (31,31))
            levels = image.getchannel('A').tobytes()
            self.assertIn(0, levels)
            self.assertIn(255, levels)
            self.assertTrue(any(10 < a < 240 for a in levels))


@unittest.skipUnless(os.environ.get('FILEORBIT_TEST_RECEIPT_UI'),
                     'requires an interactive display or virtual X11')
class ReceiptUITests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.app = App(self.root)
        self.app.ui_font = dialog_chrome.style(self.root)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        def close():
            if self.app.inbox:
                self.app.inbox.close()
            if self.app.preview_lane:
                self.app.preview_lane.close()
            if self.app.tray:
                self.app.tray.stop()
            for token in self.root.tk.splitlist(self.root.tk.call('after','info')):
                self.root.after_cancel(token)
            self.root.destroy()
        self.addCleanup(close)

    def wait_title(self, name, timeout=12):
        start = time.monotonic()
        while time.monotonic()-start < timeout:
            self.root.update()
            for window in self.root.winfo_children():
                if isinstance(window, tk.Toplevel) and window.title() == name and window.winfo_ismapped():
                    return window
            time.sleep(.02)
        self.fail(f'Timeout waiting for {name}')

    def click(self, dialog, txt):
        button = next(w for w in descendants(dialog) if isinstance(w,ttk.Button) and w.cget('text')==txt)
        button.invoke()
        self.root.update()

    def test_complete_real_job_receipt_filename_actions_and_escape(self):
        temp=Path(self.tmp.name)
        original = temp/'coastal-view.png'
        out = temp/'coastal-view.jpg'
        Image.new('RGB',(115,90),(28,71,95)).save(original)
        with patch.object(export_result.win,'workarea',return_value=(0,0,1280,820,1.0)):
            self.app.export('convert',(str(original),str(out)))
            d = self.wait_title('Export complete  ·  FilesOrbit')
        with Image.open(out) as decoded:
            self.assertEqual(decoded.size,(115,90))
            self.assertEqual(decoded.format,'JPEG')
        entry = next(w for w in descendants(d) if isinstance(w,ttk.Entry))
        self.assertEqual(entry.get(),'coastal-view.jpg')
        self.assertEqual((d.winfo_width(), d.winfo_height())[0],378)
        self.assertLess(d.winfo_height(),195)
        print(f'Live conversion result @100%: {d.winfo_width()} × {d.winfo_height()} content px; full Tk window rendered.')
        evidence = os.environ.get('FILEORBIT_RECEIPT_SCREENSHOT')
        if evidence:
            from PIL import ImageGrab
            x,y = d.winfo_rootx(),d.winfo_rooty()
            bbox=x,y,x+d.winfo_width(),y+d.winfo_height()
            ImageGrab.grab(bbox=bbox,xdisplay=os.environ.get('DISPLAY')).save(evidence)
        with patch.object(export_result,'open_target') as launch, patch.object(self.app,'info') as notice:
            self.click(d,'Open')
            launch.assert_called_once_with(out)
            launch.reset_mock()
            self.click(d,'Show in folder')
            launch.assert_called_once_with(temp)
            out.unlink()
            launch.reset_mock()
            self.click(d,'Open')
            launch.assert_not_called()
            notice.assert_called_once()
            self.assertIn('moved or deleted',notice.call_args.args[1])
        d.focus_force()
        d.event_generate('<Escape>')
        self.root.update()
        self.assertFalse(d.winfo_exists())

    def wait_context(self,previous=None,timeout=12):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            self.root.update()
            ctx=self.app.context
            if ctx is not None and ctx is not previous:
                if export_result.win.WINDOWS:
                    # A native test must see a rendered layered wheel, not a
                    # creation failure that silently fell back to the list.
                    if ctx.layer and ctx.layer.shown:
                        return ctx
                elif ctx.picker and ctx.picker.winfo_viewable():
                    return ctx
            time.sleep(.02)
        self.fail('FileOrbit did not reopen the selection after export')

    def test_pdf_export_and_receipt_does_not_block_reopening_fileorbit(self):
        from pypdf import PdfReader
        temp=Path(self.tmp.name)
        original=temp/'reopen-source.png'
        output=temp/'reopen-result.pdf'
        Image.new('RGBA',(120,90),(37,76,192,148)).save(original)
        request=([str(original)],(360,280),0,None)
        self.app.conf.update({'motion':False,'list':False})
        # Keep all clicks in this test, not any concurrent installed mailbox.
        self.app.spool=None
        self.app.requests.append(request)
        self.app.expedite()
        first=self.wait_context()
        with patch.object(self.app,'save_as',return_value=str(output)):
            first.act('To PDF')
            receipt=self.wait_title('Export complete  ·  FilesOrbit')
        self.assertTrue(first.closed)
        self.assertIsNone(self.app.context)
        self.assertEqual(len(PdfReader(output).pages),1)

        # Accept an Explorer selection already pending when the receipt closes,
        # then another ordinary click after the second wheel is dismissed.
        self.app.requests.append(request)
        self.app.expedite()
        self.click(receipt,'Done')
        self.assertFalse(receipt.winfo_exists())
        reopened=self.wait_context(previous=first)
        self.assertIn('To PDF',reopened.actions)
        reopened.close()
        self.app.requests.append(request)
        self.app.expedite()
        again=self.wait_context(previous=reopened)
        again.close()
        self.assertIsNone(self.app.context)

    def test_fractional_scaling_partial_success_and_done(self):
        temp=Path(self.tmp.name)
        result=temp/'receipt.pdf'
        result.write_bytes(b'%PDF') # Open action routing only; conversion is covered above.
        value=[(str(result),True),('picture.png: damaged data',False)]
        for scale in (1.25,1.5,1.75,2):
            with self.subTest(scale=scale), patch.object(export_result.win,'workarea',
                                              return_value=(0,0,1280,820,scale)):
                d=export_result.show(self.app,value)
                self.root.update()
                self.assertEqual(d.winfo_width(),round(378*scale))
                self.assertLess(d.winfo_height()/scale,220)
                self.assertLessEqual(d.winfo_reqwidth(),d.winfo_width())
                print(f'Live mixed-result @ {scale:.0%}: {d.winfo_width()} × {d.winfo_height()} content px.')
                with patch.object(export_result,'open_target') as launch:
                    l=next(w for w in descendants(d) if isinstance(w,tk.Listbox))
                    self.assertIn('picture.png: damaged data',l.get(1))
                    l.selection_set(1)
                    self.click(d,'Open')
                    launch.assert_called_once_with(result)
                self.click(d,'Done')
                self.assertFalse(d.winfo_exists())
