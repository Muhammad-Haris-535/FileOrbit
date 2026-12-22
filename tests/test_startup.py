"""FilesOrbit startup preference uses the per-user link and respects Windows toggles."""
from contextlib import nullcontext
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fileorbit import platform as win


class StartupPreferenceTests(unittest.TestCase):
    def test_expected_windows_approval_states(self):
        for status in (2, 6):
            self.assertTrue(win._startup_allowed(status.to_bytes(4, "little")))
        for status in (3, 7):
            self.assertFalse(win._startup_allowed(status.to_bytes(4, "little")))
        self.assertTrue(win._startup_allowed(None))
        self.assertTrue(win._startup_allowed(b"\x03"))

    def test_supported_startup_link_supersedes_the_legacy_run_value(self):
        with tempfile.TemporaryDirectory() as t:
            link = Path(t) / win.STARTUP_LINK
            legacy = link.with_name(win.LEGACY_STARTUP_LINK)
            unrelated = link.with_name("Other App.lnk")
            unrelated.touch()
            approved = win.STARTUP_APPROVED + r"\StartupFolder"
            legacy_approval = win.STARTUP_APPROVED + r"\Run"
            store = {
                (win.RUN, "FileOrbit"): '"C:\\FileOrbit.exe" --tray',
                (legacy_approval, "FileOrbit"): b"\x02\x00\x00\x00",
                (approved, win.STARTUP_LINK): b"\x03\x00\x00\x00",
            }

            def query_value(key, name):
                try:
                    return store[key, name], 0
                except KeyError as err:
                    raise FileNotFoundError from err

            fake_reg = SimpleNamespace(
                HKEY_CURRENT_USER=1, KEY_SET_VALUE=2,
                OpenKey=lambda _root, key, *_flags: nullcontext(key),
                QueryValueEx=query_value,
                DeleteValue=lambda key, name: store.pop((key, name), None),
            )
            with patch.dict(sys.modules, {"winreg": fake_reg}), patch.object(win, "WINDOWS", True), patch.object(win, "_startup_link", return_value=link):
                self.assertTrue(win.startup())  # Legacy upgraded install.
                legacy.touch()
                store[approved, legacy.name] = (3).to_bytes(4, "little")
                self.assertFalse(win.startup())  # Older link owns Windows' saved opt-out.
                store[approved, legacy.name] = (2).to_bytes(4, "little")
                self.assertTrue(win.startup())
                link.touch()
                self.assertFalse(win.startup())  # Windows disabled the current link.
                del store[approved, win.STARTUP_LINK]
                self.assertTrue(win.startup())  # Link enabled; no explicit override.
                self.assertFalse(win.startup(enabled=False))
                self.assertFalse(link.exists())
                self.assertFalse(legacy.exists())
                self.assertTrue(unrelated.exists())
                self.assertNotIn((approved, legacy.name), store)
                self.assertNotIn((win.RUN, "FileOrbit"), store)


if __name__ == "__main__":
    unittest.main()
