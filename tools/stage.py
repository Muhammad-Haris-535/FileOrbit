"""Reconstruct the private Windows runtime from immutable vendor artifacts."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import zipfile

root=Path(__file__).resolve().parents[1]
build=root/'build'
stage=build/'stage'
payload=stage/'payload'
runtime=payload/'runtime'
tools=root/'tools'

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def unpack(bundle,target,wheel=False):
    with zipfile.ZipFile(bundle) as z:
        for it in z.infolist():
            if it.is_dir():
                continue
            rel=Path(it.filename)
            if rel.is_absolute() or '..' in rel.parts or '\\' in it.filename or ':' in it.filename:
                raise ValueError('Archive path was not safe.')
            if wheel and rel.parts[0].endswith('.data'):
                if len(rel.parts)<3 or rel.parts[1] not in ('purelib','platlib'):
                    continue
                rel=Path(*rel.parts[2:])
            dest=target/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(it) as source,dest.open('wb') as output:
                shutil.copyfileobj(source,output)

def main():
    if payload.exists():
        shutil.rmtree(payload)
    runtime.mkdir(parents=True)
    lock=json.loads((tools/'windows-assets.lock.json').read_text())
    for name,entry in lock.items():
        if digest(build/'downloads'/name)!=entry['sha256']:
            raise ValueError(f'{name} did not match the build lock.')
    unpack(build/'downloads'/'python-embed.zip',runtime)
    for p in (build/'tcl'/'DLLs').iterdir():
        if p.suffix.lower() in ('.dll','.pyd'):
            shutil.copy2(p,runtime/p.name)
    for library in ('Lib/tkinter','tcl'):
        shutil.copytree(build/'tcl'/library,runtime/library)
    pth=next(runtime.glob('python*._pth'))
    stem=pth.stem.removesuffix('.')
    pth.write_text(f'{stem}.zip\n.\n..\nLib\nLib/site-packages\nimport site\n',encoding='ascii')
    site=runtime/'Lib'/'site-packages'
    lock=json.loads((tools/'windows-wheels.lock.json').read_text())
    for name,h in lock.items():
        wheel=build/'wheels314'/name
        if digest(wheel)!=h:
            raise ValueError(f'{name} did not match the build lock.')
        unpack(wheel,site,True)
    ocr_root=root/'vendor'/'ocr'
    ocr_lock=json.loads((tools/'windows-ocr.lock.json').read_text(encoding='utf-8'))
    present={p.relative_to(ocr_root).as_posix():digest(p) for p in ocr_root.rglob('*') if p.is_file()}
    if present!=ocr_lock:
        raise ValueError('Private OCR runtime does not match windows-ocr.lock.json.')
    shutil.copytree(ocr_root,payload/'ocr')
    video_root=root/'vendor'/'video-tools'
    video_lock=json.loads((tools/'windows-video.lock.json').read_text(encoding='utf-8'))
    video_files={p.relative_to(video_root).as_posix():digest(p) for p in video_root.rglob('*') if p.is_file()}
    if video_files!=video_lock:
        raise ValueError('Offline FFmpeg tools do not match windows-video.lock.json.')
    shutil.copytree(video_root,payload/'video-tools')
    for assets in ('Brand','Icons'):
        shutil.copytree(root/assets,payload/assets)
    shutil.copytree(root/'fileorbit',payload/'fileorbit',ignore=shutil.ignore_patterns('__pycache__'))
    for item in ('product.json','launch.py','Third-Party-Notices.md','Test-Guide-Roman-Urdu.md'):
        shutil.copy2(root/item,payload/item)
    shutil.copy2(tools/'verify_payload.py',payload/'verify_payload.py')
    shutil.copy2(stage/'FileOrbitBridge.dll',payload/'FileOrbitBridge.dll')
    shutil.copy2(stage/'FileOrbitRuntime.exe',runtime/'FileOrbitRuntime.exe')
    for path in (stage/'FileOrbit.exe',payload/'FileOrbitBridge.dll',runtime/'pythonw.exe',runtime/'FileOrbitRuntime.exe',payload/'ocr'/'tesseract.exe',payload/'video-tools'/'ffmpeg.exe',payload/'video-tools'/'ffprobe.exe'):
        with path.open('rb') as f:
            if f.read(2)!=b'MZ':
                raise ValueError(f'{path.name} not PE')
            f.seek(60)
            f.seek(struct.unpack('<I',f.read(4))[0])
            if f.read(6)!=b'PE\0\0\x64\x86':
                raise ValueError(f'{path.name} not AMD64')
    hashes={str(p.relative_to(payload)).replace('\\','/'):digest(p) for p in sorted(payload.rglob('*')) if p.is_file()}
    (payload/'payload-sha256.json').write_text(json.dumps(hashes,indent=2)+'\n',encoding='utf-8')
    print(f'Locked Windows x64 stage: {len(hashes)} files, {sum(p.stat().st_size for p in payload.rglob("*") if p.is_file()):,} bytes.')

if __name__=='__main__':
    main()
