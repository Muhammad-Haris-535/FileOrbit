#!/usr/bin/env bash
# Deliberate offline-runtime preparation, before regular FileOrbit packaging.
# Vendor archives may be populated from the separately pinned public origins.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
work="${OCR_BUILD_WORK:-$root/build/ocr-native}"
cache="$root/build/ocr-downloads"
stage="$root/build/ocr-runtime"
mkdir -p "$work" "$cache"
work="$(cd "$work" && pwd)"
cc="${OCR_CC:-x86_64-w64-mingw32-gcc}"
cxx="${OCR_CXX:-x86_64-w64-mingw32-g++}"
rc="${OCR_RC:-x86_64-w64-mingw32-windres}"
: "${CMAKE:=cmake}"
: "${OCR_BUILD_JOBS:=6}"
for x in "$cc" "$cxx" "$rc" "$CMAKE" ninja; do command -v "$x" >/dev/null; done
python3 - "$root/tools/windows-ocr-source.lock.json" "$cache" "$work/source" <<'PY'
from hashlib import file_digest
import json
from pathlib import Path
import shutil
import sys
import tarfile
from urllib.request import urlopen
lock, cache, source = map(Path, sys.argv[1:])
source.mkdir(exist_ok=True)
for name, info in json.loads(lock.read_text()).items():
    target = cache / name
    if not target.exists():
        tmp = target.with_name(name + '.part')
        with urlopen(info['url'], timeout=90) as stream, tmp.open('wb') as out:
            shutil.copyfileobj(stream, out)
        tmp.replace(target)
    with target.open('rb') as file:
        if file_digest(file, 'sha256').hexdigest() != info['sha256']:
            raise SystemExit(f'Invalid locked OCR asset: {name}')
    if name.endswith('.tar.gz'):
        with tarfile.open(target, 'r:gz') as archive:
            stem = source / archive.getmembers()[0].name.split('/')[0]
            if not stem.exists():
                archive.extractall(source, filter='data')
PY
cd "$work"
export SOURCE_DATE_EPOCH=1784937600
mkdir -p bin
# A standalone MinGW installation may expose only the chosen POSIX variant;
# zlib's explicit resource command invokes its unsuffixed compiler name.
if ! command -v x86_64-w64-mingw32-gcc >/dev/null; then
  ln -sfn "$(command -v "$cc")" bin/x86_64-w64-mingw32-gcc
  export PATH="$PWD/bin:$PATH"
fi
# Tesseract uses the MSVC-capitalized library name. The lowercase MinGW
# import library is the same Windows component on a case-sensitive host.
ws2="$("$cc" -print-file-name=libws2_32.a)"
if [[ -f "$ws2" ]]; then
  ln -sfn "$(realpath "$ws2")" bin/libWs2_32.a
fi
export LIBRARY_PATH="$PWD/bin${LIBRARY_PATH:+:$LIBRARY_PATH}"
cat > toolchain.cmake <<TOOLCHAIN
set(CMAKE_SYSTEM_NAME Windows)
set(CMAKE_SYSTEM_PROCESSOR x86_64)
set(CMAKE_C_COMPILER "$cc")
set(CMAKE_CXX_COMPILER "$cxx")
set(CMAKE_RC_COMPILER "$rc")
set(CMAKE_FIND_ROOT_PATH "$PWD/out")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)
TOOLCHAIN
common=(-G Ninja -DCMAKE_TOOLCHAIN_FILE="$PWD/toolchain.cmake" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PWD/out" -DCMAKE_PREFIX_PATH="$PWD/out" -DCMAKE_INTERPROCEDURAL_OPTIMIZATION=OFF -DBUILD_SHARED_LIBS=OFF '-DCMAKE_C_FLAGS_RELEASE=-O2 -DNDEBUG' '-DCMAKE_CXX_FLAGS_RELEASE=-O2 -DNDEBUG' "-DCMAKE_EXE_LINKER_FLAGS=-static -s -Wl,--no-insert-timestamp -L$PWD/bin")
zlib=(-DZLIB_LIBRARY="$PWD/out/lib/libzlibstatic.a" -DZLIB_INCLUDE_DIR="$PWD/out/include")
for src in zlib-1.3.1 libpng-1.6.56 leptonica-1.86.0 tesseract-5.5.3; do
  case $src in
    zlib*) options=(-DZLIB_BUILD_EXAMPLES=OFF);;
    libpng*) options=(-DPNG_SHARED=OFF -DPNG_TESTS=OFF -DPNG_TOOLS=OFF -DPNG_STATIC=ON "${zlib[@]}");;
    leptonica*) options=(-DSW_BUILD=OFF -DENABLE_GIF=OFF -DENABLE_JPEG=OFF -DENABLE_TIFF=OFF -DENABLE_WEBP=OFF -DENABLE_OPENJPEG=OFF -DPNG_LIBRARY="$PWD/out/lib/libpng16.a" "${zlib[@]}");;
    tesseract*) options=(-DLEPT_TIFF_RESULT=1 -DSW_BUILD=OFF -DGRAPHICS_DISABLED=ON -DDISABLED_LEGACY_ENGINE=ON -DENABLE_LTO=OFF -DENABLE_NATIVE=OFF -DBUILD_TRAINING_TOOLS=OFF -DDISABLE_TIFF=ON -DDISABLE_ARCHIVE=ON -DDISABLE_CURL=ON -DENABLE_PRECOMPILED_HEADERS=OFF -DENABLE_UNITY_BUILD=OFF -DLeptonica_DIR="$PWD/out/lib/cmake/leptonica");;
  esac
  "$CMAKE" -S "source/$src" -B "build/$src" "${common[@]}" "${options[@]}"
  "$CMAKE" --build "build/$src" --parallel "$OCR_BUILD_JOBS"
  "$CMAKE" --install "build/$src"
done
scratchStage="$(mktemp -d "$root/build/.ocr-stage.XXXXXX")"
trap 'rm -rf -- "$scratchStage"' EXIT
mkdir -p "$scratchStage"/{tessdata,licenses}
cp out/bin/tesseract.exe "$scratchStage/"
cp -R source/tesseract-5.5.3/tessdata/{configs,tessconfigs,pdf.ttf} "$scratchStage/tessdata/"
cp "$cache"/{eng,urd}.traineddata "$scratchStage/tessdata/"
cp source/tesseract-5.5.3/{LICENSE,AUTHORS} "$scratchStage/licenses/"
cp source/leptonica-1.86.0/leptonica-license.txt "$scratchStage/licenses/"
cp source/libpng-1.6.56/LICENSE "$scratchStage/licenses/libpng-LICENSE"
cp source/zlib-1.3.1/LICENSE "$scratchStage/licenses/zlib-LICENSE"
cp "$cache/models-LICENSE" "$scratchStage/licenses/tessdata_fast-LICENSE"
cp "$root/tools/windows-ocr-source.lock.json" "$scratchStage/licenses/sources.json"
python3 "$root/tools/verify-ocr-runtime.py" "$scratchStage" --write-lock
rm -rf -- "$stage"
mv -- "$scratchStage" "$stage"
printf 'Locked Windows OCR runtime prepared in %s\n' "$stage"
