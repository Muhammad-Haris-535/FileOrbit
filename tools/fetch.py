"""Fetch only pinned public build artifacts. The product itself never downloads."""
from hashlib import file_digest
import json
from pathlib import Path
import shutil
from urllib.request import urlopen
root=Path(__file__).resolve().parents[1]
d=root/'build'/'downloads'
d.mkdir(parents=True,exist_ok=True)
for name,entry in json.loads((root/'tools'/'windows-assets.lock.json').read_text()).items():
    p=d/name
    if not p.exists():
        temp=p.with_suffix('.part')
        with urlopen(entry['url'],timeout=90) as src,temp.open('wb') as dst:
            shutil.copyfileobj(src,dst)
        temp.replace(p)
    with p.open('rb') as f:
        got=file_digest(f,'sha256').hexdigest()
    if got!=entry['sha256']:
        raise SystemExit(f'Build asset SHA-256 mismatch: {name}')
    print('Verified build input:',name)
