#!/usr/bin/env bash
# Rebuild the standalone, unmodified LGPL Windows tools from the supplied
# FFmpeg 8.1.4 release tarball. Run with x86_64 MinGW-w64 GCC on PATH.
set -euo pipefail
src=${1:?Pass the extracted ffmpeg-8.1.4 directory}
cd "$src"
./configure --target-os=mingw64 --arch=x86_64 --cross-prefix=x86_64-w64-mingw32- \
  --cc="${MINGW_CC:-x86_64-w64-mingw32-gcc}" --enable-cross-compile \
  --disable-autodetect --disable-network --disable-doc --disable-debug --disable-x86asm \
  --disable-ffplay --disable-encoders \
  --enable-encoder=h264_mf,mpeg4,aac,mpeg2video,mp2,wmv2,wmav2,pcm_s16le \
  --enable-mediafoundation --enable-d3d11va --extra-ldflags=-static
make -j"${JOBS:-4}" ffmpeg.exe ffprobe.exe
