"""Selection validation, wheel geometry and dispatch rules."""
import struct
from pathlib import Path
from .core import family, UserError

MAX_ITEMS=100
MAX_REQUEST=2_000_000
TARGETS={'JPG':'jpg','PNG':'png','WebP':'webp','BMP':'bmp','TIFF':'tiff','AVIF':'avif','ICO':'ico'}

def decode_overlay_request(data):
    if not 20<=len(data)<=MAX_REQUEST:
        raise UserError("Invalid selection message size.")
    tag,x,y,n,flags=struct.unpack_from('<4siiII',data)
    if tag not in (b'FO01',b'FO02') or n>MAX_ITEMS or flags not in (0,1,2) or (flags!=0 and n) or (not flags and not n):
        raise UserError("Invalid selection header.")
    pos=20
    bounds=None
    if tag==b'FO02':
        if len(data)<36 or flags or not n:
            raise UserError("Invalid icon-bounds message.")
        l,t,r,b=struct.unpack_from('<iiii',data,pos)
        if 8<=r-l<=700 and 8<=b-t<=700 and all(abs(q)<=131072 for q in (l,t,r,b)):
            bounds=(l,t,r,b)
        elif (l,t,r,b)!=(0,0,0,0):
            raise UserError("Invalid source icon bounds.")
        pos+=16
    paths=[]
    for _ in range(n):
        if pos+4>len(data):
            raise UserError("Incomplete selection.")
        length,=struct.unpack_from('<I',data,pos)
        pos+=4
        count=length*2
        if not length or pos+count>len(data) or length>32767:
            raise UserError("Invalid path length.")
        p=data[pos:pos+count].decode('utf-16-le')
        pos+=count
        from pathlib import PureWindowsPath
        if '\x00' in p or not PureWindowsPath(p).is_absolute() or p.startswith(('\\\\.\\','\\\\?\\GLOBALROOT')):
            raise UserError("The file path is not supported.")
        paths.append(p)
    if pos!=len(data):
        raise UserError("Unexpected selection data.")
    return paths,(x,y),flags,bounds

def decode_request(data):
    """Compatibility helper for the original shell transport tests."""
    return decode_overlay_request(data)[:3]

def is_folder(path):
    try:
        p=Path(path)
        if not p.is_absolute() or not p.name or p.parent == p:
            return False
        import stat
        info=p.lstat()
        return stat.S_ISDIR(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400
    except (OSError,ValueError):
        return False

def capabilities(paths):
    # Read filesystem metadata only for actual paths, never guess by suffix.
    folders=[is_folder(path) for path in paths] if 0<len(paths)<=MAX_ITEMS else []
    if any(folders):
        return ['Compress to ZIP','More'] if len(paths)==1 else []
    types={family(p) for p in paths}
    if not paths or len(paths)>MAX_ITEMS or 'other' in types:
        return []
    if types=={'video'} and len(paths)==1:
        return ['Convert to MP4','Convert Video','More']
    if 'video' in types:
        return ['Create ZIP','More']
    if types=={'image'}:
        if len(paths)>1:
            return ['Combine to PDF','Convert All','Compress All','Separate PDFs','Resize All','Rotate All','Rename Copies','More']
        items=['To PDF','Change Format','Compress','Crop','Resize','Rotate','Text Reader','More']
        if Path(paths[0]).suffix.lower()=='.ico':
            items.remove('Compress')
        return items
    if types=={'pdf'}:
        return (['To Images','To Word','Compress','Split','Merge','Organize','Protect','More']
                if len(paths)==1 else ['Merge','Create ZIP','More'])
    return ['Combine to PDF','Create ZIP','More']
