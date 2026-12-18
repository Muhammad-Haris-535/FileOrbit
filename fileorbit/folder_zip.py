"""Make a verified ZIP of one local folder without changing its contents."""
import os
from pathlib import Path
import shutil
import stat
import zipfile

from .core import UserError, safe_output

ENTRY_LIMIT=100_000
CHUNK=1024*1024


def _plain(info):
    attrs=getattr(info,'st_file_attributes',0)
    if attrs & (0x1000|0x40000|0x400000):
        raise UserError('A folder item is online-only. Make it available offline first.')
    if attrs & 0x400 or stat.S_ISLNK(info.st_mode):
        raise UserError('This folder contains a link or junction. Remove it from the selection before making a ZIP.')
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        raise UserError('This folder contains an item that cannot be archived.')


def zip_folder(source, output):
    src=Path(source)
    dst=Path(output)
    if not src.is_absolute() or not src.name or src.parent==src:
        raise UserError('Choose a local folder, not a drive root.')
    if os.name=='nt':
        from ctypes import windll
        if len(src.drive)!=2 or src.drive[1]!=':' or windll.kernel32.GetDriveTypeW(src.drive+'\\') not in (2,3,5,6):
            raise UserError('Choose a folder on a local drive.')
    _plain(src.lstat())
    # Resolve all root ancestors once. Reject a destination inside the tree,
    # including one addressed by a different spelling or a directory link.
    src=src.resolve(strict=True)
    if not stat.S_ISDIR(src.lstat().st_mode):
        raise UserError('Choose a regular folder.')
    if dst.suffix.lower()!='.zip':
        raise UserError('Use the .zip filename extension.')
    if dst.resolve().is_relative_to(src):
        raise UserError('Save the ZIP outside the source folder.')

    count=0
    def write(temp):
        nonlocal count
        pending=[(src,src.name)]
        with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as archive:
            while pending:
                item,name=pending.pop()
                info=item.lstat()
                _plain(info)
                if stat.S_ISDIR(info.st_mode):
                    archive.mkdir(name)
                    children=[]
                    with os.scandir(item) as entries:
                        for child in entries:
                            if count+len(pending)+len(children)+2>ENTRY_LIMIT:
                                raise UserError('This folder exceeds the 100,000-item ZIP limit.')
                            if '\\' in child.name or ':' in child.name:
                                raise UserError('A file name is not compatible with Windows ZIP archives.')
                            children.append((Path(child.path),f'{name}/{child.name}'))
                    pending.extend(sorted(children,key=lambda pair:pair[1].casefold(),reverse=True))
                else:
                    def open_plain(filename, flags):
                        return os.open(filename,flags|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
                    with open(item,'rb',opener=open_plain) as stream:
                        opened=os.fstat(stream.fileno())
                        _plain(opened)
                        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(info,opened):
                            raise UserError('A file changed while the ZIP was being created.')
                        entry=zipfile.ZipInfo.from_file(item,name)
                        entry.compress_type=zipfile.ZIP_DEFLATED
                        entry._compresslevel=5
                        with archive.open(entry,'w',force_zip64=opened.st_size>=zipfile.ZIP64_LIMIT/2) as compressed:
                            shutil.copyfileobj(stream,compressed,CHUNK)
                        latest=os.fstat(stream.fileno())
                        if (opened.st_size,opened.st_mtime_ns)!=(latest.st_size,latest.st_mtime_ns):
                            raise UserError('A file changed while the ZIP was being created.')
                count+=1

    def validate(temp):
        with zipfile.ZipFile(temp) as archive:
            if len(archive.infolist())!=count or archive.testzip() is not None:
                raise UserError('ZIP integrity verification failed.')

    return safe_output(dst,[src],write,validate)
