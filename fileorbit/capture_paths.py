"""Common path and no-overwrite helpers for explicit local capture actions."""
from datetime import datetime
import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path, PureWindowsPath
import uuid

from .platform import bind_winapi

_FOLDERS = {
    "pictures": ("Pictures", "33e28130-4e1e-4676-835a-98395c3bc3bb"),
    "videos": ("Videos", "18989b1d-99b5-455b-841c-ab7c74e4ddfc"),
}


def media_folder(kind):
    """Use the user's configured Windows shell folder, not an app-owned path."""
    label, guid = _FOLDERS[kind.lower()]
    if os.name != "nt":
        return Path.home() / label
    shell = ct.WinDLL("shell32", use_last_error=True)
    ole = ct.WinDLL("ole32")
    lookup = bind_winapi(shell, "SHGetKnownFolderPath", ct.c_long,
                         ct.c_void_p, wt.DWORD, wt.HANDLE, ct.POINTER(ct.c_void_p))
    free = bind_winapi(ole, "CoTaskMemFree", None, ct.c_void_p)
    ident = (ct.c_ubyte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    result = ct.c_void_p()
    try:
        if lookup(ct.byref(ident), 0x4000, None, ct.byref(result)) != 0 or not result.value:
            raise OSError(f"Windows did not provide your {label} folder.")
        folder = Path(ct.wstring_at(result))
    finally:
        if result.value:
            free(result)
    kernel = ct.WinDLL("kernel32")
    drive_type = bind_winapi(kernel, "GetDriveTypeW", wt.UINT, wt.LPCWSTR)
    if not folder.anchor or (folder.drive or "").startswith("\\\\") or drive_type(folder.anchor) not in (2, 3, 6):
        raise OSError(f"Your {label} folder is not on a writable local drive.")
    return folder


def timestamped_stem(prefix, now=None):
    return f'{prefix} {(now or datetime.now()):%Y-%m-%d %H-%M-%S}'


def fresh_path(folder, stem, suffix):
    """First unused name; still use publish_new at the moment of commit."""
    leaf = stem + suffix
    if not stem or not suffix.startswith(".") or (
        leaf != PureWindowsPath(leaf).name or any(c in leaf for c in '<>:"/\\|?*\x00')
    ):
        raise ValueError("Expected a single Windows filename.")
    directory = Path(folder)
    for index in range(10_000):
        candidate = directory / (leaf if not index else f"{stem} ({index + 1}){suffix}")
        if not os.path.lexists(candidate):
            return candidate
    raise OSError("No unused filename is available in this folder.")


def publish_new(temp, dest):
    """Atomically publish a completed capture without replacing an existing file."""
    temp, dest = Path(temp), Path(dest)
    if temp.parent != dest.parent:
        raise ValueError("Capture must be staged inside its destination folder.")
    if os.name == "nt":
        os.rename(temp, dest)  # Windows rejects an existing destination.
    else:
        os.link(temp, dest)
        temp.unlink()
    return dest
