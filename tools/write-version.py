"""Generate Windows resource metadata from the release's only version source."""
import json
from pathlib import Path
import re
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ASM_V1 = "urn:schemas-microsoft-com:asm.v1"

def write_version(root=ROOT):
    spec = json.loads((root / "product.json").read_text(encoding="utf-8"))
    version = spec["version"]
    if not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", version, flags=re.ASCII) or any(
        int(part) > 65535 for part in version.split(".")
    ):
        raise ValueError("FileOrbit release version must have three 16-bit numeric components")
    for key in ("name", "publisher"):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .&(),'_-]{0,79}", spec[key]):
            raise ValueError(f"Invalid {key} for Windows and NSIS metadata")
    clsid = spec["bridge_clsid"]
    if not re.fullmatch(r"\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}", clsid):
        raise ValueError("FileOrbit bridge CLSID must be an uppercase, braced Windows GUID")
    obj = uuid.UUID(clsid)
    tail = ",".join(f"0x{byte:02x}" for byte in obj.bytes[8:])
    guid_initializer = f"{{0x{obj.time_low:08x},0x{obj.time_mid:04x},0x{obj.time_hi_version:04x},{{{tail}}}}}"
    build = root / "build"
    build.mkdir(exist_ok=True)
    # One exact bridge identity shared by the DLL, setup wrapper, NSIS and QA.
    (build / "bridge-clsid.h").write_text(
        f'#pragma once\n#define FO_BRIDGE_CLSID_W L"{clsid}"\n'
        f'#define FO_BRIDGE_CLSID_INIT {guid_initializer}\n', encoding="ascii")
    profile = spec.get("linkedin_profile_url", "")
    # Canonical public profile URL only: no query parameters, userinfo, redirects or shell syntax.
    if not isinstance(profile, str) or (profile and not re.fullmatch(
        r"https://(?:www\.)?linkedin\.com/in/[A-Za-z0-9][A-Za-z0-9-]{0,99}/?", profile, flags=re.ASCII
    )):
        raise ValueError("linkedin_profile_url must be blank or a public https://www.linkedin.com/in/... profile")
    (build / "linkedin-profile.h").write_text(
        f'#pragma once\n#define FO_LINKEDIN_URL L"{profile}"\n', encoding="ascii")
    (build / "linkedin-profile.nsh").write_text(
        f'!define FO_LINKEDIN_URL "{profile}"\n' if profile else "", encoding="ascii")
    quad = version.split(".") + ["0"]
    metadata = (
        f"#define FO_WIN_VERSION {','.join(quad)}\n"
        f"#define FO_VERSION {json.dumps(version)}\n"
        f"#define FO_PRODUCT {json.dumps(spec['name'])}\n"
        f"#define FO_COMPANY {json.dumps(spec['publisher'])}\n"
        """
1 VERSIONINFO
FILEVERSION FO_WIN_VERSION
PRODUCTVERSION FO_WIN_VERSION
FILEOS 0x00040004
FILETYPE FO_FILE_TYPE
BEGIN
 BLOCK "StringFileInfo"
 BEGIN
   BLOCK "040904B0"
   BEGIN
     VALUE "CompanyName", FO_COMPANY
     VALUE "FileDescription", FO_DESCRIPTION
     VALUE "FileVersion", FO_VERSION
     VALUE "InternalName", FO_INTERNAL_NAME
     VALUE "OriginalFilename", FO_ORIGINAL_FILENAME
     VALUE "ProductName", FO_PRODUCT
     VALUE "ProductVersion", FO_VERSION
   END
 END
 BLOCK "VarFileInfo"
 BEGIN
   VALUE "Translation", 0x0409, 1200
 END
END
"""
    )
    (build / "version.rcinc").write_text(metadata, encoding="ascii")
    template = (root / "bridge" / "launcher.manifest").read_text(encoding="utf-8")
    marker = '<assemblyIdentity name="FileOrbit.Launcher" version="1.0.0.0"'
    if template.count(marker) != 1:
        raise ValueError("The application manifest template has no unique identity")
    for filename, component in (("launcher", "Launcher"), ("setup", "Setup"), ("runtime", "Runtime")):
        manifest = template.replace(marker, f'<assemblyIdentity name="FileOrbit.{component}" version="{ ".".join(quad) }"')
        identity = ET.fromstring(manifest).find(f"{{{ASM_V1}}}assemblyIdentity")
        if identity is None or identity.get("processorArchitecture") != "amd64":
            raise ValueError("Generated application manifest is invalid")
        (build / f"{filename}.manifest").write_text(manifest, encoding="utf-8")

if __name__ == "__main__":
    write_version()
