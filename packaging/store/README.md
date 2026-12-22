# FilesOrbit 1.2.0.0 — private Microsoft Store candidate

Upgrades the Windows x64 product Microsoft Store ID 9PFSBD6CSSWJ. The exact original published-candidate manifest is kept except for the higher version, the 1.2.0 bridge DLL path, and the Windows 10 22H2 minimum (build 19045). This is a compatibility candidate for Windows 10 22H2 / Windows 11, not evidence of working installation. The Previous candidate's MaxVersionTested field remains unchanged; actual Windows verification for this build did not occur.

## Rebuild
Use the exact private 1.1.4 standalone source and complete verified 1.1.4 payload, the previously delivered Store MSIX source bundle, the exact old FilesOrbit 1.0.0.0 x64 MSIX, GNU MinGW x86_64, and Microsoft's MSIX SDK with the XML validation parser enabled (`--pack`). SDK snapshot: 25a65f5c1690930813bcc10cdf1d59fa865f2bb1. Follow this sequence in a clean working directory containing this kit:

1. Run `python3 stage-store.py "$PWD" <standalone-source-root> <standalone-1.1.4-payload> <previous-store-source-zip> <previous-store-msix>`.
2. Copy `overlay/bridge/*` to `native/bridge/` and `overlay/fileorbit/*` into `package/versions/1.2.0/fileorbit/`. The defaults copied by stage-store.py are superseded by this kit's final overlay. The exact verified manifest and assets are derived from the prior Store package. This public source tree does not include the private packaging inputs or any distributable binaries.
3. Run `bash build-store.sh <makemsix-path> <standalone-1.1.4-payload> <previous-store-msix>`. It recompiles and verifies the package. Its `-ss` flag only permits unpacking the intentionally unsigned file for inspection and is not an installation or signing step.

FilesOrbit still needs native testing, Windows SDK validation and WACK, and the user's own Partner Center submission against the existing listing. This package is intentionally unsigned; it is not an ordinary installable Setup.exe. Packaged app uses local user data and optional Startup. No Firebase or install telemetry. Donation is an informational web link, not payment checkout. The linked developer footer is in the standalone installer and is not part of Windows' Store install/uninstall UI.

## Microsoft compatibility references
- Explorer extension schema: https://learn.microsoft.com/en-us/uwp/schemas/appxpackage/uapmanifestschema/element-desktop4-fileexplorercontextmenus
- File/folder item type schema: https://learn.microsoft.com/en-us/uwp/schemas/appxpackage/uapmanifestschema/element-desktop5-itemtype
- Packaged COM surrogate schema: https://learn.microsoft.com/en-us/uwp/schemas/appxpackage/uapmanifestschema/element-com-surrogateserver
- Screen capture exclusion API: https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwindowdisplayaffinity
- Package version numbering: https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/package-version-numbering
