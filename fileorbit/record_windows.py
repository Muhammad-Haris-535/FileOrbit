"""Windows-only recording sources. Selected windows never fall back to the desktop."""
import ctypes as ct
from ctypes import wintypes as w
import os
from dataclasses import dataclass

from . import platform as win

EXCLUDE = 0x11


@dataclass(frozen=True)
class Source:
    kind: str
    title: str
    bounds: tuple
    hwnd: int = 0
    pid: int = 0
    tid: int = 0

    @property
    def size(self):
        left, top, right, bottom = self.bounds
        return right-left, bottom-top


def overlaps(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def inside(a, b):
    return b[0] <= a[0] < a[2] <= b[2] and b[1] <= a[1] < a[3] <= b[3]


class Windows:
    def __init__(self):
        self.user = ct.WinDLL("user32", use_last_error=True)
        self.gdi = ct.WinDLL("gdi32", use_last_error=True)
        self.dwm = ct.WinDLL("dwmapi", use_last_error=True)
        self.get_rect = self.u("GetWindowRect", w.BOOL, w.HWND, ct.POINTER(w.RECT))
        self.is_window = self.u("IsWindow", w.BOOL, w.HWND)
        self.is_visible = self.u("IsWindowVisible", w.BOOL, w.HWND)
        self.is_iconic = self.u("IsIconic", w.BOOL, w.HWND)
        self.thread_pid = self.u("GetWindowThreadProcessId", w.DWORD, w.HWND, ct.POINTER(w.DWORD))
        self.get_attr = win.bind_winapi(self.dwm, "DwmGetWindowAttribute", ct.c_long,
                                       w.HWND, w.DWORD, ct.c_void_p, w.DWORD)
        self.affinity = self.u("GetWindowDisplayAffinity", w.BOOL, w.HWND, ct.POINTER(w.DWORD))
        self.metric = self.u("GetSystemMetrics", ct.c_int, ct.c_int)

    def u(self, name, result, *args):
        return win.bind_winapi(self.user, name, result, *args)

    def g(self, name, result, *args):
        return win.bind_winapi(self.gdi, name, result, *args)

    def bounds(self, hwnd):
        r = w.RECT()
        return (r.left, r.top, r.right, r.bottom) if self.get_rect(hwnd, ct.byref(r)) else None

    def owner(self, hwnd):
        pid = w.DWORD()
        tid = self.thread_pid(hwnd, ct.byref(pid))
        return pid.value, tid

    def is_capturable(self, hwnd):
        if not self.is_window(hwnd) or not self.is_visible(hwnd) or self.is_iconic(hwnd):
            return False
        cloaked = w.DWORD()
        if self.get_attr(hwnd, 14, ct.byref(cloaked), ct.sizeof(cloaked)) == 0 and cloaked.value:
            return False
        affinity = w.DWORD()
        return not (self.affinity(hwnd, ct.byref(affinity)) and affinity.value)

    def exclude(self, hwnd):
        # Older Win10 versions treat 0x11 like WDA_MONITOR (a visible black box).
        import sys
        if sys.getwindowsversion().platform_version[2] < 19041:
            return False
        # On supported Windows builds DWM is always on. Its legacy query can
        # return a manifest-dependent false value even when composition is active.
        setter = self.u("SetWindowDisplayAffinity", w.BOOL, w.HWND, w.DWORD)
        readback = w.DWORD()
        return bool(setter(hwnd, EXCLUDE) and self.affinity(hwnd, ct.byref(readback))
                    and readback.value == EXCLUDE)

    def current_excluded(self, hwnd):
        affinity = w.DWORD()
        return bool(self.affinity(hwnd, ct.byref(affinity)) and affinity.value == EXCLUDE)

    def check_indicator(self, hwnd, source):
        if not self.is_window(hwnd) or not self.is_visible(hwnd) or self.is_iconic(hwnd):
            return False
        if source.kind == "window":
            return hwnd != source.hwnd
        bounds = self.bounds(hwnd)
        return bool(bounds and (not overlaps(bounds, source.bounds) or self.current_excluded(hwnd)))

    def desktop(self):
        x, y = self.metric(76), self.metric(77)
        return x, y, x + self.metric(78), y + self.metric(79)

    def monitors(self):
        class Info(ct.Structure):
            _fields_ = [("length", w.DWORD), ("monitor", w.RECT), ("work", w.RECT),
                        ("flags", w.DWORD), ("device", w.WCHAR * 32)]

        callback_type = ct.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ct.POINTER(w.RECT), w.LPARAM)
        enumerator = self.u("EnumDisplayMonitors", w.BOOL, w.HDC, ct.c_void_p, callback_type, w.LPARAM)
        get_info = self.u("GetMonitorInfoW", w.BOOL, w.HMONITOR, ct.POINTER(Info))
        monitors = []

        @callback_type
        def callback(handle, _dc, _rect, _data):
            i = Info()
            i.length = ct.sizeof(i)
            if get_info(handle, ct.byref(i)):
                rect = lambda r: (r.left, r.top, r.right, r.bottom)
                monitors.append((rect(i.monitor), rect(i.work), bool(i.flags & 1)))
            return True

        enumerator(None, None, callback, 0)
        return sorted(monitors, key=lambda v: (not v[2], v[0]))

    def windows(self):
        callback_type = ct.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        enumerator = self.u("EnumWindows", w.BOOL, callback_type, w.LPARAM)
        get_title = self.u("GetWindowTextW", ct.c_int, w.HWND, w.LPWSTR, ct.c_int)
        desktop = self.desktop()
        result = []

        @callback_type
        def callback(hwnd, _data):
            try:
                if not self.is_capturable(hwnd):
                    return True
                pid, tid = self.owner(hwnd)
                if not pid or pid == os.getpid():
                    return True
                bounds = self.bounds(hwnd)
                if not bounds or not overlaps(bounds, desktop) or min(bounds[2]-bounds[0], bounds[3]-bounds[1]) < 48:
                    return True
                title = ct.create_unicode_buffer(384)
                get_title(hwnd, title, len(title))
                if title.value.strip() and title.value not in ("Program Manager", "Task Switching"):
                    result.append(Source("window", title.value, bounds, hwnd, pid, tid))
                return len(result) < 200
            except Exception:
                # A disappearing window cannot prevent other windows from being listed.
                return True

        enumerator(callback, 0)
        return result


class FrameGrabber:
    def __init__(self, api, source, owner_pid):
        self.api, self.source, self.owner_pid = api, source, owner_pid
        self.dc = self.mem = self.bitmap = self.previous = None
        self.bits = ct.c_void_p()
        self.width, self.height = source.size
        self.object = api.g("SelectObject", w.HGDIOBJ, w.HDC, w.HGDIOBJ)
        self.delete_object = api.g("DeleteObject", w.BOOL, w.HGDIOBJ)
        self.delete_dc = api.g("DeleteDC", w.BOOL, w.HDC)
        self.release_dc = api.u("ReleaseDC", ct.c_int, w.HWND, w.HDC)
        self.blit = api.g("BitBlt", w.BOOL, w.HDC, *(ct.c_int,)*4,
                          w.HDC, ct.c_int, ct.c_int, w.DWORD)
        self.printwindow = api.u("PrintWindow", w.BOOL, w.HWND, w.HDC, w.UINT)
        self.flush = api.g("GdiFlush", w.BOOL)
        self.pump_size = self.width * self.height * 4
        if min(self.width, self.height) < 2 or max(self.width, self.height) > 8192 or self.pump_size > 140_000_000:
            raise OSError("Select a smaller recording area (up to 8K).")
        try:
            getdc = api.u("GetDC", w.HDC, w.HWND)
            self.dc = getdc(None)
            create = api.g("CreateCompatibleDC", w.HDC, w.HDC)
            self.mem = create(self.dc) if self.dc else None
            create_dib = api.g("CreateDIBSection", w.HBITMAP, w.HDC, ct.c_void_p,
                               w.UINT, ct.POINTER(ct.c_void_p), w.HANDLE, w.DWORD)
            info = (ct.c_long * 10)(40, self.width, -self.height, 32 << 16 | 1)
            self.bitmap = create_dib(self.dc, ct.byref(info), 0, ct.byref(self.bits), None, 0) if self.mem else None
            self.previous = self.object(self.mem, self.bitmap) if self.bitmap else None
            if not all((self.dc, self.mem, self.bitmap, self.previous, self.bits.value)):
                raise OSError("Windows could not allocate the recording surface.")
        except BaseException:
            self.close()
            raise

    def frame(self):
        from PIL import Image
        source = self.source
        if source.kind == "window":
            if not self.api.is_capturable(source.hwnd) or self.api.owner(source.hwnd) != (source.pid, source.tid) or source.pid == self.owner_pid:
                raise OSError("The selected window was closed, minimized, or no longer allows capture.")
            bounds = self.api.bounds(source.hwnd)
            if not bounds or (bounds[2]-bounds[0], bounds[3]-bounds[1]) != source.size:
                raise OSError("The selected window changed size. Start a new recording at its new size.")
            # Both render modes target the exact selected HWND. Classic Window
            # painting is useful for apps not supporting full-content painting.
            # Neither mode ever samples the desktop as a fallback.
            for flags in (2, 0):
                ct.memset(self.bits, 0, self.pump_size)
                ok = self.printwindow(source.hwnd, self.mem, flags)
                if not self.api.is_capturable(source.hwnd) or self.api.owner(source.hwnd) != (source.pid, source.tid):
                    raise OSError("The selected window changed or no longer allows capture.")
                if ok:
                    self.flush()
                    im = Image.frombytes("RGB", source.size, ct.string_at(self.bits, self.pump_size), "raw", "BGRX")
                    if im.getbbox() is not None:
                        return im
            raise OSError("This window returned no capturable content. FilesOrbit did not record your desktop instead.")
        if source.kind not in ("region", "monitor") or not inside(source.bounds, self.api.desktop()):
            raise OSError("The display layout changed. Select the recording area again.")
        left, top, _right, _bottom = source.bounds
        # Deliberately no CAPTUREBLT: leave separately composited overlays out.
        if not self.blit(self.mem, 0, 0, self.width, self.height,
                         self.dc, left, top, 0x00CC0020):
            raise OSError("Windows did not provide a recording frame.")
        self.flush()
        return Image.frombytes("RGB", source.size, ct.string_at(self.bits, self.pump_size), "raw", "BGRX")

    def close(self):
        if self.mem and self.previous:
            self.object(self.mem, self.previous)
            self.previous = None
        if self.bitmap:
            self.delete_object(self.bitmap)
            self.bitmap = None
        if self.mem:
            self.delete_dc(self.mem)
            self.mem = None
        if self.dc:
            self.release_dc(None, self.dc)
            self.dc = None
