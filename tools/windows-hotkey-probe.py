"""Disposable Windows/Wine QA: inject F8 and verify native shortcut delivery."""
import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
import sys
import time
import tkinter as tk
import traceback

from fileorbit.hotkeys import (
    CAPTURE_MODIFIERS, CAPTURE_SLOTS, CONTROL_ALT, SELECTION_SLOTS, HotkeyWindow,
    capture_key_code,
)
from fileorbit.platform import bind_winapi


def exercise():
    root=tk.Tk()
    root.title('FilesOrbit shortcut QA')
    root.geometry('260x90')
    root.update()
    root.focus_force()

    hot=HotkeyWindow(root)
    blocker=HotkeyWindow(root)
    called=[]
    capture=lambda:called.append('capture')
    wheel=lambda:called.append('wheel')
    default=capture_key_code('F8')
    alternate=capture_key_code('F7')
    assert hot.bind(CAPTURE_SLOTS,CAPTURE_MODIFIERS,default,capture)
    assert hot.bind(SELECTION_SLOTS,CONTROL_ALT,0x20,wheel)
    assert blocker.bind((6001,6002),0,alternate,lambda:None)
    assert not hot.bind(CAPTURE_SLOTS,CAPTURE_MODIFIERS,alternate,capture)

    key_event=bind_winapi(ct.windll.user32,'keybd_event',None,wt.BYTE,wt.BYTE,
                          wt.DWORD,ct.c_size_t)

    def press(*codes):
        for key in codes:
            key_event(key,0,0,0)
        for key in reversed(codes):
            key_event(key,0,2,0)

    def expect(expected):
        end=time.monotonic()+4
        while time.monotonic()<end:
            root.update()
            if called==expected:
                return
            time.sleep(.015)
        raise AssertionError(f'Expected {expected}, received {called}')

    try:
        press(default)
        expect(['capture'])
        press(0x11,0x12,0x20)
        expect(['capture','wheel'])
        blocker.close()
        assert hot.bind(CAPTURE_SLOTS,CAPTURE_MODIFIERS,alternate,capture)
        press(alternate)
        expect(['capture','wheel','capture'])
    finally:
        blocker.close()
        hot.close()
        root.destroy()
    return 'PASS: bare F8 opened capture handling, Ctrl+Alt+Space still opened the Explorer wheel handler, blocked F7 preserved F8, and F7 worked after rebind.'


if __name__=='__main__':
    report=Path(sys.argv[1])
    try:
        report.write_text(exercise()+'\n',encoding='utf-8')
    except BaseException:
        report.write_text(traceback.format_exc(),encoding='utf-8')
        raise
