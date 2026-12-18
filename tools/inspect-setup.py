"""Check the exact PE bootstrap resource and x64 architecture without running it."""
from hashlib import sha256
import argparse
from pathlib import Path
import struct
from zlib import crc32

def unpack(fmt,b,i):
    return struct.unpack_from('<'+fmt,b,i)

def has_certificate_table(data, optional_header):
    offset,size=unpack('II',data,optional_header+112+8*4)
    if not offset and not size:
        return False
    # Certificate Table addresses are file positions, not RVAs.
    assert offset>0 and offset%8==0 and size>=8 and offset+size<=len(data), 'Malformed PE certificate table'
    cert_length, revision, kind=unpack('IHH',data,offset)
    assert 8<cert_length<=size and revision==0x200 and kind==2, 'Unexpected certificate record'
    return True

def check_unsigned_worker_crc(worker_data):
    # NSIS CRCCheck force covers every byte after the first 512 up to the
    # stored little-endian CRC. A generic archive extractor may ignore it.
    if len(worker_data)<=516:
        raise ValueError("Truncated NSIS worker.")
    (expected,)=unpack("I",worker_data,len(worker_data)-4)
    actual=crc32(memoryview(worker_data)[512:-4])
    if actual!=expected:
        raise ValueError(f"NSIS worker CRC mismatch: stored {expected:08x}, calculated {actual:08x}.")
    return actual

def inspect(exe,worker,require_signed=None):
    b=exe.read_bytes()
    o=unpack('I',b,0x3c)[0]
    assert b[:2]==b'MZ' and b[o:o+4]==b'PE\0\0'
    machine,n,*_=unpack('HHIIIHH',b,o+4)
    assert machine==0x8664
    plen=unpack('H',b,o+20)[0]
    opt=o+24
    assert unpack('H',b,opt)[0]==0x20b
    subsystem=unpack('H',b,opt+68)[0]
    assert subsystem==2,'not a GUI subsystem executable'
    sections=[]
    for i in range(n):
        j=opt+plen+40*i
        vs,rv,rs,raw=unpack('IIII',b,j+8)
        sections.append((rv,max(vs,rs),raw))
    def loc(rva):
        start,size,raw=next(s for s in sections if s[0]<=rva<s[0]+s[1])
        return raw+rva-start
    resource=loc(unpack('I',b,opt+112+8*2)[0])
    def entries(node):
        j=resource+node
        named,numeric=unpack('HH',b,j+12)
        return dict(unpack('II',b,j+16+8*k) for k in range(named+numeric))
    root=entries(0)
    assert 3 in root and 14 in root,'icon resources missing'
    data=entries(entries(root[10]&0x7fffffff)[201]&0x7fffffff)
    entry=next(iter(data.values()))
    assert not entry&0x80000000
    rva,length=unpack('II',b,resource+entry)
    actual=b[loc(rva):loc(rva)+length]
    assert actual==worker.read_bytes(),'embedded NSIS binary differs'
    outer_certificate=has_certificate_table(b,opt)
    assert actual[:2]==b'MZ'
    worker_header=unpack('I',actual,0x3c)[0]
    assert actual[worker_header:worker_header+4]==b'PE\0\0'
    assert unpack('H',actual,worker_header+4)[0]==0x8664
    worker_certificate=has_certificate_table(actual,worker_header+24)
    if require_signed is not None:
        expected='certificate tables' if require_signed else 'no certificate tables'
        assert outer_certificate==worker_certificate==require_signed, f'Expected {expected} for both wrapper and worker'
    worker_crc=check_unsigned_worker_crc(actual) if not worker_certificate else None
    for ident in range(202,207):
        assert ident in entries(root[10]&0x7fffffff)
    print(f'Installer: {exe.name}')
    print(f'Bytes: {len(b)}')
    print(f'SHA-256: {sha256(b).hexdigest()}')
    if outer_certificate:
        print('PE: AMD64 GUI; Authenticode certificate table present (use SignTool for cryptographic verification).')
    else:
        print('PE: AMD64 GUI; no Authenticode certificate table (unsigned).')
    print(f'Embedded exact AMD64 NSIS worker: {len(actual)} bytes, SHA-256 {sha256(actual).hexdigest()}.')
    print('Embedded worker certificate table:', 'present' if worker_certificate else 'absent')
    if worker_crc is not None:
        print(f'NSIS CRCCheck force verified: {worker_crc:08x}.')
    print('Native icon group and five installer-artwork resources present.')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('exe',type=Path);p.add_argument('worker',type=Path)
    signature=p.add_mutually_exclusive_group()
    signature.add_argument('--require-signed',action='store_const',dest='signed',const=True,default=None)
    signature.add_argument('--require-unsigned',action='store_const',dest='signed',const=False)
    a=p.parse_args();inspect(a.exe,a.worker,a.signed)
