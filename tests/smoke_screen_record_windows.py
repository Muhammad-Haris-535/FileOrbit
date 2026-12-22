"""Interactive Windows ABI smoke on a disposable desktop only.

Usage: run using the bundled Python with repo on sys.path, pass an empty
local output folder. Creates a synthetic target window then starts/stops
a recording through the real FilesOrbit picker. Do not use on owner's
desktop: the synthetic area test briefly records its selected fake window area.
"""
from __future__ import annotations

import json
import multiprocessing as mp
from pathlib import Path
import subprocess
import sys
import time
import tkinter as tk

from fileorbit import dialog_chrome, platform as win, screen_record
from fileorbit.record_windows import overlaps


def target():
    win.dpi()
    from tkinter import ttk
    root = tk.Tk()
    root.title('FilesOrbit synthetic purple recording target')
    root.geometry('362x239+92+180')
    art = tk.Canvas(root, width=362, height=239, bg='#8027a4', highlightthickness=0)
    art.pack(fill='both', expand=True)
    art.create_rectangle(12,12,140,77,fill='#49db30',outline='')
    item = art.create_text(145,123,text='FILE ORBIT TEST TARGET',fill='white',font=('Arial',17,'bold'))
    x = 0
    def animate():
        nonlocal x
        x += 1
        art.itemconfigure(item,text=f'FILE ORBIT TEST: {x:04}')
        root.after(100,animate)
    root.after(100,animate)
    ttk.Label(root,text='Synthetic fixture only').pack()
    root.mainloop()


class App:
    def __init__(self, root):
        self.root = root
        self.ui_font = dialog_chrome.style(root)
        self.errors = []
    def panel(self, title, w=420, h=310):
        d = tk.Toplevel(self.root, bg=dialog_chrome.PANEL)
        d.title(title)
        d.geometry(f'{w}x{h}+500+130')
        return d
    def info(self, title, message, owner=None):
        self.errors.append(str(message))
        print(title+': '+message, flush=True)


def test(output, native_target=None):
    from PIL import Image

    win.dpi()
    root = tk.Tk()
    root.withdraw()
    # Child target in another process. The launch path is identical to main smoke.
    worker = subprocess.Popen([native_target] if native_target else [sys.executable,__file__,'--synthetic-target'])
    app = App(root)
    screen_record.media_folder = lambda kind: output
    result = {}
    recorder = None
    try:
        end = time.monotonic()+12
        selected = None
        while time.monotonic()<end:
            root.update()
            api = screen_record.Windows()
            selected = next((w for w in api.windows() if 'synthetic purple recording target' in w.title),None)
            if selected:
                break
            time.sleep(.15)
        assert selected, 'Synthetic window not found.'
        for mode in (('window',) if native_target else ('region', 'window')):
            app.errors.clear()
            recorder = screen_record.begin_recording(app)
            assert not recorder.active and recorder.dialog, app.errors
            root.update()
            if mode == 'region':
                recorder.set_mode(1)
                l,t,r,b = api.bounds(selected.hwnd)
                recorder.region = (l+35,t+55,r-35,b-40)
                recorder.changed()
            else:
                # An unrelated marker window covers a portion of the target on
                # screen. A selected-window recording must not include it.
                obstacle = tk.Toplevel(root, bg='#DC3018')
                obstacle.overrideredirect(True)
                obstacle.attributes('-topmost', True)
                obstacle.geometry('146x71+178+255')
                obstacle.update()
                recorder.set_mode(2)
                recorder.changed()
                index = next(i for i,s in enumerate(recorder.windows) if s.hwnd == selected.hwnd)
                recorder.selection.current(index)
            recorder.saved = lambda dest, notice: result[mode].update(dest=str(dest), notice=notice)
            result[mode] = {}
            def run_capture():
                recorder.start_button.invoke()
            run_capture()
            end = time.monotonic()+50
            stop_at = None
            while recorder.active and time.monotonic()<end:
                root.update()
                if recorder.indicator and recorder.indicator.winfo_exists() and 'indicator_bounds' not in result[mode]:
                    pos = api.bounds(recorder.handle)
                    result[mode]['indicator_bounds'] = pos
                    result[mode]['source_bounds'] = recorder.source.bounds
                    if mode == 'region':
                        assert not overlaps(pos, recorder.source.bounds), 'Visible indicator must not touch region.'
                if recorder.recording and stop_at is None:
                    stop_at = time.monotonic()+1.4
                if stop_at is not None and time.monotonic() >= stop_at and recorder.indicator and recorder.indicator.winfo_exists():
                    recorder.stop_button.invoke()
                time.sleep(.04)
            assert not recorder.active, (mode,'Worker did not stop')
            assert result[mode].get('dest'), (mode, app.errors, result[mode])
            assert not result[mode].get('notice'), (mode,result[mode]['notice'])
            assert not list(output.glob('*.part'))
            video = Path(result[mode]['dest'])
            payload = video.read_bytes()
            movi = payload.index(b'movi')
            size = int.from_bytes(payload[movi+8:movi+12], 'little')
            import io
            im = Image.open(io.BytesIO(payload[movi+12:movi+12+size]))
            rgb = im.convert('RGB')
            pixels = list(rgb.get_flattened_data()) if hasattr(rgb, 'get_flattened_data') else list(rgb.getdata())
            purple = sum(1 for r,g,b in pixels if 105 <= r <= 150 and 20 <= g <= 66 and 140 <= b <= 198)
            red = sum(1 for r,g,b in pixels if 190 <= r <= 250 and 30 <= g <= 75 and 0 <= b <= 55)
            if mode == 'window':
                assert red < .02*rgb.width*rgb.height, ('desktop obstacle leaked into window', red)
                obstacle.destroy()
                result[mode]['unrelated_obstacle_pixels'] = red
            assert purple > .40*rgb.width*rgb.height, (mode,purple,rgb.size)
            rgb.save(output/f'{mode}-first-frame.png')
            result[mode]['synthetic_purple_pixels'] = purple
            result[mode]['frame_size'] = rgb.size
            result[mode]['video_bytes'] = len(payload)
            result[mode]['dest'] = video.name
        (output/'screen-recording-smoke.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        print(json.dumps(result,indent=2),flush=True)
    finally:
        if recorder and recorder.active:
            recorder.close()
            end = time.monotonic()+8
            while recorder.active and time.monotonic()<end:
                root.update()
                time.sleep(.05)
        worker.terminate()
        worker.wait(timeout=8)
        root.destroy()


if __name__ == '__main__':
    mp.freeze_support()
    if sys.argv[1:] == ['--synthetic-target']:
        target()
    elif len(sys.argv) in (2,3) and win.WINDOWS:
        folder = Path(sys.argv[1])
        folder.mkdir(parents=True,exist_ok=False)
        test(folder, sys.argv[2] if len(sys.argv) == 3 else None)
    else:
        raise SystemExit('Run in a disposable Windows desktop session with a new output folder.')
