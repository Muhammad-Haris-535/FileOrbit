# FileOrbit 0.2.7

FileOrbit is an offline Windows x64 utility for image, PDF, and folder actions. The setup bundle includes its runtime; no user-installed Python is required. This build is unsigned unless built with an authorized Authenticode identity.

## What changed

- Right-click the folder icon and choose **FileOrbit: Folder tools**, then **ZIP folder**. The verified ZIP appears beside that folder. It includes nested files and empty folders. FileOrbit never overwrites a prior archive or follows symlinks/junctions.
- **Read image text** on the image wheel opens Text Reader and recognizes text locally. Drag across the image to select text, then copy the selection or copy all text. **Duplicate** moved to **More**.
- The FileOrbit form panels use one neutral palette, with a close ×, rounded buttons, and styled selection controls. Windows file pickers and accessibility fallbacks still use system controls.
- Short action labels wrap instead of being cut off. Hover over an action or select it with the keyboard to read what it does before clicking.
- Setup upgrades the Explorer file-menu registration to a fresh bridge identity. This addresses an older FileOrbit DLL remaining cached with its white icon after an upgrade. Folder tools use a dedicated menu command that does not rely on that DLL.
- The branded uninstall dialog has **Uninstall** and **Cancel**. Uninstall proceeds directly after confirmation and preserves preferences, original files, and exports.

- The right-click wheel opens again after an export. The wheel and receipt can
  no longer change each other's Windows drawing function declarations.
- The selected monitor gets a gently blurred, lightly darkened backdrop only
  while the wheel is visible; the wheel itself stays sharp. The capture is
  one-time and in-memory. No screen image is saved or sent. Unsupported
  capture and accessibility settings fall back to simple dimming.

- The compact main wheel uses joined, neutral translucent glass sectors with an illuminated round preview well. Light catches the bevels on hover without introducing a color tint. The real selected file and its name are shown inside the well. PNG transparency and image aspect ratio are retained; the PDF preview is rendered from page one. The wheel never replaces the desktop wallpaper. Previews are decoded by offline workers; motion is elapsed-time based and reverses on close. Escape and outside click dismiss; F6 shows the keyboard-accessible list. The desktop dimmer and compact foreground scene are separate Win32 composition surfaces.
- File Explorer's classic shell command passes an icon rectangle when its local folder view provides a verified match. Unsupported Explorer view modes, multi-selection and the file picker use a safe invocation-point fallback rather than an invented icon position. Windows 11 still uses **Show more options** for this package.
- The export result is a compact confirmation with visual status and access to the saved file or its folder.
- The installer keeps one native window and reuses its premultiplied alpha back buffer. Install/extraction/validation/registration runs off the UI thread, and the success state requires the active registry version to match the build. Its two switches retain the current registration choices on upgrade. FileOrbit's custom form panels use a rounded and shadowed alpha backing around real Tk controls; native Windows file pickers and high-contrast system UI retain their OS presentation.
- FileOrbit runs silently in the notification area when startup is enabled (the default for new installations). If you previously turned startup off, an upgrade respects that choice. Use the Start menu to open the file picker, or exit from the tray. The core image/PDF processing, app path and settings format are unchanged.

## Build and validate

- On Windows, use CPython 3.14 x64, NSIS 3.11 and MinGW-w64 GCC and run `powershell -File build.ps1`. See [Windows code signing](tools/Signing-Windows.md) for signing the complete release with a trusted identity.
- On Linux, use `bash tools/build-linux.sh` with the AMD64 MinGW cross toolchain, NSIS 3.11 and msiextract. This path intentionally produces an unsigned private build. It fetches hash-locked vendor inputs and writes the release installer to `build/out`. Do not distribute the intermediate NSIS worker.
- Run `python -m unittest discover -s tests -v`. Set `FILEORBIT_TEST_KIT` to the separate synthetic test-kit ZIP to include conversion regressions. A local Linux Tesseract enables the Linux OCR tests. The Windows bundle includes a hash-locked offline Tesseract runtime and English and Urdu models. No engine download is needed at runtime.
- Run `python tools/inspect-setup.py build/out/FileOrbit-Setup-0.2.7-win-x64.exe build/installer-engine.exe` to verify the wrapper and payload identity. The Windows checks in `tools/windows-smoke.ps1` and `tools/windows-ui-capture.ps1` are optional and must only run on a disposable or specifically authorized Windows desktop. Use synthetic files and a clean background for recordings.
- To regenerate transparent icon assets from the submitted source artwork, install CairoSVG 2.8.2 in a developer environment and run `python tools/render-brand.py`.

For exact build and test outcomes, see the accompanying release verification report.

The glass materials contain no desktop or selected-file pixels. Regenerate the standard 8-sector and hub textures with `python -c "from fileorbit.orbit_render import bake_standard_tiles; bake_standard_tiles()"`. With the synthetic kit, `python tools/wheel-reference-evidence.py --kit /path/to/test-kit.zip --out build/preview` renders the actual app composition on a labeled test background.

## Product website

The Expo / React Native Web product site lives in [website](website/). It explains every Image and PDF action with real, synthetic-workflow screenshots and includes the Explorer and folder ZIP tools.

```sh
cd website
npm ci
npm test
npm run build
```

The static build is written to `website/dist`. Set `EXPO_PUBLIC_REPOSITORY_URL` and `EXPO_PUBLIC_DOWNLOAD_URL` at build time only after the corresponding GitHub repository and release asset are published. No account-specific links are embedded in the checked-in source.
