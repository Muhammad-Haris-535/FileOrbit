"""Verify the installed version before the installer flips its active pointer."""
from hashlib import file_digest
import json
from pathlib import Path
import struct
import sys

def main():
    root=Path(__file__).resolve().parent
    manifest=json.loads((root/'payload-sha256.json').read_text(encoding='utf-8'))
    for relative,digest in manifest.items():
        p=root/relative
        if not p.is_file() or file_digest(p.open('rb'),'sha256').hexdigest()!=digest:
            print('A packaged file did not match its SHA-256:',relative)
            return 1
    for relative in ('runtime/python.exe','runtime/pythonw.exe','runtime/FileOrbitRuntime.exe','FileOrbitBridge.dll','ocr/tesseract.exe'):
        with (root/relative).open('rb') as h:
            if h.read(2)!=b'MZ':
                return 2
            h.seek(60)
            offset=struct.unpack('<I',h.read(4))[0]
            h.seek(offset)
            if h.read(6)!=b'PE\x00\x00\x64\x86':
                return 2
    for relative in ('ocr/tessdata/eng.traineddata','ocr/tessdata/urd.traineddata',
                     'ocr/tessdata/configs/tsv','ocr/tessdata/configs/pdf','ocr/tessdata/pdf.ttf'):
        if relative not in manifest or not (root/relative).stat().st_size:
            print('Missing offline OCR asset:',relative)
            return 5
    import tkinter
    from PIL import features
    import pywintypes
    from fileorbit import core, platform
    for f in ('jpg','webp','avif','libtiff'):
        if not features.check(f):
            print('Missing image codec:',f)
            return 3
    print('FilesOrbit offline payload SHA-256, PE x64 and engine imports verified.')
    return 0

if __name__=='__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print('Offline engine error:',type(exc).__name__,str(exc))
        sys.exit(4)
