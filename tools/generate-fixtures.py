"""Generate redistributable synthetic fixtures without downloading data."""
import argparse
from hashlib import file_digest
import io
from pathlib import Path
import random
import zipfile

from PIL import Image, ImageDraw
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, RectangleObject

def generate(root):
    root.mkdir(parents=True,exist_ok=True)
    images=[]
    a=Image.new('RGBA',(960,640))
    d=ImageDraw.Draw(a)
    for i,alpha in enumerate((50,101,153,204,255)):
        d.rounded_rectangle((80+150*i,190,180+150*i,450),22,fill=(30+26*i,110,230,alpha))
    p=root/'Alpha-bars.png'; a.save(p); images.append(p)
    rng=random.Random(4815)
    a=Image.frombytes('RGB',(1920,1200),rng.randbytes(1920*1200*3))
    p=root/'Upload-limit.jpg'; a.save(p,quality=96); images.append(p)
    a=Image.new('RGB',(900,600),'white')
    draw=ImageDraw.Draw(a)
    draw.polygon([(120,300),(440,120),(440,230),(770,230),(770,370),(440,370),(440,480)],fill='#3264E8')
    p=root/'EXIF-6.jpg'; exif=a.getexif(); exif[274]=6; a.save(p,exif=exif); images.append(p)
    w=PdfWriter()
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    for i,label in enumerate(('ALPHA-101','BRAVO-202','CHARLIE-303'),1):
        page=w.add_blank_page(width=612,height=792)
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
        stream=DecodedStreamObject()
        stream.set_data(f'BT /F1 24 Tf 72 690 Td ({label}) Tj 0 -44 Td (Total: {i*2500:,} PKR) Tj ET'.encode())
        page[NameObject('/Contents')]=stream
    p=root/'Three-markers.pdf'; w.write(p); images.append(p)
    h=['Synthetic FileOrbit fixtures','Alpha-bars: transparent PNG 960 by 640.','EXIF-6: 600 by 900 when oriented.','Three-markers: three US Letter pages with editable text.','Upload-limit: high-detail input; use original kit for the exact 200 KB assertion.']
    (root/'Expected.txt').write_text('\n'.join(h)+'\n')
    (root/'SHA256.txt').write_text(''.join(f'{file_digest(p.open("rb"),"sha256").hexdigest()}  {p.name}\n' for p in images))
    return root

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--zip',type=Path)
    args=parser.parse_args()
    root=generate(args.folder)
    if args.zip:
        with zipfile.ZipFile(args.zip,'w',zipfile.ZIP_DEFLATED) as z:
            for p in sorted(root.iterdir()):
                if p.name in {'Alpha-bars.png','Upload-limit.jpg','EXIF-6.jpg','Three-markers.pdf','Expected.txt','SHA256.txt'}:
                    z.write(p,p.name)
