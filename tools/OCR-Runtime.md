# Rebuilding and checking offline OCR

FileOrbit 0.2.6 ships a private Windows x64 Tesseract executable and English/Urdu
models. It does not require an existing Windows Tesseract installation, fetch
language data, or send an image anywhere. The Text Reader sends PNG pixels to
Tesseract over standard input and receives word coordinates over standard output.
The image's original filename is not supplied to the OCR process.

## Build

The source bundle includes the exact staged runtime in `vendor/ocr/`. The
FileOrbit Windows and Linux packaging paths use that sealed runtime; they don't
need to compile Tesseract.

For an independent source rebuild on a Linux x86-64 host, install CMake,
Ninja, Python 3.12+, and the MinGW-w64 x64 GCC, G++, and windres tools. When
appropriate set `OCR_CC=x86_64-w64-mingw32-gcc-posix` and
`OCR_CXX=x86_64-w64-mingw32-g++-posix`. The tools can be on a private
`PATH`; no system installation step happens on the FileOrbit user's computer.

```sh
bash tools/build-ocr-windows.sh
python3 tools/verify-ocr-runtime.py build/ocr-runtime
```

The optional downloads only run at build time. For an offline rebuild, populate
`build/ocr-downloads/` with the exact filenames and SHA-256 digests in
`tools/windows-ocr-source.lock.json`. The resulting stage contains the Windows
engine, Tesseract configuration files, language files, and included license
notices. To reuse a separately audited rebuild, replace `vendor/ocr/` with its
verified `build/ocr-runtime/` directory, refresh the audited full-tree hashes
in `tools/windows-ocr.lock.json`, then rerun ordinary packaging.
The existing source bundle's sealed engine is the reference binary; binary
bytes from a different compiler or CMake release need not be identical.

The unmodified Tesseract 5.5.3, Leptonica 1.86.0, libpng 1.6.56 and zlib 1.3.1
sources are statically linked for the reader. The upstream artifacts and exact
versions are in the lock above. Curl and libarchive support, training utilities,
debug viewer, legacy recognition, and Leptonica codecs other than PNG were
excluded. This doesn't limit FileOrbit's image input formats: Pillow normalizes
images before OCR. Licenses for the engine, models and upstream libraries are
included in the staged `ocr/licenses/` folder; the MinGW runtime components
use MinGW-w64 terms and the GCC Runtime Library Exception as applicable (see
the application's Third-Party Notices).

## Reproduce the feature check

The source includes generated English and Urdu fixture images under
`tests/fixtures/ocr/`. For example, select `sample-en.png` from FileOrbit's
Explorer menu, choose **Read image text**, drag across only the second line, and
press **Copy text**. Paste should yield exactly `Pick only these words`.
Clicking only the first word yields `Pick`. You can also select just part
of the recognized text pane and then copy it.

For automated tests, set `FILEORBIT_TEST_OCR` to the absolute path of a local
Tesseract executable, or leave it unset to use Tesseract from PATH.
`FILEORBIT_TEST_OCR_URDU=1` enables the Urdu check when its model is installed.
`FILEORBIT_TEST_OCR_UI=1` requires a working graphical display and exercises
the actions picker through the clipboard. Use `FILEORBIT_TEXT_READER_SCREENSHOT`
to capture that test's actual modal. Run:

```sh
python3 -m unittest discover -s tests -p 'test_text_reader.py' -v
```

OCR quality depends on the image, print style and language. The release
fixtures cover clean printed text; they do not establish accurate recognition
of handwriting or stylized Nastaliq.
