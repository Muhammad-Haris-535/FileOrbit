"""Validate the isolated Windows OCR payload before copying it to the app."""
from hashlib import file_digest
import argparse
import json
from pathlib import Path
import struct


def manifest(directory):
    required = ('tesseract.exe', 'tessdata/eng.traineddata', 'tessdata/urd.traineddata',
                'tessdata/configs/tsv', 'tessdata/configs/pdf', 'tessdata/pdf.ttf',
                'licenses/LICENSE', 'licenses/sources.json', 'licenses/libpng-LICENSE',
                'licenses/zlib-LICENSE', 'licenses/leptonica-license.txt',
                'licenses/tessdata_fast-LICENSE')
    if not all((directory / name).is_file() for name in required):
        raise ValueError('Offline OCR runtime is incomplete. Run tools/build-ocr-windows.sh first.')
    exe = directory / 'tesseract.exe'
    with exe.open('rb') as f:
        if f.read(2) != b'MZ':
            raise ValueError('Offline OCR executable is not PE.')
        f.seek(60)
        f.seek(struct.unpack('<I', f.read(4))[0])
        if f.read(6) != b'PE\0\0\x64\x86':
            raise ValueError('Offline OCR executable is not AMD64.')
    hashes = {}
    for p in sorted(directory.rglob('*')):
        if p.is_symlink() or p.suffix.lower() in ('.dll', '.cmd', '.ps1', '.bat') or (p.suffix.lower() == '.exe' and p != exe):
            raise ValueError('Unexpected executable or link in OCR payload.')
        if p.is_file() and p != directory / 'sha256.json':
            with p.open('rb') as f:
                hashes[p.relative_to(directory).as_posix()] = file_digest(f, 'sha256').hexdigest()
    expected = json.loads((Path(__file__).with_name('windows-ocr-source.lock.json')).read_text(encoding='utf-8'))
    for name in ('eng.traineddata', 'urd.traineddata'):
        if hashes[f'tessdata/{name}'] != expected[name]['sha256']:
            raise ValueError(f'Offline OCR model does not match its release lock: {name}')
    if hashes['licenses/tessdata_fast-LICENSE'] != expected['models-LICENSE']['sha256']:
        raise ValueError('Offline OCR model license does not match its release lock.')
    return hashes


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('directory', type=Path)
    p.add_argument('--write-lock', action='store_true')
    args = p.parse_args()
    hashes = manifest(args.directory)
    lock = args.directory / 'sha256.json'
    if args.write_lock:
        lock.write_text(json.dumps(hashes, indent=2) + '\n', encoding='utf-8')
    elif hashes != json.loads(lock.read_text(encoding='utf-8')):
        raise SystemExit('Offline OCR runtime failed its stage checksum comparison.')
    print(f'Offline OCR: verified {len(hashes)} files; tesseract.exe SHA-256 {hashes["tesseract.exe"]}')
