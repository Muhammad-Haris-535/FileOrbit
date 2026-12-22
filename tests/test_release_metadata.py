"""Test Windows identity resources and a non-cryptographic PE table inspector."""
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
from zlib import crc32

ROOT = Path(__file__).resolve().parents[1]

def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

version = load_tool("write-version")
setup = load_tool("inspect-setup")

class ReleaseMetadataTest(unittest.TestCase):
    def test_generate_identity_from_product_for_each_exe(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "bridge").mkdir()
            (root / "bridge" / "launcher.manifest").write_bytes((ROOT / "bridge" / "launcher.manifest").read_bytes())
            product = {"name": "FilesOrbit", "publisher": "FilesOrbit", "version": "0.2.2",
                       "bridge_clsid": "{12345678-12AB-34CD-8081-020304050607}"}
            (root / "product.json").write_text(json.dumps(product), encoding="utf-8")
            version.write_version(root)
            resource = (root / "build" / "version.rcinc").read_text(encoding="ascii")
            self.assertIn('#define FO_WIN_VERSION 0,2,2,0', resource)
            self.assertIn('#define FO_PRODUCT "FilesOrbit"', resource)
            header = (root / "build" / "bridge-clsid.h").read_text(encoding="ascii")
            self.assertIn('FO_BRIDGE_CLSID_W L"{12345678-12AB-34CD-8081-020304050607}"', header)
            self.assertIn('FO_BRIDGE_CLSID_INIT {0x12345678,0x12ab,0x34cd,{0x80,0x81,0x02,0x03,0x04,0x05,0x06,0x07}}', header)
            for item in ("Launcher", "Setup", "Runtime"):
                path = root / "build" / f"{item.lower()}.manifest"
                identity = ET.parse(path).getroot().find(f"{{{version.ASM_V1}}}assemblyIdentity")
                self.assertEqual(identity.get("name"), f"FileOrbit.{item}")
                self.assertEqual(identity.get("version"), "0.2.2.0")
                self.assertEqual(identity.get("processorArchitecture"), "amd64")
            product["version"] = "0.2.99999"
            (root / "product.json").write_text(json.dumps(product), encoding="utf-8")
            with self.assertRaises(ValueError):
                version.write_version(root)

    def test_reject_unsafe_generated_clsid(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "product.json").write_text(json.dumps({"name": "FileOrbit", "publisher": "FileOrbit",
                "version": "0.2.7", "bridge_clsid": "not a GUID"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Windows GUID"):
                version.write_version(root)
            self.assertFalse((root / "build" / "bridge-clsid.h").exists())

    def test_worker_crc_detects_mixed_or_partial_builds(self):
        header, payload = bytes(512), b"fresh installer worker" * 64
        expected=crc32(payload)
        worker=bytearray(header + payload + struct.pack("<I", expected))
        self.assertEqual(setup.check_unsigned_worker_crc(worker), expected)
        worker[650] ^= 1
        with self.assertRaisesRegex(ValueError, "NSIS worker CRC mismatch"):
            setup.check_unsigned_worker_crc(worker)
        with self.assertRaisesRegex(ValueError, "Truncated"):
            setup.check_unsigned_worker_crc(worker[:512])

    def test_distinguish_absent_truncated_and_present_win_certificate_records(self):
        # Structural recognition only; no synthetic artifact is claimed to be signed.
        data = bytearray(256)
        slot = 112+8*4
        self.assertFalse(setup.has_certificate_table(data, 0))
        struct.pack_into("<II", data, slot, 248, 16)
        with self.assertRaisesRegex(AssertionError, "Malformed"):
            setup.has_certificate_table(data, 0)
        struct.pack_into("<II", data, slot, 240, 16)
        struct.pack_into("<IHH", data, 240, 16, 0x200, 2)
        self.assertTrue(setup.has_certificate_table(data, 0))

if __name__ == "__main__":
    unittest.main()
