"""Manual Win32-shell probe. Run only in a disposable Windows/Wine QA desktop.

The probe shows one explicitly requested local notification for a generated
test video. It validates Shell_NotifyIconW's returned BOOL, which measures
submission to Explorer, not whether Do Not Disturb allowed a visible banner.
"""

import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

if os.name != "nt":
    raise SystemExit("Run in a Windows QA desktop with a working Explorer tray.")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw
import pystray
from pystray._util import win32
from fileorbit.capture_notifications import notify_recording_saved
from fileorbit.record_avi import AVI


def main():
    shell = win32.Shell_NotifyIcon
    added = []
    notifications = []
    ready = threading.Event()

    def traced(message, data):
        accepted = bool(shell(message, data))
        if message == win32.NIM_ADD:
            added.append(accepted)
        if message == win32.NIM_MODIFY and data.uFlags & win32.NIF_INFO and data.szInfo:
            notifications.append((data.szInfo, data.szInfoTitle, accepted))
        return accepted

    def mark_ready(tray):
        tray.visible = True
        ready.set()

    win32.Shell_NotifyIcon = traced
    image = Image.new("RGBA", (64, 64))
    ImageDraw.Draw(image).ellipse((5, 5, 59, 59), fill="#1c2420", outline="#dae7d9", width=3)
    icon = pystray.Icon("FileOrbitNotificationProbe", image, "FilesOrbit QA")
    try:
        icon.run_detached(setup=mark_ready)
        if not ready.wait(8.0) or not added or not added[-1]:
            raise RuntimeError("Explorer did not accept the test tray icon.")
        with tempfile.TemporaryDirectory(prefix="FilesOrbit QA ") as tmp:
            synthetic_video = Path(tmp).resolve() / "Synthetic recording.avi"
            with synthetic_video.open("wb") as output:
                writer = AVI(output, 48, 32, 10)
                writer.add(writer.encode(Image.new("RGB", (48, 32), "#bcb19a")))
                writer.finish()
            assert notify_recording_saved(SimpleNamespace(tray=icon), synthetic_video)
            assert notifications == [(str(synthetic_video), "FilesOrbit · Recording saved", True)], notifications
            print("Shell_NotifyIconW accepted NIM_ADD and NIM_MODIFY / NIF_INFO.")
            print("The exact synthetic recording path and notification title reached the native shell.")
            time.sleep(3)
    finally:
        icon.stop()
        win32.Shell_NotifyIcon = shell


if __name__ == "__main__":
    main()
