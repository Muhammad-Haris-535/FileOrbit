import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
import zipfile

from PIL import Image
from docx import Document
from pypdf import PdfReader
from fileorbit import core as c
from fileorbit.jobs import run
from fileorbit.selection import capabilities, decode_request, decode_overlay_request
from fileorbit.orbit_render import Layout, frame, ease, LABELS

KIT=os.getenv('FILEORBIT_TEST_KIT')
OCR=str(Path(shutil.which('tesseract') or '/missing').resolve())

class CoreTests(unittest.TestCase):
    def test_units(self):
        self.assertEqual(c.cap_bytes('200','KB'),200000)
        self.assertEqual(c.cap_bytes('0,2','MB'),200000)
        self.assertEqual(c.cap_bytes('0.2000009','MB'),200000)
        self.assertEqual(c.cap_bytes('60','%',5000000),2000000)
        for bad in ('','0','-1','nan','inf','1e9','1000000','0.0001'):
            with self.subTest(bad=bad),self.assertRaises(c.UserError):
                c.cap_bytes(bad,'KB')

    def test_ranges(self):
        self.assertEqual(c.pages_from('3,1-2',4),[2,0,1])
        for text in ('1,1','0','3-1','1-9','a','2,,4'):
            with self.subTest(text=text),self.assertRaises(c.UserError):
                c.pages_from(text,4)

    def test_wheel(self):
        for n in range(2,9):
            layout=Layout.from_screen((-1920,-100,0,980,1.25),(-1919,-99))
            self.assertEqual(layout.target(*layout.location(0,n),n),0)
            self.assertIsNone(layout.target(*layout.center,n))
            self.assertIsNone(layout.target(0,0,n))
        self.assertIn('Combine to PDF',capabilities(['A.jpg','B.pdf']))
        self.assertNotIn('To Word',capabilities(['A.jpg','B.pdf']))
        self.assertEqual(capabilities(['a.jpg','b.exe']),[])

    def test_verified_bounds_negative_monitor_and_cursor_fallback(self):
        area=(-1600,-200,0,700,1.25)
        actual=Layout.from_screen(area,(-1020,190),(-1170,80,-1106,144))
        self.assertEqual(actual.anchor,(430,280,494,344))
        x,y,*_=actual.preview_pose((960,640),0)
        self.assertEqual((x,y),(462,312))
        invalid=Layout.from_screen(area,(-1020,190),(20,30,80,90))
        self.assertAlmostEqual((invalid.anchor[0]+invalid.anchor[2])/2,580)
        for pt in [(-1599,-199),(-1,-199),(-1599,699),(-1,699)]:
            layout=Layout.from_screen(area,pt)
            for i in range(8):
                x,y=layout.location(i,8)
                self.assertTrue(35*layout.scale<=x<=layout.size[0]-35*layout.scale)
                self.assertTrue(35*layout.scale<=y<=layout.size[1]-65*layout.scale)

    def test_context_alpha_and_tools(self):
        im=Image.new('RGBA',(960,640))
        from PIL import ImageDraw
        ImageDraw.Draw(im).ellipse((300,160,650,500),fill=(120,200,60,255))
        layout=Layout.from_screen((0,0,750,650,1),(300,320))
        actions=[(k,LABELS.get(k,k)) for k in capabilities(['test.png'])]
        art=frame(layout,actions,[im],'test.png',hover=2,hover_mag=1)
        self.assertEqual(art.mode,'RGBA')
        self.assertLess(art.getpixel((0,0))[3],255)
        x,y,*_=layout.preview_pose(im.size,1)
        self.assertEqual(art.getpixel((round(x),round(y))),(120,200,60,255))
        self.assertEqual(ease(0),0)
        self.assertEqual(ease(1),1)
        h=layout.location(2,len(actions))
        self.assertEqual(layout.target(*h,len(actions)),2)

    def test_v2_wire_rejects_bad_anchor(self):
        p=r'C:\Files\Alpha.png'
        b=p.encode('utf-16-le')
        wire=lambda box:struct.pack('<4siiIIiiiiI',b'FO02',-600,300,1,0,*box,len(b)//2)+b
        self.assertEqual(decode_overlay_request(wire((-980,60,-916,124)))[3],(-980,60,-916,124))
        self.assertIsNone(decode_overlay_request(wire((0,0,0,0)))[3])
        with self.assertRaises(c.UserError):
            decode_overlay_request(wire((-800,60,-916,124)))

    def test_selection_protocol(self):
        p=r'C:\Files\اردو & % (1).png'
        b=p.encode('utf-16-le')
        data=struct.pack('<4siiIII',b'FO01',-100,250,1,0,len(b)//2)+b
        self.assertEqual(decode_request(data),([p],(-100,250),0))
        for bad in (data[:10],data[:-2],data+b'xx',b'x'+data[1:]):
            with self.assertRaises(c.UserError):
                decode_request(bad)
        paths=[rf'C:\different\{i}\filename (نسخہ & 100%).jpg' for i in range(100)]
        wire=struct.pack('<4siiII',b'FO01',-721,491,100,0)
        for path in paths:
            data=path.encode('utf-16-le')
            wire+=struct.pack('<I',len(data)//2)+data
        self.assertEqual(decode_request(wire)[0],paths)

    def test_atomic_alias_existing_and_writer_failure(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            src=d/'source.png'
            src.write_bytes(b'original')
            alias=d/'alias.png'
            os.link(src,alias)
            with self.assertRaises(c.UserError):
                c.duplicate(src,alias)
            dst=d/'occupied.png'
            dst.write_bytes(b'unrelated')
            with self.assertRaises(c.UserError):
                c.duplicate(src,dst)
            with self.assertRaises(RuntimeError):
                c.safe_output(d/'failure.png',[src],lambda p:(_ for _ in ()).throw(RuntimeError()))
            self.assertEqual(src.read_bytes(),b'original')
            self.assertEqual(dst.read_bytes(),b'unrelated')
            self.assertFalse(list(d.glob('.fileorbit-*')))

    def test_publish_race(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            target=folder/'result.bin'
            def writer(p):
                p.write_bytes(b'new bytes')
                target.write_bytes(b'won the race')
            with self.assertRaises(c.UserError):
                c.safe_output(target,[],writer)
            self.assertEqual(target.read_bytes(),b'won the race')
            self.assertFalse(list(folder.glob('.fileorbit-*')))

    def test_independent_encoders(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            source=d/'sample.png'
            im=Image.new('RGBA',(32,24),(50,100,200,90))
            im.save(source)
            for fmt in ('jpg','png','webp','bmp','tiff','avif','ico'):
                out=d/('out.'+fmt)
                with self.subTest(fmt=fmt):
                    c.image_write(source,out)
                    with Image.open(out) as new:
                        new.load()
                        self.assertEqual(new.format,c.FORMATS[fmt])
                        if fmt!='ico':
                            self.assertEqual(new.size,im.size)
                            c.open_image(out).load()
                        else:
                            self.assertEqual(new.ico.sizes(),{(16,16),(32,32),(48,48),(256,256)})

    def test_quality_search_measured(self):
        d,q,f=c.bounded_quality(lambda q:b'x'*((q+2)*2 if q!=70 else 119),120)
        self.assertTrue(f)
        self.assertLessEqual(len(d),120)
        self.assertGreaterEqual(q,12)
        self.assertFalse(c.bounded_quality(lambda q:b'x'*80,50)[2])

    def test_unsupported_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'mislabeled.png'
            Image.new('RGB',(2,2)).save(p,'JPEG')
            with self.assertRaises(c.UserError):
                c.open_image(p)

@unittest.skipUnless(KIT,'Vendor-independent fixture kit was not supplied to this run.')
class KitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.temp.name)
        with zipfile.ZipFile(KIT) as z:
            names={'Images/01-Alpha.png','Images/02-Target.jpg','Images/03-Orientation.jpg',
                   'PDF/04-Three-Pages.pdf','PDF/05-Scan.pdf','PDF/06-Locked.pdf'}
            guide=z.read('START-HERE.txt').decode('utf-8-sig')
            cls.password=re.search(r'test password (\S+) hai',guide).group(1)
            cls.hashes={}
            for line in z.read('SHA256.txt').decode().splitlines():
                digest,rel=line.strip().split(maxsplit=1)
                if rel not in names:
                    raise AssertionError('Unexpected fixture name')
                cls.hashes[rel]=digest
                dest=cls.root/rel
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(z.read(rel))
        if names!=set(cls.hashes):
            raise AssertionError('Fixture manifest is incomplete')
        cls.check_hashes()
        cls.out=cls.root/'out'
        cls.out.mkdir()

    @classmethod
    def check_hashes(cls):
        for rel,digest in cls.hashes.items():
            if hashlib.sha256((cls.root/rel).read_bytes()).hexdigest()!=digest:
                raise AssertionError('Unexpected modification of '+rel)

    @classmethod
    def tearDownClass(cls):
        cls.check_hashes()
        print('Fixture SHA-256: six original files matched before and after the suite.')
        cls.temp.cleanup()

    def test_I01_png_to_jpg_webp_and_pdf(self):
        src=self.root/'Images/01-Alpha.png'
        with Image.open(src) as original:
            from collections import Counter
            hist=Counter(original.getchannel('A').get_flattened_data())
            self.assertEqual(set(n for n,count in hist.most_common(6)),{0,50,101,153,204,255})
        for fmt in ('jpg','webp'):
            p=self.out/('alpha.'+fmt)
            c.image_write(src,p)
            with Image.open(p) as im:
                self.assertEqual(im.size,(960,640))
                if fmt=='webp':
                    self.assertEqual(im.mode,'RGBA')
                    self.assertEqual(im.getchannel('A').getpixel((0,0)),0)
                else:
                    self.assertEqual(im.mode,'RGB')
                    self.assertGreaterEqual(min(im.getpixel((0,0))),240)
        out=self.out/'alpha.pdf'
        c.combine([src],out)
        reader=PdfReader(out)
        self.assertEqual(len(reader.pages),1)
        self.assertAlmostEqual(float(reader.pages[0].mediabox.width/reader.pages[0].mediabox.height),1.5,places=5)

    def test_I02_decimal_target_actual_bytes_and_dimensions(self):
        src=self.root/'Images/02-Target.jpg'
        for i,(v,u) in enumerate((('200','KB'),('0.2','MB'))):
            opts=('Target size',v,u,False)
            count,size,fits,*_=run('compress_preview',(src,*opts))
            out=self.out/f'compressed-{i}.jpg'
            run('compress_save',(src,out,*opts))
            self.assertEqual(size,(1920,1200))
            self.assertTrue(fits)
            self.assertLessEqual(out.stat().st_size,200000)
            self.assertEqual(out.stat().st_size,count)
            with Image.open(out) as im:
                self.assertEqual(im.size,(1920,1200))
                im.load()
            print(f'I02 {v} {u}: {src.stat().st_size} → {count} bytes; 1920 × 1200; preview measurement equals saved bytes.')

    def test_I03_impossible_and_already_fits(self):
        src=self.root/'Images/01-Alpha.png'
        result=c.compressed(src,'Target size','50','KB')
        self.assertEqual(result[0],src.read_bytes())
        impossible=c.compressed(src,'Target size','0.001','KB')
        self.assertFalse(impossible[2])
        self.assertGreater(len(impossible[0]),1)
        with self.assertRaises(c.UserError):
            run('compress_save',(src,self.out/'never.png','Target size','0.001','KB',False))
        self.assertFalse((self.out/'never.png').exists())

    def test_I04_orientation_crop_resize_and_metadata(self):
        src=self.root/'Images/03-Orientation.jpg'
        self.assertEqual(Image.open(src).getexif()[274],6)
        oriented=c.open_image(src)
        self.assertEqual(oriented.size,(600,900))
        converted=self.out/'oriented.png'
        c.image_write(src,converted)
        with Image.open(converted) as im:
            self.assertEqual(im.size,(600,900))
            self.assertNotIn(274,im.getexif())
            self.assertEqual(im.getpixel((91,92)),oriented.getpixel((91,92)))
        for name,kind,value,size in [('crop','crop',(30,40,130,240),(100,200)),('resize','resize',(300,450),(300,450)),('rotate','rotate','ROTATE_90',(900,600))]:
            out=self.out/(name+'.png')
            run('transform',(src,out,kind,value))
            with Image.open(out) as im:
                self.assertEqual(im.size,size)
                if kind=='crop':
                    self.assertEqual(im.getpixel((0,0)),oriented.getpixel((30,40)))

    def test_I05_combine_3_1_2_and_separate(self):
        paths=sorted((self.root/'Images').iterdir())
        order=[paths[i] for i in (2,0,1)]
        out=self.out/'combined.pdf'
        c.combine(order,out)
        pages=PdfReader(out).pages
        self.assertEqual(len(pages),3)
        for p,ratio in zip(pages,(600/900,960/640,1920/1200)):
            self.assertAlmostEqual(float(p.mediabox.width/p.mediabox.height),ratio,places=5)
        folder=self.out/'separate'
        folder.mkdir()
        rows=run('batch',(paths,folder,'pdf',None))
        self.assertTrue(all(ok for _,ok in rows))
        self.assertEqual([len(PdfReader(p).pages) for p in folder.glob('*.pdf')],[1,1,1])

    def test_P01_render_pages_at_150_dpi(self):
        p=self.root/'PDF/04-Three-Pages.pdf'
        rd=PdfReader(p)
        folder=self.out/'pages'
        folder.mkdir()
        out=c.pdf_images(p,folder,c.pages_from('1,3',len(rd.pages)),150,'png')
        self.assertEqual([Path(s).name for s in out],['04-Three-Pages-p001.png','04-Three-Pages-p003.png'])
        for q,expected in zip(out,['ALPHA-101','CHARLIE-303']):
            with Image.open(q) as im:
                self.assertEqual(im.size,(1275,1650))
                if Path(OCR).is_file():
                    self.assertIn(expected,c.ocr(im,OCR))
        with self.assertRaises(c.UserError):
            c.pages_from('4',3)

    def test_P02_editable_word_optimize_reorder_split_merge(self):
        p=self.root/'PDF/04-Three-Pages.pdf'
        out=self.out/'editable.docx'
        c.pdf_to_docx(p,out)
        doc=Document(out)
        text=' '.join(i.text for i in doc.paragraphs)+' '+' '.join(cell.text for t in doc.tables for row in t.rows for cell in row.cells)
        for marker in ('ALPHA-101','BRAVO-202','CHARLIE-303','2,500','5,000','7,500'):
            self.assertIn(marker,text)
        self.assertTrue(doc.tables)
        o=self.out/'optimized.pdf'
        c.pdf_edit(p,o,optimize=True)
        src,dst=PdfReader(p),PdfReader(o)
        self.assertEqual([pg.extract_text() for pg in src.pages],[pg.extract_text() for pg in dst.pages])
        self.assertEqual([pg.mediabox for pg in src.pages],[pg.mediabox for pg in dst.pages])
        print(f'P02 stream optimization: {p.stat().st_size} → {o.stat().st_size} bytes; selectable text and page boxes equal.')
        reordered=self.out/'reordered.pdf'
        c.pdf_edit(p,reordered,'3,2,1')
        folder=self.out/'split'
        folder.mkdir()
        results=run('split',(reordered,folder,'All'))
        self.assertTrue(all(ok for _,ok in results))
        merged=self.out/'merged.pdf'
        c.combine([q for q,ok in results],merged)
        for page,expected in zip(PdfReader(merged).pages,['CHARLIE-303','BRAVO-202','ALPHA-101'],strict=True):
            self.assertIn(expected,page.extract_text())

    @unittest.skipUnless(Path(OCR).is_file(),'Local Tesseract is not installed.')
    def test_P03_scan_ocr_edits_and_searchable_layer(self):
        src=self.root/'PDF/05-Scan.pdf'
        out=self.out/'scan.docx'
        c.pdf_to_docx(src,out,OCR)
        text=' '.join(' '.join(p.text.split()) for p in Document(out).paragraphs)
        for expected in ('Reference number 7246','Total amount 3500 PKR'):
            self.assertIn(expected,text)
        p=self.out/'searchable.pdf'
        c.searchable_pdf(src,p,OCR)
        r=PdfReader(p)
        self.assertEqual(len(r.pages),1)
        extracted=' '.join(r.pages[0].extract_text().split())
        self.assertIn('Reference number 7246',extracted)
        self.assertIn('Total amount 3500 PKR',extracted)
        x=c.pdfium.PdfDocument(src)
        y=c.pdfium.PdfDocument(p)
        try:
            a=x[0].render(scale=1)
            b=y[0].render(scale=1)
            try:
                self.assertEqual(a.to_pil().tobytes(),b.to_pil().tobytes())
            finally:
                a.close()
                b.close()
        finally:
            x.close()
            y.close()

    def test_P04_unlock_wrong_right_and_AES(self):
        src=self.root/'PDF/06-Locked.pdf'
        out=self.out/'unlocked.pdf'
        with self.assertRaises(c.UserError):
            c.pdf_edit(src,out,password='wrong-test-value')
        self.assertFalse(out.exists())
        c.pdf_edit(src,out,password=self.password)
        pdf=PdfReader(out)
        self.assertFalse(pdf.is_encrypted)
        self.assertEqual(len(pdf.pages),1)
        self.assertIn('BRAVO-202',pdf.pages[0].extract_text())
        protected=self.out/'protected.pdf'
        c.pdf_edit(out,protected,new_password=self.password)
        r=PdfReader(protected)
        self.assertTrue(r.is_encrypted)
        self.assertNotEqual(r.decrypt(self.password),0)
        self.assertIn('BRAVO-202',r.pages[0].extract_text())

if __name__=='__main__':
    unittest.main()
