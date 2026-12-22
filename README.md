# FilesOrbit 1.1.3

## Video exports with damaged frames (1.1.3)

The existing Convert to MP4 and Convert Video actions make one forward pass
through the source, automatically skipping invalid packets or concealing damaged
frames as the decoder permits. FilesOrbit does not upload video or alter original
files. The result is saved only after a complete strict video/audio decode and
a duration check when the source length is known. If damaged frames are detected,
a successful export warns that the copy may contain glitches or skipped frames.
Read access failures and substantially incomplete output fail without saving.
The separate recovery prompt described for 1.1.2 is no longer used.

## Video recovery (1.1.2)

Normal conversion remains strict: a verified source decoding fault stops the
job and no partial output is published. If the error indicates damaged source
frames or packets, the progress shelf offers **Recover & convert**. Recovery
requires confirmation and may conceal damaged portions, produce visual/audio
glitches, or skip unusable content. It writes a separate `-recovered` copy only
after a full strict playback decode passes. Original and existing output files
are never overwritten. Recovery is not offered for encoder, file space,
destination, cancellation, or other unclassified failures.


FilesOrbit is an offline Windows x64 utility for image, PDF, and folder actions. The setup bundle includes its runtime; no user-installed Python is required. This build is unsigned unless built with an authorized Authenticode identity.

## FilesOrbit 1.0.0

- **Capture tools:** Press **F8** or open **Capture tools** from the FilesOrbit tray. A glass wheel with the FilesOrbit logo in the center offers Screenshot, Screen recording, and Settings. The existing **Ctrl+Alt+Space** file action shortcut still works.
- **Screenshot:** Drag a rectangle or press Escape to cancel. The original PNG saves to Pictures and is copied to the Windows bitmap clipboard when available. Open the capture preview to crop, draw, highlight, undo or save a separate edited copy.
- **Screen recording:** Preview a region, monitor, or specific visible window before pressing Record. The visible Stop control stays outside the chosen capture or uses operating-system capture exclusion. Recording will not start if no safe indicator placement is available. Silent AVI recordings save to Videos, with a Windows notification showing the destination when the save succeeds. Protected content or a window Windows cannot render may be blank or unavailable; FilesOrbit does not substitute the desktop for a selected window.
- **Settings:** Change the capture shortcut or enable **Run at sign-in**. Setup installs a per-user Windows Startup shortcut when that option is enabled and preserves a previous opt-out. Windows can still disable the entry in Startup Settings.
- **Identity:** The displayed name is **FilesOrbit**. A branded Windows runtime host runs the bundled, unchanged Python runtime; the stable install location and Explorer identity are retained for upgrades.
- **Uninstall:** The branded confirmation closes the resident gracefully and removes app-owned files, shortcuts, and Explorer registration. If an older Explorer DLL is still locked, the app reports pending cleanup and makes one per-user retry at next sign-in. It does not force-restart Explorer or delete original files, captures, exports, or preferences.
- This installer is **unsigned** unless an owner-authorized, publicly trusted Authenticode identity signs it. Setting the app or publisher display name does not resolve the Windows trust warning.

## Earlier changes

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
- Run `python tools/inspect-setup.py build/out/FilesOrbit-Setup-1.0.0-win-x64.exe build/installer-engine.exe` to verify the wrapper and payload identity. The Windows checks in `tools/windows-smoke.ps1` and `tools/windows-ui-capture.ps1` are optional and must only run on a disposable or specifically authorized Windows desktop. Use synthetic files and a clean background for recordings.
- To regenerate transparent icon assets from the submitted source artwork, install CairoSVG 2.8.2 in a developer environment and run `python tools/render-brand.py`.

For exact build and test outcomes, see the accompanying release verification report.

The glass materials contain no desktop or selected-file pixels. Regenerate the standard 8-sector and hub textures with `python -c "from fileorbit.orbit_render import bake_standard_tiles; bake_standard_tiles()"`. With the synthetic kit, `python tools/wheel-reference-evidence.py --kit /path/to/test-kit.zip --out build/preview` renders the actual app composition on a labeled test background.

## FilesOrbit 1.1.0: video conversion

Right-click a single supported video → **FilesOrbit → Convert to MP4**, or select **Other video formats** for MP4, MOV, MKV, AVI, WMV, or MPG. On Windows 11 the entry may be under **Show more options**. You can also choose a video from the tray. The installer includes the offline video engine; no external FFmpeg installation is required.

Common inputs include MP4, MOV, MKV, AVI, WebM, M4V, 3GP, WMV, FLV, and MPEG transport streams. Availability depends on the codec inside the file. This build accepts ordinary local video up to 20 GB with frames up to 40 megapixels. It exports the main video track and first audio track; extra tracks, chapters, and container metadata are not carried over. Originals are never replaced. MP4, MOV and MKV try Windows H.264 with an MPEG-4 video fallback. No videos are uploaded. Files from playlists, links, DRM media, or unsupported codecs are not accepted.

The standalone FFmpeg/FFprobe programs are built from unmodified FFmpeg 8.1.4, licensed LGPL 2.1 or later. Their complete corresponding source tarball and build command are supplied in this source distribution; see **Third-Party-Notices.md**.

## FilesOrbit 1.1.1: conversion progress

Starting a video conversion opens a compact background panel at the bottom
right of the monitor, above the taskbar. The bar uses FFmpeg’s processed media
time and the input duration, not a timer. When the duration is unknown, the
panel shows activity/processed time rather than giving a fictitious percentage.
It only shows 100% after verification and saving. A successful job offers
**Open folder**; ongoing work can be cancelled. Existing image and PDF dialogs
are unchanged.

## FilesOrbit 1.1.4: feedback, support, and developer credit

- **Rate FilesOrbit:** A local 3-day timer starts on first interactive use of this build, not on tray auto-start. The first eligible foreground action opens the prompt. Later snoozes for seven days; Don’t ask again or opening the review link ends the prompt. The Store review URI falls back to the public listing if Windows cannot launch it. The app does not know whether a review was submitted.
- **Support FilesOrbit:** The standalone installer saves a local marker only after a successful install. This marker is retained across repairs and upgrades. Older installations without a stored date start on their first successful 1.1.4 installation, not a guessed historical date. Other launch modes without a marker use first interactive use. The optional prompt waits 10 days and only opens a browser if Donate Now is pressed. Closing/Not now retires it. Two overdue prompts are spaced apart. FilesOrbit never handles bank or card details.
- **Developer credit:** Setup and the uninstall confirmation show “Developed by: Muhammad Haris”. To link only the name, set `linkedin_profile_url` in `product.json` to the developer’s verified canonical HTTPS LinkedIn profile, then rebuild. The build does not guess a URL. An empty setting produces plain text.
- No Firebase, telemetry, analytics, user accounts, install reports, or background network requests were added. The timer and dismissals are stored per Windows account on the device.
- This is a standalone x64 Setup build, distinct from the Microsoft Store listing. The standalone test build is unsigned. The Store MSIX and standalone website download are not replaced by this work.

### Source-only repository

This repository does not ship compiled installers or media-engine executables.
The Windows build requires the AMD64 FFmpeg and FFprobe tools under
`vendor/video-tools/`, as pinned in `tools/windows-video.lock.json`. Use the
verified vendor companion supplied with the private build, or rebuild with
`tools/build-ffmpeg-windows.sh` using the corresponding upstream FFmpeg source.
A rebuilt binary can differ byte-for-byte; verify and deliberately update the
lock file before using it. Do not commit generated release binaries.
