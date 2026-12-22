#!/usr/bin/env bash
# Reuse the offline runtimes from a previously verified Windows installer stage.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${CXX:=x86_64-w64-mingw32-g++}"
: "${WINDRES:=x86_64-w64-mingw32-windres}"
: "${MAKENSIS:=makensis}"
base="$(realpath "${1:?Path to the prior build/stage directory}")"
mkdir -p build/stage build/out
exec 9>build/.package.lock
flock -n 9
python - "$base"/payload <<'PY'
from hashlib import file_digest
from pathlib import Path
import json, sys
root=Path(sys.argv[1])
index=json.loads((root/'payload-sha256.json').read_text())
files={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
if files-{'payload-sha256.json'} != set(index):
    raise SystemExit('Baseline payload contains missing or extra files')
for part,digest in index.items():
    with (root/part).open('rb') as f:
        assert file_digest(f,'sha256').hexdigest()==digest, part
print(f'Baseline: verified {len(index)} payload files')
PY
cp -a "$base"/payload build/stage/
python tools/write-version.py
readarray -t meta < <(python -c 'import json; p=json.load(open("product.json"));print(p["name"],p["publisher"],p["version"],p["bridge_clsid"],sep="\n")')
cp fileorbit/*.py build/stage/payload/fileorbit/
cp product.json build/stage/payload/
common=(-std=c++17 -O2 -Wall -Wextra -Werror -DUNICODE -D_UNICODE -D_WIN32_WINNT=0x0A00 -static -static-libgcc -static-libstdc++ -Wl,--no-insert-timestamp)
(
 cd bridge
 "$WINDRES" -O coff resources.rc ../build/menu.o
 "$WINDRES" -O coff launcher.rc ../build/launcher.o
 "$WINDRES" -O coff runtime.rc ../build/runtime.o
 "$CXX" "${common[@]}" -shared bridge.cpp ../build/menu.o -o ../build/stage/payload/FileOrbitBridge.dll -lole32 -luuid -lshlwapi -luser32 -lgdi32 -lshell32
 "$CXX" "${common[@]}" -municode -mwindows launcher.cpp ../build/launcher.o -o ../build/stage/FileOrbit.exe -luser32 -lshell32 -ladvapi32 -lole32 -luuid
 "$CXX" "${common[@]}" -municode -mwindows runtime.cpp ../build/runtime.o -o ../build/stage/payload/runtime/FileOrbitRuntime.exe -lshell32
)
python - <<'PY'
from hashlib import file_digest
from pathlib import Path
import json
root=Path('build/stage/payload')
index={}
for p in sorted(root.rglob('*')):
    if p.is_file() and p.name!='payload-sha256.json':
        with p.open('rb') as f:
            index[p.relative_to(root).as_posix()] = file_digest(f,'sha256').hexdigest()
(root/'payload-sha256.json').write_text(json.dumps(index,indent=2)+'\n')
print(f'Regenerated manifest for {len(index)} payload files.')
PY
stem="FilesOrbit-Setup-${meta[2]}-win-x64.exe"
path="$PWD/build/out/$stem"
stage="$PWD/build/stage"
engine="$PWD/build/installer-engine.exe"
(cd installer && "$MAKENSIS" -V3 "-DPRODUCT_NAME=${meta[0]}" "-DPUBLISHER=${meta[1]}" "-DVERSION=${meta[2]}" "-DCLSID=${meta[3]}" "-DOUTFILE=$engine" "-DSTAGE=$stage" fileorbit.nsi)
(
 cd installer
 "$WINDRES" -O coff setup.rc ../build/setup-res.o
 "$CXX" "${common[@]}" -municode -mwindows setup.cpp ../build/setup-res.o -o "$path" -lcomctl32 -lgdiplus -lole32 -luser32 -lgdi32 -lshell32 -ladvapi32 -luuid
)
python tools/inspect-setup.py "$path" "$engine" --require-unsigned
(cd build/out && sha256sum "$stem" > "$stem.sha256")
