# FilesOrbit private test build: dependencies

The private CPython 3.14.11 x64 runtime and matching Tcl/Tk MSI come from the [PSF release](https://www.python.org/downloads/release/python-31411/). The runtime includes its original license; the Tcl/Tk source and terms are available from [the Tcl/Tk project](https://www.tcl-lang.org/software/tcltk/). The Tcl/Tk MSI does not run on the end user's machine; its runtime files are staged offline.

The exact Windows wheels and SHA-256 digests are in `tools/windows-wheels.lock.json`. The dated packages are sourced from PyPI and each package's original license files and metadata are retained in its `.dist-info` directory (and bundled-license directory where supplied):

- Pillow (HPND/custom permissive; includes native codec notices), with its bundled JPEG, PNG, WebP, AVIF, BMP, TIFF and ICO support.
- pypdf (BSD-3-Clause), pypdfium2/PDFium (Apache/BSD and accompanying PDFium notices).
- python-docx (MIT), lxml (BSD and library notices), typing-extensions (PSF).
- cryptography (Apache-2.0 or BSD), cffi (MIT), pycparser (BSD).
- pystray (LGPL-3.0), PyWin32 (PSF-style), six (MIT). pystray is included unmodified as ordinary replaceable Python source. Corresponding upstream source: [pystray v0.19.5](https://github.com/moses-palmer/pystray/tree/v0.19.5).
- NSIS 3.11 is the build-time installer tool. [NSIS license](https://nsis.sourceforge.io/License).
- MinGW-w64 GCC 14.2 links the two native x64 binaries. [GCC Runtime Library Exception](https://www.gnu.org/licenses/gcc-exception-3.1.html).
- Tesseract 5.5.3 and the English/Urdu tessdata_fast models (Apache-2.0) are bundled for local OCR. The executable is statically linked with Leptonica (BSD-2-Clause), libpng (PNG Reference Library license), zlib (zlib license), and the MinGW runtime. The bundled OCR directory includes third-party licenses; the source-build instructions and pinned inputs accompany the FilesOrbit source. There is no runtime component download.

## Offline video tools in FilesOrbit 1.1.0

FFmpeg and FFprobe 8.1.4, Copyright the FFmpeg developers, licensed under the
GNU Lesser General Public License, version 2.1 or later. FilesOrbit calls
these standalone programs through the command line; it does not load their
libraries into the FilesOrbit application. The bundled binaries are built
without GPL or nonfree components and with network protocols disabled.
They can be replaced independently with compatible binaries.

Complete corresponding source: `third-party-source/ffmpeg-8.1.4.tar.xz`
in the FilesOrbit 1.1.0 source ZIP, also available verbatim from
https://ffmpeg.org/releases/ffmpeg-8.1.4.tar.xz .
Build recipe: `tools/build-ffmpeg-windows.sh` in that source ZIP.
The license text accompanies the Windows binaries in `video-tools`.
