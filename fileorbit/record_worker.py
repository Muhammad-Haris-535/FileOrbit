"""Child process: record only while its owner's recording indicator still exists."""
import os
from pathlib import Path
import time

from . import platform as win
from .capture_paths import fresh_path, publish_new, timestamped_stem
from .record_avi import AVI
from .record_windows import FrameGrabber, Windows

FPS = 10
MAX_SECONDS = 3600


def run(connection, source, indicator, owner_pid, temp):
    temp = Path(temp)
    grabber = None
    result = ('error', 'Recording ended before any video was saved.')
    parent_gone = False
    try:
        # Never capture unless the UI sent an explicit Start message and holds the pipe.
        if not connection.poll(8) or connection.recv() != 'start':
            return
        win.dpi()
        api = Windows()
        if api.owner(indicator)[0] != owner_pid or not api.check_indicator(indicator, source):
            raise OSError('Recording did not start because the visible control could not be kept out of the video.')
        grabber = FrameGrabber(api, source, owner_pid)
        with temp.open('r+b') as f:
            writer = AVI(f, *source.size, FPS)
            begun, count, next_sample = time.monotonic(), 0, 0
            notice = ''
            while True:
                now = time.monotonic()
                if connection.poll(max(0, min(.1, next_sample-now))):
                    try:
                        message = connection.recv()
                    except (EOFError, OSError):
                        parent_gone = True
                        break
                    if message == 'stop':
                        break
                now = time.monotonic()
                if now < next_sample:
                    continue
                if not api.check_indicator(indicator, source):
                    notice = 'The visible recording control was lost; recording stopped.'
                    break
                if now-begun >= MAX_SECONDS:
                    notice = 'The one-hour recording limit was reached.'
                    break
                try:
                    jpeg = writer.encode(grabber.frame())
                except (OSError, ValueError) as exc:
                    notice = str(exc)
                    break
                captured = time.monotonic()
                if not api.check_indicator(indicator, source):
                    notice = 'The visible recording control was lost; recording stopped.'
                    break
                # Keep normal output playback speed if encoding briefly falls behind.
                first = not count
                repeats = max(1, min(FPS*2, int((captured-begun)*FPS)+1-count))
                for _ in range(repeats):
                    if not writer.add(jpeg):
                        notice = 'The recording reached its 1.9 GB video size limit.'
                        break
                    count += 1
                if first and count:
                    connection.send(('ready',))
                if notice:
                    break
                next_sample = max(captured, begun + count/FPS)
            writer.finish()
            f.flush()
            os.fsync(f.fileno())
        if not parent_gone and count:
            for _ in range(5):
                dest = fresh_path(temp.parent, timestamped_stem('FilesOrbit Recording'), '.avi')
                try:
                    publish_new(temp, dest)
                    break
                except FileExistsError:
                    pass
            else:
                raise OSError('An unused recording filename could not be reserved.')
            result = ('saved', str(dest), count, notice)
        elif not parent_gone:
            result = ('error', notice) if notice else ('cancelled',)
    except (EOFError, BrokenPipeError):
        parent_gone = True
    except Exception as exc:
        result = ('error', str(exc) or 'Windows could not finish the recording.')
    finally:
        if grabber is not None:
            grabber.close()
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        try:
            if not parent_gone:
                connection.send(result)
        except (OSError, EOFError):
            pass
        connection.close()
