"""Offline conversion engines. No UI, network or shell commands."""
import contextlib
import decimal
import io
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import warnings
import zipfile

from PIL import Image, ImageCms, ImageOps
from pypdf import PdfReader, PdfWriter
import pypdfium2 as pdfium
from docx import Document
from .video_formats import VIDEO_EXTS

Image.MAX_IMAGE_PIXELS = 40_000_000
MAX_PAGES = 500
MAX_BYTES = 250_000_000
FORMATS = {"png":"PNG","jpg":"JPEG","jpeg":"JPEG","webp":"WEBP","bmp":"BMP","tif":"TIFF","tiff":"TIFF","avif":"AVIF","ico":"ICO"}

class UserError(ValueError):
    """A user-facing validation error."""

def family(p):
    ext = Path(p).suffix.lower()[1:]
    return 'image' if ext in FORMATS else ('pdf' if ext == 'pdf' else ('video' if ext in VIDEO_EXTS else 'other'))

def checked(p, *, max_bytes=MAX_BYTES, reject_links=False):
    p = Path(p)
    if os.name=='nt':
        import ctypes as ct
        drive=p.drive
        if len(drive)!=2 or drive[1]!=':' or ct.windll.kernel32.GetDriveTypeW(drive+'\\') not in (2,3,5,6):
            raise UserError("Choose a file on a local drive.")
    st = p.lstat() if reject_links else p.stat()
    if reject_links and (stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400):
        raise UserError("Choose an original, fully local file instead of a link or placeholder.")
    if not stat.S_ISREG(st.st_mode):
        raise UserError("Choose a regular file.")
    if getattr(st,'st_file_attributes',0) & (0x1000 | 0x40000 | 0x400000):
        raise UserError("This file is online-only. Make it available offline first.")
    if st.st_size > max_bytes:
        raise UserError(f"This operation accepts inputs of up to {max_bytes:,} bytes.")
    return p

def cap_bytes(value, unit, original=0):
    v = str(value).strip().replace(',', '.')
    if not re.fullmatch(r'[0-9]{1,12}(?:\.[0-9]{1,12})?',v):
        raise UserError("Enter a positive number.")
    n=decimal.Decimal(v)
    if unit == '%':
        if not 0 < n < 100:
            raise UserError("Enter a reduction between 0 and 100%.")
        cap=int(original*(100-n)/100)
    else:
        if unit not in ('KB','MB'):
            raise UserError("Choose KB or MB.")
        cap=int(n*{'KB':1000,'MB':1000000}[unit])
    if not 0 < cap <= MAX_BYTES:
        raise UserError("The target is outside this build's supported range.")
    return cap

def pages_from(text, count):
    if not 0 < count <= MAX_PAGES:
        raise UserError("PDF page count is outside this build's range.")
    if text.strip().lower() in ('all',''):
        return list(range(count))
    result=[]
    for item in text.split(','):
        m=re.fullmatch(r'\s*(\d{1,4})(?:\s*-\s*(\d{1,4}))?\s*',item)
        if not m:
            raise UserError("Use a range like 1,3-5 or All.")
        a,b=int(m[1]),int(m[2] or m[1])
        if not 1<=a<=b<=count:
            raise UserError(f"Page range must be between 1 and {count}.")
        for j in range(a-1,b):
            if j in result:
                raise UserError("A page was listed more than once.")
            result.append(j)
    return result

def open_image(p):
    p=checked(p)
    with warnings.catch_warnings(), Image.open(p) as src:
        warnings.simplefilter('error',Image.DecompressionBombWarning)
        if src.width*src.height>Image.MAX_IMAGE_PIXELS:
            raise UserError("Image exceeds the 40 megapixel limit.")
        if FORMATS.get(p.suffix.lower()[1:]) != src.format:
            raise UserError("The image contents do not match the filename extension.")
        if getattr(src,'n_frames',1)>1 or (src.format=='ICO' and len(src.ico.sizes())>1):
            raise UserError("This input contains multiple frames or sizes. This build won't discard them.")
        im=ImageOps.exif_transpose(src)
        alpha=im.convert('RGBA').getchannel('A') if ('A' in im.getbands() or 'transparency' in im.info) else None
        if src.info.get('icc_profile'):
            try:
                prof=ImageCms.getOpenProfile(io.BytesIO(src.info['icc_profile']))
                base=im if im.mode in ('RGB','CMYK','L','LAB') else im.convert('RGB')
                im=ImageCms.profileToProfile(base,prof,ImageCms.createProfile('sRGB'),outputMode='RGB')
                if alpha is not None:
                    im.putalpha(alpha)
            except (ImageCms.PyCMSError, OSError, ValueError) as e:
                raise UserError("The embedded color profile could not be converted to sRGB.") from e
        elif alpha is not None:
            im=im.convert('RGBA')
        elif im.mode not in ('RGB','L','1','I;16','I'):
            im=im.convert('RGB')
        im.load()
        im.info.clear()
        return im

def white(im):
    rgba=im.convert('RGBA')
    bg=Image.new('RGB',rgba.size,'white')
    bg.paste(rgba, mask=rgba.getchannel('A'))
    return bg

def encoded(im, fmt, quality=90):
    fmt=FORMATS.get(fmt.lower(), fmt.upper())
    buf=io.BytesIO()
    if fmt in ('JPEG','BMP'):
        im=white(im)
    elif fmt in ('WEBP','AVIF','ICO'):
        im=im.convert('RGBA' if 'A' in im.getbands() else 'RGB')
    args=({'quality':int(quality),'optimize':True} if fmt=='JPEG' else
          {'quality':int(quality),'method':4} if fmt=='WEBP' else
          {'quality':int(quality)} if fmt=='AVIF' else
          {'optimize':True} if fmt=='PNG' else
          {'compression':'tiff_deflate'} if fmt=='TIFF' else {})
    if fmt=='ICO':
        im=ImageOps.pad(im.convert('RGBA'),(256,256),Image.Resampling.LANCZOS,color=(0,0,0,0))
        args={'sizes':[(16,16),(32,32),(48,48),(256,256)]}
    im.save(buf,format=fmt,**args)
    data=buf.getvalue()
    with Image.open(io.BytesIO(data)) as verify:
        if verify.format!=fmt or verify.size!=im.size:
            raise UserError("Encoder output failed format or dimension checks.")
        if fmt=='ICO' and verify.ico.sizes()!={(16,16),(32,32),(48,48),(256,256)}:
            raise UserError("Icon output failed size checks.")
        verify.verify()
    return data

def bounded_quality(fn, cap, lo=12, hi=95):
    seen={}
    def sample(q):
        if q not in seen:
            seen[q]=fn(q)
        return len(seen[q])
    a,b=lo,hi
    while a<=b:
        m=(a+b)//2
        if sample(m)<=cap:
            a=m+1
        else:
            b=m-1
    for q in sorted(set([lo,hi]+list(range(max(lo,b-4),min(hi,a+4)+1)))):
        sample(q)
    fits=[q for q,v in seen.items() if len(v)<=cap]
    q=max(fits) if fits else min(seen,key=lambda q:len(seen[q]))
    return seen[q],q,bool(fits)

def compressed(p, mode, value, unit='KB', allow_smaller=False):
    p=checked(p)
    fmt=FORMATS[p.suffix.lower()[1:]]
    if fmt=='ICO':
        raise UserError("Icon compression is not supported.")
    im=open_image(p)
    cap=cap_bytes(value,unit,p.stat().st_size) if mode in ('Target size','Reduce by %') else None
    if cap is not None and p.stat().st_size<=cap:
        return p.read_bytes(),im.size,True,"Source already fits; the copy is byte-identical."
    if mode=='Quality':
        q=int(value)
        if fmt not in ('JPEG','WEBP','AVIF') or not 12<=q<=95:
            raise UserError("Quality 12–95 is available for JPG, WebP and AVIF.")
        return encoded(im,fmt,q),im.size,True,f"Quality {q}"
    image=im
    best=None
    for _ in range(7):
        if cap is not None and fmt in ('JPEG','WEBP','AVIF'):
            data,q,fits=bounded_quality(lambda q:encoded(image,fmt,q),cap)
            note=f"Quality {q}"
        else:
            data=encoded(image,fmt,85)
            fits=cap is None or len(data)<=cap
            note="Automatic encoding" if fmt in ('JPEG','WEBP','AVIF') else "Lossless encoding"
        if best is None or len(data)<len(best[0]):
            best=(data,image.size,fits,note)
        if fits:
            if mode=='Automatic' and len(data)>=p.stat().st_size:
                return p.read_bytes(),im.size,True,"No size improvement; the copy is byte-identical."
            return data,image.size,True,note
        if not allow_smaller or min(image.size)<=64:
            break
        image=im.resize(tuple(max(1,round(x*.8)) for x in image.size),Image.Resampling.LANCZOS)
    return best

def safe_output(out, inputs, write, validate=lambda p:None):
    """Validate a private sibling, then publish without replacing existing names."""
    dst=Path(out)
    if not dst.parent.is_dir():
        raise UserError("Choose an existing destination folder.")
    if dst.exists() or dst.is_symlink():
        for src in inputs:
            with contextlib.suppress(OSError):
                if dst.samefile(src):
                    raise UserError("The destination is a source file or an alias of one.")
        raise UserError("That output already exists. Choose another filename.")
    fd,temp=tempfile.mkstemp(prefix=globals().get('STAGING_PREFIX','.fileorbit-'),suffix='.tmp',dir=dst.parent)
    os.close(fd)
    temp=Path(temp)
    try:
        write(temp)
        validate(temp)
        if os.name=='nt':
            os.rename(temp,dst)  # Windows rename fails if destination exists.
        else:
            os.link(temp,dst)    # Atomic no-replace publication.
    except FileExistsError as e:
        raise UserError("The destination appeared during export; nothing was replaced.") from e
    finally:
        temp.unlink(missing_ok=True)
    return str(dst)

def image_write(src, out, transform=None, data=None):
    src=checked(src)
    fmt=FORMATS.get(Path(out).suffix.lower()[1:])
    if fmt is None:
        raise UserError("Choose a supported image extension.")
    if data is None:
        im=open_image(src)
        data=encoded(transform(im) if transform else im,fmt)
    def check(out):
        with Image.open(out) as im:
            if im.format != fmt:
                raise UserError("The exported file has the wrong format.")
            im.verify()
    return safe_output(out,[src],lambda p:p.write_bytes(data),check)

def pdf_reader(p, password=None):
    p=checked(p)
    r=PdfReader(p, strict=False)
    if r.is_encrypted:
        if not password or not r.decrypt(password):
            raise UserError("A correct PDF password is required.")
    if not 0<len(r.pages)<=MAX_PAGES:
        raise UserError("PDF page count is outside this build's range.")
    return r

def pdf_output(writer, out, inputs, pages, password=None):
    if not 0<pages<=MAX_PAGES:
        raise UserError("The result must contain 1–500 pages.")
    def validate(p):
        r=pdf_reader(p,password)
        if len(r.pages)!=pages or r.is_encrypted!=bool(password):
            raise UserError("PDF page count or encryption verification failed.")
    return safe_output(out,inputs,lambda p:writer.write(p),validate)

def image_pdf(im):
    buf=io.BytesIO()
    # A fixed 96 DPI avoids unreasonable source metadata; clamp very large pages.
    dpi=max(96, max(im.size)*72/14400)
    white(im).save(buf,'PDF',resolution=dpi,quality=94)
    return PdfReader(io.BytesIO(buf.getvalue()))

def combine(paths,out):
    w=PdfWriter()
    for p in paths:
        r=image_pdf(open_image(p)) if family(p)=='image' else pdf_reader(p)
        if len(w.pages)+len(r.pages)>MAX_PAGES:
            raise UserError("The result would exceed 500 pages.")
        w.append(r,import_outline=False)
    return pdf_output(w,out,paths,len(w.pages))

def pdf_edit(src,out,order='All',rotation=0,password=None,new_password=None,optimize=False):
    r=pdf_reader(src,password)
    indices=pages_from(order,len(r.pages))
    w=PdfWriter()
    for i in indices:
        p=w.add_page(r.pages[i])
        if rotation:
            p.rotate(rotation)
        if optimize:
            p.compress_content_streams()
    if optimize:
        w.compress_identical_objects(remove_identicals=True, remove_orphans=True)
    if new_password:
        w.encrypt(new_password,algorithm='AES-256')
    return pdf_output(w,out,[src],len(indices),new_password)

def pdf_page_count(src):
    return len(pdf_reader(src).pages)

def pdf_images(src, dest, indices, dpi, fmt):
    if not 36<=dpi<=400 or fmt not in ('png','jpg'):
        raise UserError("Choose JPG or PNG and a DPI between 36 and 400.")
    src=checked(src)
    doc=pdfium.PdfDocument(src)
    paths=[]
    try:
        for i in indices:
            if not 0<=i<len(doc):
                raise UserError("Page number is outside the document.")
            page=doc[i]
            try:
                scale=dpi/72
                if (page.get_width()*scale+1)*(page.get_height()*scale+1)>Image.MAX_IMAGE_PIXELS:
                    raise UserError("The selected DPI creates too many pixels.")
                bitmap=page.render(scale=math.nextafter(scale,0))
                try:
                    data=encoded(bitmap.to_pil(),fmt)
                finally:
                    bitmap.close()
            finally:
                page.close()
            dst=(Path(dest)/f"{src.stem}-p{i+1:0{max(3,len(str(len(doc))))}}.{fmt}") if Path(dest).is_dir() else Path(dest)
            if len(indices)>1 and not Path(dest).is_dir():
                raise UserError("Choose a folder for multiple pages.")
            try:
                paths.append(image_path(data,fmt,dst,[src]))
            except (OSError,UserError) as e:
                paths.append(f"Page {i+1}: {e}")
    finally:
        doc.close()
    if len(indices)==1 and not Path(paths[0]).is_file():
        raise UserError(paths[0])
    return paths

def image_path(data,fmt,dst,inputs):
    def check(p):
        with Image.open(p) as im:
            if im.format!=FORMATS[fmt]:
                raise UserError("Page image validation failed.")
            im.verify()
    if Path(dst).suffix.lower()!=f'.{fmt}':
        raise UserError("The filename extension does not match the page image format.")
    return safe_output(dst,inputs,lambda p:p.write_bytes(data),check)

def _ocr_env(engine):
    # Existing OCR creates its outputs in a private temp directory; the
    # installed language models belong beside the executable, not there.
    data=Path(engine).parent/'tessdata'
    if not data.is_dir():
        return None
    return {**os.environ,'TESSDATA_PREFIX':str(data),'OMP_THREAD_LIMIT':'2'}

def ocr(image, engine, lang='eng', timeout=25):
    if not engine or not Path(engine).is_absolute() or not Path(engine).is_file():
        raise UserError("Local OCR isn't installed. This scan could not be converted to editable text.")
    if lang not in ('eng','urd','eng+urd'):
        raise UserError("Choose English, Urdu or both.")
    with tempfile.TemporaryDirectory(prefix='fileorbit-ocr-') as tmp:
        path=Path(tmp)/'page.png'
        image.save(path)
        args=[str(engine),str(path),'stdout','-l',lang,'--psm','3']
        try:
            run=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout,
                               cwd=tmp,env=_ocr_env(engine),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=False)
        except subprocess.TimeoutExpired as e:
            raise UserError("Local OCR exceeded its time limit.") from e
        if run.returncode:
            raise UserError("Local OCR failed. Check the offline engine and language data.")
        text=run.stdout.decode('utf-8','replace').strip()
        if not text:
            raise UserError("Local OCR did not recognize editable text.")
        return text

def pdf_to_docx(src,out,engine=None,lang='eng'):
    r=pdf_reader(src)
    d=Document()
    raster=None
    try:
        for i,page in enumerate(r.pages):
            if i:
                d.add_page_break()
            text=(page.extract_text(extraction_mode='layout') or '').strip()
            if not text:
                if raster is None:
                    raster=pdfium.PdfDocument(src)
                p=raster[i]
                try:
                    if (p.get_width()*3+1)*(p.get_height()*3+1)>Image.MAX_IMAGE_PIXELS:
                        raise UserError("The scan is too large for OCR.")
                    bmp=p.render(scale=3)
                    try:
                        text=ocr(bmp.to_pil(),engine,lang)
                    finally:
                        bmp.close()
                finally:
                    p.close()
            lines=text.splitlines()
            rowgroup=[]
            def flush():
                if len(rowgroup)>1 and len({len(row) for row in rowgroup})==1:
                    table=d.add_table(rows=0,cols=len(rowgroup[0]))
                    table.style='Table Grid'
                    for values in rowgroup:
                        for cell,value in zip(table.add_row().cells,values):
                            cell.text=value
                else:
                    for values in rowgroup:
                        d.add_paragraph('  '.join(values))
                rowgroup.clear()
            for line in lines:
                if not line.strip():
                    continue
                parts=re.split(r' {3,}',line.strip())
                if len(parts)>1:
                    if rowgroup and len(parts)!=len(rowgroup[-1]):
                        flush()
                    rowgroup.append(parts)
                else:
                    flush()
                    para=d.add_paragraph(line.strip())
                    if re.search('[\u0590-\u08ff]',line):
                        from docx.oxml import OxmlElement
                        para._p.get_or_add_pPr().append(OxmlElement('w:bidi'))
            flush()
    finally:
        if raster is not None:
            raster.close()
    def validate(p):
        doc=Document(p)
        if not (any(k.text.strip() for k in doc.paragraphs) or doc.tables):
            raise UserError("The DOCX does not contain editable text.")
    return safe_output(out,[src],d.save,validate)

def duplicate(src,out):
    src=checked(src)
    if src.suffix.lower()!=Path(out).suffix.lower():
        raise UserError("Keep the original extension for a byte-for-byte copy.")
    return safe_output(out,[src],lambda p:shutil.copyfile(src,p))

def zip_copies(paths,out):
    def write(p):
        used=set()
        with zipfile.ZipFile(p,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for item in paths:
                src=checked(item)
                name=src.name
                i=2
                while name.casefold() in used:
                    name=f"{src.stem}-{i}{src.suffix}"
                    i+=1
                used.add(name.casefold())
                z.write(src,name)
    def verify(p):
        with zipfile.ZipFile(p) as z:
            if len(z.infolist())!=len(paths) or z.testzip() is not None:
                raise UserError("ZIP integrity verification failed.")
    return safe_output(out,paths,write,verify)

def searchable_pdf(src,out,engine,lang='eng'):
    """Add OCR on pages with no selectable text; keep original visual PDF pages."""
    from pypdf import Transformation
    if not engine or not Path(engine).is_absolute() or not Path(engine).is_file():
        raise UserError("Local OCR isn't installed.")
    if lang not in ('eng','urd','eng+urd'):
        raise UserError("Choose English, Urdu or both.")
    r=pdf_reader(src)
    w=PdfWriter()
    raster=pdfium.PdfDocument(src)
    try:
        with tempfile.TemporaryDirectory(prefix='fileorbit-search-') as private:
            root=Path(private)
            for i,page in enumerate(r.pages):
                result=w.add_page(page)
                if (page.extract_text() or '').strip():
                    continue
                if page.rotation:
                    raise UserError("Rotate scanned pages to an upright PDF copy before adding OCR.")
                p=raster[i]
                try:
                    if (p.get_width()*3+1)*(p.get_height()*3+1)>Image.MAX_IMAGE_PIXELS:
                        raise UserError("This scanned page exceeds the OCR pixel limit.")
                    bm=p.render(scale=3)
                    try:
                        bm.to_pil().save(root/'scan.png',dpi=(216,216))
                    finally:
                        bm.close()
                finally:
                    p.close()
                args=[str(engine),str(root/'scan.png'),str(root/'ocr'),'-l',lang,'--psm','3','-c','textonly_pdf=1','pdf']
                try:
                    run=subprocess.run(args,cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=25,
                                       env=_ocr_env(engine),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=False)
                except subprocess.TimeoutExpired as e:
                    raise UserError("Local OCR exceeded its time limit.") from e
                if run.returncode:
                    raise UserError("Local OCR failed. Check the bundled engine and language data.")
                overlay=pdf_reader(root/'ocr.pdf').pages[0]
                if not (overlay.extract_text() or '').strip():
                    raise UserError("Local OCR did not recognize any text on a scanned page.")
                box=result.cropbox
                sx=float(box.width/overlay.mediabox.width)
                sy=float(box.height/overlay.mediabox.height)
                transform=Transformation().scale(sx,sy).translate(float(box.left),float(box.bottom))
                result.merge_transformed_page(overlay,transform,over=True,expand=False)
                (root/'ocr.pdf').unlink()
    finally:
        raster.close()
    return pdf_output(w,out,[src],len(w.pages))
