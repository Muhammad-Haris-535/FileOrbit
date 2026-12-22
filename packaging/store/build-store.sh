#!/usr/bin/env bash
# Compile the package-aware, x64 bridge and launcher, then run local Store package checks.
set -euo pipefail
: "${CXX:=x86_64-w64-mingw32-g++-posix}"
: "${WINDRES:=x86_64-w64-mingw32-windres}"
base=$(cd "$(dirname "$0")" && pwd)
tool=$(realpath "$1"); original=$(realpath "$2"); older=$(realpath "$3")
root="$base/package"; version="$root/versions/1.2.0"
(
    cd "$base/native"
    python3 tools/write-version.py
    cd bridge
    "$WINDRES" -O coff resources.rc ../build/menu.o
    "$WINDRES" -O coff launcher.rc ../build/launcher.o
    "$WINDRES" -O coff runtime.rc ../build/runtime.o
    args=(-std=c++17 -O2 -Wall -Wextra -Werror -DUNICODE -D_UNICODE -D_WIN32_WINNT=0x0A00 -DFILESORBIT_MSIX -static -static-libgcc -static-libstdc++ -Wl,--no-insert-timestamp)
    "$CXX" "${args[@]}" -shared bridge.cpp ../build/menu.o -o "$version/FileOrbitBridge.dll" -lole32 -luuid -lshlwapi -luser32 -lgdi32 -lshell32
    "$CXX" "${args[@]}" -municode -mwindows launcher.cpp ../build/launcher.o -o "$root/FileOrbit.exe" -luser32 -lshell32 -ladvapi32 -lole32 -luuid -lruntimeobject
    "$CXX" "${args[@]}" -municode -mwindows runtime.cpp ../build/runtime.o -o "$version/runtime/FileOrbitRuntime.exe" -lshell32
    cp "$root/FileOrbit.exe" "$root/FilesOrbitStartup.exe"
)
PYTHONDONTWRITEBYTECODE=1 python3 - "$version" "$original" <<'PY'
from pathlib import Path
from hashlib import file_digest
import json,sys
p,orig=map(Path,sys.argv[1:])
f=p/'payload-sha256.json'
old=json.loads((orig/f.name).read_text())
actual={}
for entry in sorted(p.rglob('*')):
    if entry.is_file() and entry != f:
        with entry.open('rb') as stream:
            actual[entry.relative_to(p).as_posix()]=file_digest(stream,'sha256').hexdigest()
delta={k for k,v in actual.items() if old.get(k)!=v}
assert delta=={'fileorbit/context_view.py','fileorbit/capture_palette.py','fileorbit/platform.py','fileorbit/feedback.py','fileorbit/feedback_panel.py','FileOrbitBridge.dll','runtime/FileOrbitRuntime.exe','product.json'},delta
removed=old.keys()-actual.keys()
duplicate_template='runtime/Lib/site-packages/docx/templates/default-docx-template/'
assert removed and all(k.startswith(duplicate_template) for k in removed),removed
assert 'runtime/Lib/site-packages/docx/templates/default.docx' in actual
print(f'Omitted {len(removed)} loose authoring-template duplicates (reserved MSIX relationship paths); required default.docx archive unchanged.')
for k in delta:
    if k.endswith('.py'): compile((p/k).read_bytes(),k,'exec')
f.write_text(json.dumps(actual,indent=2)+'\n')
print(f'Payload checks: {len(actual)} entries, only expected MSIX changes: {sorted(delta)}')
PY
mkdir -p "$base/delivery"
file="$base/delivery/FilesOrbit-Store-1.2.0.0-Win10-22H2-Win11-x64-Candidate.msix"
test ! -e "$file"
"$tool" pack -d "$root" -p "$file"
"$tool" unpack -p "$file" -d "$base/roundtrip" -ss
PYTHONDONTWRITEBYTECODE=1 python3 "$base/verify-blockmap.py" "$file"
PYTHONDONTWRITEBYTECODE=1 python3 "$base/verify-lineage.py" "$older" "$file"
python3 - "$root" "$base/roundtrip" <<'PY'
from hashlib import file_digest
from pathlib import Path
import sys
root,unpacked=map(Path,sys.argv[1:])
contents=sorted(p.relative_to(root) for p in root.rglob('*') if p.is_file())
def sha(p):
    with p.open('rb') as f: return file_digest(f,'sha256').hexdigest()
assert all(sha(root/p)==sha(unpacked/p) for p in contents)
print(f'Microsoft SDK unpack round trip byte-identical for {len(contents)} staged files.')
PY
sha256sum "$file"
wc -c "$file"
