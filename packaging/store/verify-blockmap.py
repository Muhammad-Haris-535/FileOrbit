"""Check MSIX ZIP integrity, payload coverage, block hashes and manifest references."""
import base64
import hashlib
import re
import struct
import sys
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET
from zipfile import ZipFile

NS = 'http://schemas.microsoft.com/appx/manifest/foundation/windows10'
BM = 'http://schemas.microsoft.com/appx/2010/blockmap'
with ZipFile(sys.argv[1]) as z:
    assert z.testzip() is None, 'CRC mismatch'
    names = [n for n in z.namelist() if not n.endswith('/')]
    assert len(names) == len({n.casefold() for n in names}), 'duplicate package paths'
    for n in names:
        q=PurePosixPath(n)
        assert not q.is_absolute() and '..' not in q.parts and '\\' not in n
    assert 'AppxSignature.p7x' not in names, 'unexpected signature on private candidate'
    assert not any(re.match(r'(?i)(?:uninstall|.*setup[-.]|installer-engine)',PurePosixPath(n).name) for n in names if PurePosixPath(n).suffix.lower() in {'.exe','.msi'}), 'installer embedded in payload'
    manifest=ET.fromstring(z.read('AppxManifest.xml'))
    identity=manifest.find(f'{{{NS}}}Identity')
    assert identity is not None and identity.attrib['Name']=='Muhammad-Haris.FilesOrbit'
    assert identity.attrib['Version']=='1.2.0.0' and identity.attrib['ProcessorArchitecture']=='x64'
    assert manifest.find(f'.//{{{NS}}}PublisherDisplayName').text=='Muhammad-Haris'
    blocks=ET.fromstring(z.read('AppxBlockMap.xml'))
    assert blocks.attrib['HashMethod']=='http://www.w3.org/2001/04/xmlenc#sha256'
    verified=set()
    for f in blocks.findall(f'{{{BM}}}File'):
        n=f.attrib['Name'].replace('\\','/')
        assert n not in verified
        verified.add(n)
        with z.open(n) as stream:
            total=0
            for block in f.findall(f'{{{BM}}}Block'):
                data=stream.read(65536); total+=len(data)
                assert base64.b64encode(hashlib.sha256(data).digest()).decode()==block.attrib['Hash'], n
            assert not stream.read(1) and total==int(f.attrib['Size']), n
    assert set(names)-verified <= {'AppxBlockMap.xml','[Content_Types].xml'}
    assert 'AppxManifest.xml' in verified
    for e in manifest.iter():
        keys={'Executable','Path','Square150x150Logo','Square44x44Logo'}
        refs=[v for k,v in e.attrib.items() if k in keys]
        if e.tag.endswith('}Logo'): refs.append(e.text)
        for path in refs:
            n=path.replace('\\','/')
            assert n in names,n
            if n.lower().endswith(('.exe','.dll')):
                with z.open(n) as s:
                    assert s.read(2)==b'MZ', n
                    s.seek(0x3c); off=struct.unpack('<I',s.read(4))[0];s.seek(off)
                    assert s.read(6)==b'PE\0\0\x64\x86', n
    print(f'CRC, SHA-256 block map ({len(verified)} files), manifest paths and AMD64 launch/COM binaries verified.')
