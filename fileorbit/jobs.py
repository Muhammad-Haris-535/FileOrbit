"""Worker entry point. Each job gets its own process and deadline."""
import io
import os
from pathlib import Path
import re
import tempfile

from PIL import Image
from . import core as c

def output_name(folder, stem, ext, suffix=''):
    folder=Path(folder)
    candidate=folder/f'{stem}{suffix}.{ext}'
    n=2
    while candidate.exists() or candidate.is_symlink():
        candidate=folder/f'{stem}{suffix}-{n}.{ext}'
        n+=1
    return candidate

def run(task, args):
    if task=='video_convert':
        from .video import convert_video
        return convert_video(*args)
    if task in ('inspect','orbit_preview'):
        p=args[0]
        if c.family(p)=='pdf':
            try:
                r=c.pdf_reader(p)
            except c.UserError:
                if c.PdfReader(c.checked(p)).is_encrypted:
                    return '', 'Password protected', 0
                raise
            d=c.pdfium.PdfDocument(p)
            try:
                page=d[0]
                try:
                    bm=page.render(scale=(min(570/max(page.get_size()),1) if task=='orbit_preview' else min(100/max(page.get_size()),.3)))
                    try:
                        blob=c.encoded(bm.to_pil(),'PNG')
                    finally:
                        bm.close()
                finally:
                    page.close()
            finally:
                d.close()
            return blob,f'{len(r.pages)} pages',len(r.pages)
        im=c.open_image(p)
        w,h=im.size
        im.thumbnail((680,570) if task=='orbit_preview' else ((380,380) if len(args)>1 and args[1] else (125,100)))
        return c.encoded(im,'PNG'),f'{w} × {h}',(w,h)
    if task=='compress_preview':
        data,size,fits,note=c.compressed(*args)
        original=c.open_image(args[0])
        original.thumbnail((275,205))
        with Image.open(io.BytesIO(data)) as i:
            i.thumbnail((275,205))
            after=c.encoded(i,'PNG')
        return len(data),size,fits,note,c.encoded(original,'PNG'),after
    if task=='compress_save':
        p,out,*opts=args
        data,size,fits,note=c.compressed(p,*opts)
        if not fits:
            raise c.UserError(f'Smallest measured result was {len(data):,} bytes. No file was saved.')
        return c.image_write(p,out,data=data)
    if task=='transform':
        p,out,kind,value=args
        def change(im):
            if kind=='crop':
                l,t,r,b=value
                if not 0<=l<r<=im.width or not 0<=t<b<=im.height:
                    raise c.UserError("Crop must be inside the image.")
                return im.crop(value)
            if kind=='resize':
                w,h=value
                if not 1<=w<=16384 or not 1<=h<=16384 or w*h>Image.MAX_IMAGE_PIXELS:
                    raise c.UserError("Choose dimensions within the pixel limit.")
                return im.resize((w,h),Image.Resampling.LANCZOS)
            return im.transpose(getattr(Image.Transpose,value))
        return c.image_write(p,out,change)
    if task=='split':
        p,folder,range_text=args
        r=c.pdf_reader(p)
        rows=[]
        for i in c.pages_from(range_text,len(r.pages)):
            dst=output_name(folder,Path(p).stem,'pdf',f'-p{i+1:03}')
            try:
                c.pdf_edit(p,dst,str(i+1))
                rows.append((str(dst),True))
            except Exception as e:
                rows.append((f'Page {i+1}: {safe_error(e)}',False))
        return rows
    if task=='batch':
        paths,folder,kind,value=args
        rows=[]
        for i,src in enumerate(paths,1):
            p=Path(src)
            ext=p.suffix.lower()[1:]
            try:
                if kind=='convert':
                    out=output_name(folder,p.stem,value)
                    c.image_write(src,out)
                elif kind=='compress':
                    out=output_name(folder,p.stem,ext,'-compressed')
                    run('compress_save',(src,out,'Target size',value,'KB',False))
                elif kind=='pdf':
                    out=output_name(folder,p.stem,'pdf')
                    c.combine([src],out)
                elif kind=='rename':
                    prefix=value
                    if not re.fullmatch(r'[\w -]{0,40}',prefix):
                        raise c.UserError('Use letters, numbers, spaces, underscores or hyphens for the prefix.')
                    out=output_name(folder,f'{prefix}{i:03}',ext)
                    c.duplicate(src,out)
                else:
                    if kind=='resize':
                        im=c.open_image(src)
                        target=tuple(max(1,round(x*value/100)) for x in im.size)
                    else:
                        target=value
                    out=output_name(folder,p.stem,ext,'-resized' if kind=='resize' else '-rotated')
                    run('transform',(src,out,kind,target))
                rows.append((str(out),True))
            except Exception as e:
                rows.append((f'{p.name}: {safe_error(e)}',False))
        return rows
    if task=='zip_folder':
        from .folder_zip import zip_folder
        return zip_folder(*args)
    if task=='read_image_text':
        from .text_ocr import recognize
        return recognize(*args)
    if task=='ocr':
        p,out,engine,lang=args
        text=c.ocr(c.open_image(p),engine,lang)
        return c.safe_output(out,[p],lambda p:p.write_text(text,encoding='utf-8'))
    if task=='text':
        p,out=args
        r=c.pdf_reader(p)
        text='\n\n'.join(page.extract_text() or '' for page in r.pages)
        if not text.strip():
            raise c.UserError("No selectable text was found.")
        return c.safe_output(out,[p],lambda p:p.write_text(text,encoding='utf-8'))
    return {'convert':c.image_write,'pdf':c.combine,'pages':c.pdf_images,'word':c.pdf_to_docx,
            'pdfedit':c.pdf_edit,'searchable':c.searchable_pdf,'duplicate':c.duplicate,'zip':c.zip_copies}[task](*args)

def safe_error(e):
    if isinstance(e,c.UserError):
        return str(e)
    if isinstance(e,FileNotFoundError):
        return "An input or destination is no longer available."
    if isinstance(e,PermissionError):
        return "Windows denied read or write access. Try a different destination and close locked files."
    if isinstance(e,OSError) and getattr(e,'errno',0)==28:
        return "The destination is out of space."
    if isinstance(e,MemoryError):
        return "The worker ran out of memory."
    return f"Couldn't process this file ({type(e).__name__}). Check that the input is valid."

def worker(sender, task, args, staging):
    # Unique name prefix allows the parent to clean this job's uncommitted siblings after a crash/cancel.
    c.STAGING_PREFIX=staging
    try:
        if task=='video_convert':
            from .video import bind_worker_lifetime, convert_video
            from .video_progress import EVENT, SAVED_WITH_DAMAGE
            bind_worker_lifetime()
            damage=[]
            result=convert_video(*args, on_progress=lambda event: sender.send((EVENT,event)),
                                 on_damage=lambda: damage.append(True))
            if damage:
                result=(SAVED_WITH_DAMAGE,result)
        else:
            result=run(task,args)
        sender.send((True,result))
    except Exception as e:
        sender.send((False,safe_error(e)))
    finally:
        sender.close()
