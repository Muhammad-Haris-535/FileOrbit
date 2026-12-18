"""OCR parsing, geometry and real interactive reader/clipboard regressions."""
import os
from pathlib import Path
import shutil
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest

from PIL import Image

from fileorbit import jobs
from fileorbit.app import App
from fileorbit.text_ocr import lines_for, select_words, tsv_words


FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'ocr'
ENGINE = os.getenv('FILEORBIT_TEST_OCR') or shutil.which('tesseract')


class TextGeometryTests(unittest.TestCase):
    def test_parse_preserve_reading_order_and_drag_in_both_directions(self):
        data = '''5\t1\t1\t1\t1\t1\t10\t10\t30\t10\t93.0\tPick
5\t1\t1\t1\t1\t2\t50\t10\t40\t10\t92.0\tonly
5\t1\t1\t1\t2\t1\t20\t35\t40\t10\t94.1\tthese
5\t1\t1\t1\t2\t2\t70\t35\t20\t10\t93.0\twords
5\t1\t2\t1\t1\t1\t12\t55\t25\t10\t90.0\tاردو
5\t1\t2\t1\t1\t2\t95\t55\t22\t10\t90.0\tOutside
4\t1\t1\t1\t3\t0\t12\t69\t25\t10\t-1\tGroup
5\t1\t2\t1\t1\t2\t12\tbad\t22\t10\t90.0\tMalformed'''
        words = tsv_words(data.encode('utf-8'), (100, 100))
        self.assertEqual(lines_for(words), 'Pick only\nthese words\n\nاردو')
        self.assertEqual(lines_for(words, select_words(words, (.2, .13))), 'Pick')
        self.assertEqual(lines_for(words, select_words(words, (.91, .49), (.09, .10))),
                         'Pick only\nthese words')
        self.assertEqual(select_words(words, (.99, .99)), ())
        self.assertEqual(lines_for(words, ()), '')


@unittest.skipUnless(ENGINE and Path(ENGINE).is_file(), 'set FILEORBIT_TEST_OCR or install an English Tesseract')
class RealRecognitionTests(unittest.TestCase):
    def test_worker_recognizes_actual_image_and_coordinates(self):
        source = FIXTURES / 'sample-en.png'
        before = source.read_bytes()
        png, words, note = jobs.run('read_image_text', (str(source), ENGINE, 'eng'))
        self.assertTrue(png.startswith(b'\x89PNG'))
        self.assertEqual(note, '')
        output = lines_for(words)
        self.assertIn('Pick only these words', output)
        self.assertIn('Leave this line alone', output)
        self.assertEqual(lines_for(words, select_words(words, (.03, .32), (.95, .55))),
                         'Pick only these words')
        self.assertEqual(source.read_bytes(), before)

    @unittest.skipUnless(os.environ.get('FILEORBIT_TEST_OCR_URDU'),
                         'enable with a verified Urdu tessdata model')
    def test_real_urdu_words_preserve_logical_copy_order(self):
        source = str(FIXTURES / 'sample-ur.png')
        _, words, note = jobs.run('read_image_text', (source, ENGINE, 'urd'))
        self.assertEqual(note, '')
        self.assertIn('اردو متن کا نمونہ', lines_for(words))
        self.assertIn('تصویر سے الفاظ منتخب کریں', lines_for(words))

    def test_blank_image_is_not_an_ocr_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'empty.png'
            Image.new('RGB', (720, 400), 'white').save(source)
            preview, words, note = jobs.run('read_image_text', (str(source), ENGINE, 'eng'))
            self.assertTrue(preview)
            self.assertEqual(words, ())
            self.assertIn('No readable text', note)


def descendants(window):
    for child in window.winfo_children():
        yield child
        yield from descendants(child)


@unittest.skipUnless(os.environ.get('FILEORBIT_TEST_OCR_UI') and ENGINE,
                     'requires graphical display and an English OCR engine')
class TextReaderUITests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.app = App(self.root)
        self.app.engine = Path(ENGINE)
        self.app.conf.update({'list':True, 'motion':False, 'ocr':'eng'})
        self.app.spool = None
        self.addCleanup(lambda: self.app.exit(force=True))

    def wait(self, fn, timeout=25):
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            self.root.update()
            val = fn()
            if val:
                return val
            time.sleep(.025)
        self.fail('Timed out waiting for Text Reader UI')

    def test_real_selection_route_drag_copy_and_select_characters(self):
        source = str(FIXTURES / 'sample-en.png')
        self.app.requests.append(([source], (360, 260), 0, None))
        self.app.expedite()
        picker = self.wait(lambda: self.app.context and self.app.context.picker and
                           self.app.context.picker.winfo_viewable() and self.app.context.picker)
        reader=next(w for w in descendants(picker)
                    if isinstance(w, ttk.Button) and w.cget('text') == 'Read image text')
        reader.event_generate('<Enter>')
        self.root.update()
        self.assertTrue(any(isinstance(w,ttk.Label) and w.cget('text') ==
                            'Select and copy words from the image.' for w in descendants(picker)))
        reader.invoke()
        d = self.wait(lambda: next((w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)
                                    and w.title().startswith('Text Reader') and w.winfo_viewable()), None))
        canvas = next(w for w in descendants(d) if isinstance(w, tk.Canvas) and w.cget('cursor') == 'crosshair')
        result = next(w for w in descendants(d) if isinstance(w, tk.Text))
        copy = next(w for w in descendants(d) if isinstance(w, ttk.Button) and w.cget('text') == 'Copy text')
        self.wait(lambda: 'Pick only these words' in result.get('1.0', 'end'))
        canvas.focus_force()
        # Click first word of second line, then drag a selection around the line.
        image = canvas.find_withtag('all')[0]
        x0, y0, x1, y1 = canvas.bbox(image)
        xy = lambda a, b: (round(x0 + a * (x1 - x0)), round(y0 + b * (y1 - y0)))
        x, y = xy(.095, .44)
        canvas.event_generate('<Button-1>', x=x, y=y)
        canvas.event_generate('<ButtonRelease-1>', x=x, y=y)
        self.root.update()
        self.assertEqual(result.get('1.0','end-1c'), 'Pick')
        x, y = xy(.03, .32)
        canvas.event_generate('<Button-1>', x=x, y=y)
        x, y = xy(.95, .55)
        canvas.event_generate('<B1-Motion>', x=x, y=y)
        canvas.event_generate('<ButtonRelease-1>', x=x, y=y)
        self.root.update()
        copy.invoke()
        self.assertEqual(self.root.clipboard_get(), 'Pick only these words')
        result.tag_add('sel', '1.5', '1.9')
        copy.invoke()
        self.assertEqual(self.root.clipboard_get(), 'only')
        result.tag_remove('sel','1.0','end')
        evidence = os.getenv('FILEORBIT_TEXT_READER_SCREENSHOT')
        if evidence:
            from PIL import ImageGrab
            x, y = d.winfo_rootx(),d.winfo_rooty()
            ImageGrab.grab(bbox=(x,y,x+d.winfo_width(),y+d.winfo_height())).save(evidence)
        d.focus_force()
        d.event_generate('<Escape>')
        self.root.update()
        self.assertFalse(d.winfo_exists())
