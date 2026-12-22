#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${CXX:=x86_64-w64-mingw32-g++}"
: "${WINDRES:=x86_64-w64-mingw32-windres}"
: "${MAKENSIS:=makensis}"
: "${MSIEXTRACT:=msiextract}"
: "${PYTHON:=python3}"
if [[ "${FILEORBIT_REQUIRE_SIGNING:-0}" != 0 ]]; then
  printf '%s\n' 'Signed release requested; use build.ps1 with a trusted Windows signing identity.' >&2
  exit 2
fi
printf '%s\n' 'Building an UNSIGNED FilesOrbit test installer.' >&2
mkdir -p build
# The NSIS output and staging paths are shared by builds in this checkout.
# Reject overlap before either run can truncate the other's worker.
exec 9>build/.package.lock
if ! flock -n 9; then
  printf '%s\n' 'Another FileOrbit package build is running in this checkout.' >&2
  exit 3
fi
mkdir -p build/{downloads,wheels314,stage,out,tcl}
"$PYTHON" tools/write-version.py
"$PYTHON" tools/fetch.py
"$PYTHON" -m pip download --only-binary=:all: --no-deps --platform win_amd64 --python-version 3.14 --implementation cp --abi cp314 --dest build/wheels314 -r tools/windows-pins.txt
"$MSIEXTRACT" -C "$PWD/build/tcl" "$PWD/build/downloads/tcltk.msi" >/dev/null
readarray -t meta < <("$PYTHON" -c 'import json; p=json.load(open("product.json"));print(p["name"],p["publisher"],p["version"],p["bridge_clsid"],sep="\n")')
"$CXX" --version | head -1
"$MAKENSIS" -VERSION; echo
(
 cd bridge
 "$WINDRES" -O coff resources.rc ../build/menu.o
 "$WINDRES" -O coff launcher.rc ../build/launcher.o
 "$WINDRES" -O coff runtime.rc ../build/runtime.o
 common=(-std=c++17 -O2 -Wall -Wextra -Werror -DUNICODE -D_UNICODE -D_WIN32_WINNT=0x0A00 -static -static-libgcc -static-libstdc++ -Wl,--no-insert-timestamp)
 "$CXX" "${common[@]}" -shared bridge.cpp ../build/menu.o -o ../build/stage/FileOrbitBridge.dll -lole32 -luuid -lshlwapi -luser32 -lgdi32 -lshell32
 "$CXX" "${common[@]}" -municode -mwindows launcher.cpp ../build/launcher.o -o ../build/stage/FileOrbit.exe -luser32 -lshell32 -ladvapi32 -lole32 -luuid
 "$CXX" "${common[@]}" -municode -mwindows runtime.cpp ../build/runtime.o -o ../build/stage/FileOrbitRuntime.exe -lshell32
)
"$PYTHON" tools/stage.py
stem="FilesOrbit-Setup-${meta[2]}-win-x64.exe"
path="$PWD/build/out/$stem"
stage="$PWD/build/stage"
(cd installer && "$MAKENSIS" -V3 "-DPRODUCT_NAME=${meta[0]}" "-DPUBLISHER=${meta[1]}" "-DVERSION=${meta[2]}" "-DCLSID=${meta[3]}" "-DOUTFILE=$PWD/../build/installer-engine.exe" "-DSTAGE=$stage" fileorbit.nsi)
(
 cd installer
 "$WINDRES" -O coff setup.rc ../build/setup-res.o
 "$CXX" -std=c++17 -O2 -Wall -Wextra -Werror -DUNICODE -D_UNICODE -D_WIN32_WINNT=0x0A00 -static -static-libgcc -static-libstdc++ -Wl,--no-insert-timestamp -municode -mwindows setup.cpp ../build/setup-res.o -o "$path" -lcomctl32 -lgdiplus -lole32 -luser32 -lgdi32 -lshell32 -ladvapi32 -luuid
)
"$PYTHON" tools/inspect-setup.py "$path" build/installer-engine.exe --require-unsigned
(cd build/out && sha256sum "$stem" > "$stem.sha256")
