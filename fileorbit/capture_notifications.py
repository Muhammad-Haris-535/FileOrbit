"""Best-effort local Windows notification for a published screen recording."""

from pathlib import Path
import stat

from . import platform

_TITLE = "FilesOrbit · Recording saved"
# NOTIFYICONDATAW.szInfo has 256 UTF-16 code units, including its terminator.
_MESSAGE_UNITS = 255
_VIDEO_SUFFIXES = {".avi", ".mp4", ".mkv", ".wmv", ".webm"}


def recording_path_message(destination):
    """Return the exact Windows path if it fits, or show its identifiable tail.

    Explorer's native tray notification has a bounded message. The recording
    receipt always exposes the unabridged path independently of this text.
    """
    path = str(destination)
    encoded = path.encode("utf-16-le", errors="surrogatepass")
    if len(encoded) <= 2 * _MESSAGE_UNITS:
        return path

    # Cut whole Python characters rather than splitting a UTF-16 surrogate
    # pair. Preserve the end of the path, which includes the recording name.
    allowed = _MESSAGE_UNITS - 1
    suffix = []
    for character in reversed(path):
        units = 2 if ord(character) > 0xFFFF else 1
        if units > allowed:
            break
        allowed -= units
        suffix.append(character)
    return "…" + "".join(reversed(suffix))


def notify_recording_saved(app, destination):
    """Submit one native shell notification from the app's resident tray icon.

    Call only with the final file returned from the worker's successful publish,
    not with a staging file or from an error/cancel branch. False means
    submission was skipped or a backend error was raised; true does not mean the
    OS actually displayed a banner (e.g. Windows Do Not Disturb may suppress it).
    """
    if not platform.WINDOWS:
        return False
    tray = getattr(app, "tray", None)
    if tray is None or not tray.HAS_NOTIFICATION or not tray.visible:
        return False
    filepath = Path(destination)
    if not filepath.is_absolute() or filepath.suffix.lower() not in _VIDEO_SUFFIXES:
        return False
    try:
        info = filepath.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
            return False
        # On Windows pystray.Icon.notify uses Shell_NotifyIconW with NIF_INFO
        # against its existing icon. No process, registration, or network needed.
        tray.notify(recording_path_message(filepath), title=_TITLE)
    except (OSError, RuntimeError, ValueError):
        return False
    return True
