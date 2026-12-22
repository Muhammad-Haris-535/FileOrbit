# FilesOrbit: signed Windows releases

The default build is an **unsigned private test** artifact. Do not represent it as
signed or tell users to disable SmartScreen. The version resource company name is
product branding, not proof of a publisher's certificate identity.

## Build an explicitly signed release

On the Windows build machine, first provision a publicly trusted Authenticode
code-signing certificate and its protected key provider in the `My` certificate
store. This build supports protected Windows certificate-store keys; a provider
that only exposes a cloud signing API requires its supported integration instead.
Use a recent Windows SDK SignTool from a trusted path and the Windows build
dependencies listed in the README. The selected certificate's actual subject is
the publisher Windows displays. Do not send the private key, token PIN, or
password in chat, store them in the repository, or add a private root to make a
public installer appear trusted.

For a publisher based in Pakistan, Microsoft Artifact Signing Public Trust is
not currently listed as available. Its Private Trust model does not establish
public Windows trust. Use a publicly trusted code-signing CA that verifies your
legal identity in Pakistan and provides a Windows-compatible signing key, or
distribute through the Microsoft Store. If your CA uses a hardware token or
requires an authorized signing operator, enable access on the signing machine;
do not share the key or PIN.

```powershell
.\build.ps1 -RequireSigned -SigningThumbprint '<certificate thumbprint>'
# Optional: -SigningStore LocalMachine -TimestampUrl '<provider RFC 3161 URL>'
# Optional: -SignTool 'C:\path\to\signtool.exe'
```

The thumbprint is a certificate selector, not a SHA-1 file signature. File and
timestamp digests are SHA-256. The default RFC 3161 service is DigiCert's
published endpoint. Signing sends a cryptographic digest to the timestamp
service, not the file or key. Use an HTTPS timestamp URL if your chosen service
documents one. Without a provisioned signing identity `-RequireSigned` stops
the build; it never falls back to unsigned. `FILEORBIT_REQUIRE_SIGNING=1` is an
equivalent release guard for CI. The Linux path only cross-builds unsigned test
installers and rejects that guard. Run signed and unsigned jobs in separate
workspaces if both are needed.

The build signs and verifies the FilesOrbit launcher, native runtime host and
Explorer DLL before payload hashes are produced. Windows SDK SignTool verifies the result
with the default Authenticode policy, checking every signature and requiring a
timestamp; the build also checks for the exact selected signer and timestamp
certificates. NSIS signs the generated uninstaller and embeds only its verified
bytes. The worker is signed before it is embedded in the GUI installer. The GUI
installer is signed and verified last, before copying the result and its SHA-256
to `build/out/`. No third-party runtime EXE or DLL is re-signed.

## Verify on clean Windows before release

```powershell
signtool verify /pa /all /tw /v .\build\out\FileOrbit-Setup-0.2.8-win-x64.exe
Get-AuthenticodeSignature .\build\out\FileOrbit-Setup-0.2.8-win-x64.exe |
  Select-Object Status, SignerCertificate, TimeStamperCertificate
```

Compare the SHA-256 against the generated checksum. On an authorized disposable
Windows system, test install and upgrade, and use the same validation on the
installed `FileOrbit.exe`, `versions\0.2.8\FileOrbitBridge.dll`,
`versions\0.2.8\runtime\FileOrbitRuntime.exe`, and `Uninstall.exe`. A signer trusted only by specially configured machines is not
appropriate for general distribution. Even valid public signing does not
guarantee an immediate absence of SmartScreen warnings for a new binary, including
one signed with an EV certificate. The verified publisher and the SmartScreen
reputation warning are separate checks.

- [Windows SDK SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool)
- [Microsoft Artifact Signing: Public Trust availability](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart)
- [Microsoft Artifact Signing: trust models](https://learn.microsoft.com/en-us/azure/artifact-signing/concept-trust-models)
- [Microsoft: SmartScreen reputation](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)
- [DigiCert RFC 3161 timestamp authority](https://knowledge.digicert.com/general-information/rfc3161-compliant-time-stamp-authority-server)
