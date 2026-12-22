import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from PIL import Image
from pypdf import PdfWriter

from fileorbit import dialog_chrome
from fileorbit.app import App, NAME


def widgets(parent, cls, **opts):
    for child in parent.winfo_children():
        if isinstance(child, cls) and all(child.cget(k) == v for k,v in opts.items()):
            yield child
        yield from widgets(child,cls,**opts)


class DialogThemeDataTests(unittest.TestCase):
    def test_rounding_gradients_and_icons_at_fractional_dpi(self):
        for dpi in (1,1.25,1.5,1.75,2):
            with self.subTest(dpi=dpi):
                px = lambda x: round(x*dpi)
                side = px(32)
                tone, edge = dialog_chrome.PRIMARY_SURFACES[0]
                face = dialog_chrome.rounded_surface(side,tone,edge,px(9),px(1))
                self.assertEqual(face.getpixel((0,0))[3],0)
                self.assertEqual(face.getpixel((side//2,side//2))[3],255)
                self.assertNotEqual(face.getpixel((side//2,px(4))),
                                    face.getpixel((side//2,side-px(4))))
                for mark in ('close','chevron','orbit'):
                    alpha=dialog_chrome.icon(mark,px(24),px(24)).getchannel('A').tobytes()
                    self.assertIn(0,alpha)
                    self.assertTrue(any(10 < a < 240 for a in alpha))


@unittest.skipUnless(os.environ.get('FILEORBIT_TEST_RECEIPT_UI'),
                     'requires an interactive display or virtual X11')
class DialogThemeUITests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk()
        self.app=App(self.root)
        self.app.spool=None  # Do not consume any real Explorer requests.
        self.app.modern_panels=True
        self.app.ui_font=dialog_chrome.style(self.root)
        self.addCleanup(lambda:self.app.exit(force=True))
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def window(self,title,timeout=10):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            self.root.update()
            for d in widgets(self.root,tk.Toplevel):
                if d.title()==title+'  ·  '+NAME and d.winfo_ismapped():
                    return d
            time.sleep(.015)
        self.fail(f'Modal did not appear: {title}')

    def screenshot(self, name, d):
        folder=os.environ.get('FILEORBIT_DIALOG_SCREENSHOTS')
        if folder:
            from PIL import ImageGrab
            x,y=d.winfo_rootx(),d.winfo_rooty()
            box=x,y,x+d.winfo_width(),y+d.winfo_height()
            ImageGrab.grab(bbox=box,xdisplay=os.environ.get('DISPLAY')).save(Path(folder)/name)

    def click(self, button):
        for event in ('<ButtonPress-1>','<ButtonRelease-1>'):
            button.event_generate(event,x=button.winfo_width()//2,y=button.winfo_height()//2)
        self.root.update()

    def test_close_icon_and_escape_reuse_custom_close_protocol(self):
        for mode in ('click','return','escape'):
            with self.subTest(mode=mode):
                d=self.app.panel('Close test',370,130)
                close_calls=[]
                def close():
                    close_calls.append(True)
                    d.destroy()
                d.protocol('WM_DELETE_WINDOW',close)
                self.root.update()
                button=next(widgets(d,ttk.Button,text='Close'))
                self.assertEqual(str(button.cget('compound')),'image')
                self.assertGreaterEqual(button.winfo_width(),22)
                self.assertIsNotNone(d.tk.call('tk_focusNext',d._w))
                if mode=='click':
                    self.click(button)
                else:
                    button.focus_force()
                    self.root.update()
                    button.event_generate('<Return>' if mode=='return' else '<Escape>')
                self.assertEqual(close_calls,[True])
                self.assertFalse(d.winfo_exists())

    def test_themed_dropdown_keyboard_mouse_and_real_pdf_export(self):
        original=Path(self.tmp.name)/'Field guide.pdf'
        output=Path(self.tmp.name)/'Field guide - page 1.jpg'
        writer=PdfWriter()
        writer.add_blank_page(144,144)
        with original.open('wb') as stream:
            writer.write(stream)
        self.app.choose('To Images',[str(original)],(600,400))
        d=self.window('To Images')
        format_,dpi=tuple(widgets(d,ttk.Combobox))
        self.assertEqual(str(format_.cget('state')),'readonly')
        self.assertEqual(str(dpi.cget('state')),'normal')
        self.assertEqual((format_.get(),dpi.get()),('PNG','150'))
        format_.focus_force()
        self.root.update()
        format_.event_generate('<Down>')
        self.root.update()
        menu=d.tk.call('ttk::combobox::PopdownWindow',format_._w)
        listing=menu+'.f.l'
        self.assertTrue(d.tk.call('winfo','ismapped',menu))
        self.assertEqual(str(d.tk.call(listing,'cget','-background')),dialog_chrome.CARD)
        self.screenshot('File-Orbit-028-modal-dropdown.png',d)
        d.tk.call('event','generate',listing,'<Down>')
        d.tk.call('event','generate',listing,'<Return>')
        self.root.update()
        self.assertFalse(d.tk.call('winfo','ismapped',menu))
        self.assertEqual(format_.get(),'JPG')
        format_.event_generate('<ButtonPress-1>',x=format_.winfo_width()-10,
                               y=format_.winfo_height()//2)
        self.root.update()
        self.assertTrue(d.tk.call('winfo','ismapped',menu))
        d.tk.call('event','generate',listing,'<Escape>')
        self.root.update()
        self.assertFalse(d.tk.call('winfo','ismapped',menu))
        self.assertEqual(format_.get(),'JPG')
        self.assertTrue(d.winfo_exists())  # Escape dismisses a dropdown before a form.
        dpi.delete(0,'end')
        dpi.insert(0,'180')
        save=next(widgets(d,ttk.Button,text='Save'))
        deadline=time.monotonic()+8
        while save.instate(('disabled',)) and time.monotonic()<deadline:
            self.root.update()
            time.sleep(.015)
        self.assertFalse(save.instate(('disabled',)))
        self.root.update()
        self.assertTrue(save.winfo_viewable())
        self.assertGreaterEqual(save.winfo_height(),26)
        self.assertLessEqual(save.winfo_rooty()+save.winfo_height(),
                             d.winfo_rooty()+d.winfo_height()-4)
        self.screenshot('File-Orbit-028-modal-export.png',d)
        with patch.object(self.app,'save_as',return_value=str(output)):
            self.click(save)
            receipt=self.window('Export complete')
        with Image.open(output) as decoded:
            self.assertEqual(decoded.format,'JPEG')
            self.assertEqual(decoded.size,(360,360))
        self.screenshot('File-Orbit-028-modal-receipt.png',receipt)
        self.click(next(widgets(receipt,ttk.Button,text='Close')))
        self.assertFalse(receipt.winfo_exists())
        self.assertTrue(d.winfo_exists())
