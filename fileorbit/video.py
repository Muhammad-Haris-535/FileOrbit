"""Offline video transcoding through the packaged, network-disabled FFmpeg tools."""
from ctypes import wintypes
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from queue import Empty, Queue
from .core import UserError, checked, safe_output

from .video_formats import VIDEO_EXTS
from .video_progress import ProgressRecords, positive_duration
# Reject playlists, image sequences and other demuxers that can open secondary files.
DEMUXERS = "mov,matroska,webm,avi,asf,flv,mpeg,mpegvideo,mpegts,ogg,mxf,rm,ivf,dv"
OUTPUTS = {
    "mp4": ("MP4 · Recommended", "mp4", "aac"),
    "mov": ("MOV · QuickTime", "mov", "aac"),
    "mkv": ("MKV · Matroska", "matroska", "aac"),
    "avi": ("AVI · Legacy video", "avi", "pcm_s16le"),
    "wmv": ("WMV · Windows Media", "asf", "wmav2"),
    "mpg": ("MPG · MPEG video", "mpeg", "mp2"),
}
MAX_VIDEO_BYTES = 20_000_000_000
MAX_PIXELS = 40_000_000
MAX_SECONDS = 3500
_job_handle = None


# FFmpeg's %p is bare hex on Windows and has a 0x prefix on Unix.
_ADDRESS = rb'(?:0x)?[0-9a-f]+'
_INPUT_DIAGNOSTIC = re.compile(
    rb'^\[(?:[av]ist#0:[0-9]+/[^\] @]+|in#0(?:/[^\] @]+)?|dec:[^\] @]+) @ '
    + _ADDRESS + rb'\] (?:\[dec:[^\] @]+ @ ' + _ADDRESS + rb'\] )?'
)
_DAMAGE_SIGNAL = (
    b'corrupt decoded frame', b'corrupt input packet', b'packet corrupt',
    b'error submitting packet to decoder: invalid data',
    b'error processing packet in decoder: invalid data',
    b'error during demuxing: invalid data', b'demuxing error: invalid data',
)
_READ_ERRORS = (
    b'permission denied', b'access is denied', b'input/output error', b'i/o error',
    b'no such file or directory', b'file not found', b'device not ready',
)
_READ_CONTEXT = (
    b'error during demuxing: ', b'error opening input: ', b'error reading input: ',
    b'error reading packet: ', b'error while reading: ', b'demuxing error: ',
    b'error processing packet in decoder: ', b'error submitting packet to decoder: ',
)
_SOURCE_READ = 'source-read'
_SOURCE_DAMAGE = 'source-damage'
_SOURCE_READ_MESSAGE = (
    "The converter lost read access to the source video. Check that the drive and file "
    "are still available, then try a normal export again. No file was saved."
)
_LEGACY_VIDEO_DIAGNOSTIC = re.compile(
    rb'^\[mpeg[12]video @ ' + _ADDRESS + rb'\] (?:ac-tex damaged at |end mismatch |corrupt decoded frame)'
)
_LEGACY_DEMUX_DAMAGE = re.compile(
    rb'^\[(?:mpeg|mpegts|mov(?:,mp4,m4a,3gp,3g2,mj2)?|avi|matroska(?:,webm)?) @ '
    + _ADDRESS + rb'\] (?:packet corrupt|corrupt input packet)'
)


def source_issue(line):
    text = line.lower()
    context = _INPUT_DIAGNOSTIC.match(text)
    if context:
        message = text[context.end():]
        if message.startswith(_READ_ERRORS) or any(
            message.startswith(prefix) and message[len(prefix):].startswith(_READ_ERRORS)
            for prefix in _READ_CONTEXT
        ):
            return _SOURCE_READ
        if message.startswith(_DAMAGE_SIGNAL):
            return _SOURCE_DAMAGE
    if _LEGACY_VIDEO_DIAGNOSTIC.match(text) or _LEGACY_DEMUX_DAMAGE.match(text):
        return _SOURCE_DAMAGE
    return None


def source_damage(line):
    return source_issue(line) == _SOURCE_DAMAGE


def bind_worker_lifetime():
    """Tie FFmpeg/FFprobe descendants to this disposable Windows worker."""
    global _job_handle
    if os.name != 'nt' or _job_handle is not None:
        return
    import ctypes as ct
    class Basic(ct.Structure):
        _fields_ = [('process_time', ct.c_longlong), ('job_time', ct.c_longlong),
                    ('flags', wintypes.DWORD), ('min_working', ct.c_size_t),
                    ('max_working', ct.c_size_t), ('active_limit', wintypes.DWORD),
                    ('affinity', ct.c_size_t), ('priority', wintypes.DWORD),
                    ('scheduling', wintypes.DWORD)]
    class Limits(ct.Structure):
        _fields_ = [('basic', Basic), ('io', ct.c_ulonglong * 6),
                    ('memory', ct.c_size_t * 4)]
    k = ct.WinDLL('kernel32', use_last_error=True)
    k.CreateJobObjectW.argtypes = (ct.c_void_p, wintypes.LPCWSTR)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = (wintypes.HANDLE, ct.c_int, ct.c_void_p, wintypes.DWORD)
    k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = k.CreateJobObjectW(None, None)
    if not handle:
        raise UserError("Windows couldn't start a cancellable video job.")
    rules = Limits()
    rules.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k.SetInformationJobObject(handle, 9, ct.byref(rules), ct.sizeof(rules)) or not k.AssignProcessToJobObject(handle, k.GetCurrentProcess()):
        k.CloseHandle(handle)
        raise UserError("Windows couldn't isolate the video converter. No file was saved.")
    # Keep the non-inheritable handle open until this worker exits.
    _job_handle = handle

def engine(name):
    if name not in ('ffmpeg', 'ffprobe'):
        raise ValueError('Unknown video engine')
    if os.name == 'nt':
        local = Path(__file__).resolve().parent.parent / 'video-tools' / (name + '.exe')
        if not local.is_file():
            raise UserError("The offline video engine is missing. Reinstall this FilesOrbit build.")
        return str(local)
    result = shutil.which(name)
    if not result:
        raise UserError("FFmpeg and FFprobe are needed for development testing.")
    return result

def _run(cmd, timeout, *, output=False):
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    with tempfile.TemporaryFile() as errors:
        try:
            return subprocess.run(cmd, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE if output else subprocess.DEVNULL,
                stderr=errors, timeout=timeout, check=False, creationflags=flags)
        except subprocess.TimeoutExpired as e:
            raise UserError("Video conversion reached its time limit. No file was saved.") from e
        except OSError as e:
            raise UserError("The offline video engine could not start.") from e

def _encode(cmd, timeout, duration, report):
    # Concurrent bounded consumers prevent either pipe from stalling the
    # encoder. Keep only progress records and a recognized damage flag.
    updates = Queue(maxsize=3)
    records = ProgressRecords(duration)
    issue = None

    def drain_progress(stream):
        try:
            for line in stream:
                event = records.feed(line)
                if event is not None:
                    while updates.full():
                        try:
                            updates.get_nowait()
                        except Empty:
                            break
                    updates.put_nowait(event)
        except (OSError, ValueError):
            pass

    def drain_errors(stream):
        nonlocal issue
        with stream:
            tail = False
            while True:
                line = stream.readline(4096)
                if not line:
                    break
                seen = None if tail else source_issue(line)
                # A read/permission failure takes priority over frame damage.
                if seen and (issue is None or seen == _SOURCE_READ):
                    issue = seen
                # Never inspect continuation chunks as independent diagnostics.
                tail = not line.endswith(b'\n')

    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        child = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, creationflags=flags)
    except OSError as e:
        raise UserError("The offline video engine could not start.") from e
    workers = [
        threading.Thread(target=drain_progress,args=(child.stdout,),daemon=True),
        threading.Thread(target=drain_errors,args=(child.stderr,),daemon=True),
    ]
    try:
        for reader in workers:
            reader.start()
        deadline = time.monotonic() + timeout
        while child.poll() is None:
            left = deadline - time.monotonic()
            if left <= 0:
                raise UserError("Video conversion reached its time limit. No file was saved.")
            try:
                report(updates.get(timeout=min(0.2, left)))
            except Empty:
                pass
        for reader in workers:
            reader.join()
        while True:
            try:
                event = updates.get_nowait()
            except Empty:
                break
            report(event)
        return child.returncode, issue, records.frames, records.last_seconds
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        for reader in workers:
            if reader.ident is not None:
                reader.join(1)
        child.stdout.close()
        child.stderr.close()

def _streams(probe, path, *, expected_mux=None):
    result = _run([probe,'-v','error','-protocol_whitelist','file','-format_whitelist',DEMUXERS,
                   '-select_streams','V:0','-show_entries','stream=codec_name,width,height,duration:format=duration,format_name',
                   '-of','json','-i',str(path)], 25, output=True)
    if result.returncode:
        raise UserError("This video couldn't be read. It may be damaged or use an unsupported format or codec.")
    try:
        data = json.loads(result.stdout)
        s = data['streams'][0]
        w,h = int(s['width']),int(s['height'])
        if w < 1 or h < 1 or w*h > MAX_PIXELS:
            raise UserError("The video exceeds the supported frame-size limit.")
        fmt = data.get('format',{})
        if expected_mux and expected_mux not in fmt.get('format_name','').split(','):
            raise UserError("The converted video did not match the selected format. No file was saved.")
        return positive_duration(s.get('duration'),fmt.get('duration'))
    except (ValueError, KeyError, IndexError, TypeError) as e:
        if isinstance(e, UserError):
            raise
        raise UserError("No playable video track was found.") from e

def _command(ffmpeg, src, temp, fmt, encoder):
    _, mux, audio = OUTPUTS[fmt]
    filters = 'pad=ceil(iw/2)*2:ceil(ih/2)*2'
    if fmt == 'mpg':
        filters += ',fps=25'
    params = {
        'h264_mf': ['-b:v','5M'],
        'mpeg4': ['-q:v','3','-tag:v','XVID'] if fmt=='avi' else ['-q:v','3'],
        'mpeg2video': ['-q:v','4'],
        'wmv2': ['-b:v','4M'],
    }[encoder]
    # One forward pass: let the decoder conceal invalid frames where it
    # can, discard packets already marked corrupt, and continue the timeline.
    # The result is never published solely on this tolerant run's exit code.
    return [ffmpeg, '-hide_banner','-nostdin','-loglevel','warning','-y',
            '-max_error_rate','1','-fflags','+discardcorrupt','-err_detect','ignore_err',
            '-protocol_whitelist','file','-format_whitelist',DEMUXERS,
            '-threads','4','-max_pixels',str(MAX_PIXELS),'-i',str(src),
            '-map','0:V:0','-map','0:a:0?','-map_metadata','-1','-map_chapters','-1',
            '-filter_threads','2','-vf',filters,'-pix_fmt','yuv420p',
            '-c:v',encoder,'-threads','4',*params,'-c:a',audio,'-ac','2',
            *(['-b:a','160k'] if audio!='pcm_s16le' else []),
            *(['-movflags','+faststart'] if fmt in ('mp4','mov') else []),
            '-f',mux,str(temp)]

def _validation_command(ffmpeg, temp):
    # Decode the complete staged result under strict rules. The packaged
    # build lacks wrapped_avframe; a tiny MPEG-4 encode supplies a portable
    # null sink and a count of successfully decoded video frames. Normalize
    # sink-only timestamps so benign container rounding cannot trip the
    # validator's encoder, and large source timestamps cannot duplicate work.
    return [ffmpeg,'-hide_banner','-nostdin','-loglevel','error','-xerror',
            '-abort_on','empty_output_stream','-err_detect','explode',
            '-protocol_whitelist','file','-format_whitelist',DEMUXERS,
            '-threads','4','-max_pixels',str(MAX_PIXELS),'-i',str(temp),
            '-map','0:V:0','-map','0:a:0?','-filter_threads','2',
            '-vf','settb=1/25000,setpts=1000*N,scale=64:64,format=yuv420p',
            '-r','25','-fps_mode','cfr','-af','asetpts=N/SR/TB','-c:v','mpeg4','-q:v','31',
            '-threads','2','-c:a','pcm_s16le','-f','null','-']


def _with_progress(command):
    command[1:1] = ['-nostats','-stats_period','0.5','-progress','pipe:1']
    return command


def _check_duration(expected, actual):
    if expected is None:
        return  # Some containers do not provide a usable source duration.
    # Allow frame rounding, container timestamps, and small recovery gaps.
    tolerance = min(expected * .20, max(.25, min(5.0, expected * .015)))
    if actual is None or actual + tolerance < expected:
        raise UserError("The output ended too early to verify a complete video. No file was saved.")


def convert_video(src, out, on_progress=None, *, on_damage=None):
    report = on_progress or (lambda event: None)
    report(('probing', None, 0.0, None))
    original = Path(src).absolute()
    destination = Path(out).absolute()
    if original.suffix.lower()[1:] not in VIDEO_EXTS:
        raise UserError("Choose a supported video file, such as MOV, MP4, MKV, AVI or WebM.")
    if os.name == 'nt' and ':' in str(original)[2:]:
        raise UserError("Choose a normal video file, not an alternate file stream.")
    original = checked(original, max_bytes=MAX_VIDEO_BYTES, reject_links=True)
    fmt = destination.suffix.lower()[1:]
    if fmt not in OUTPUTS:
        raise UserError("Choose MP4, MOV, MKV, AVI, WMV or MPG.")
    # Keep paths local and reject device namespaces and NTFS alternate streams.
    if os.name == 'nt':
        import ctypes as ct
        drive = destination.drive
        if (len(drive)!=2 or drive[1]!=':' or ':' in str(destination)[2:]
            or ':' in str(original)[2:]
            or ct.windll.kernel32.GetDriveTypeW(drive+'\\') not in (2,3,5,6)):
            raise UserError("Save the converted video on a local drive.")
    if destination.exists() or destination.is_symlink():
        raise UserError("That output already exists. Choose another filename. The source was not changed.")
    ffmpeg,probe = engine('ffmpeg'),engine('ffprobe')
    duration = _streams(probe, original)
    primary = {'wmv':'wmv2','mpg':'mpeg2video'}.get(fmt,'mpeg4')
    # Try Windows H.264 for common containers; a built-in cross-platform encoder
    # remains available if the Windows image has no working Media Foundation MFT.
    encoders = ('h264_mf',primary) if os.name=='nt' and fmt in ('mp4','mov','mkv') else (primary,)
    deadline = time.monotonic() + MAX_SECONDS
    def time_left():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise UserError("Video conversion reached its time limit. No file was saved.")
        return remaining

    output_elapsed = None
    noticed_damage = False

    def write(temp):
        nonlocal output_elapsed, noticed_damage
        for attempt,encoder in enumerate(encoders):
            report(('retrying' if attempt else 'encoding', None, 0.0, duration))
            command = _with_progress(_command(ffmpeg,original,temp,fmt,encoder))
            code,issue,frames,elapsed = _encode(command,time_left(),duration,report)
            if issue == _SOURCE_READ:
                raise UserError(_SOURCE_READ_MESSAGE)
            noticed_damage = noticed_damage or issue == _SOURCE_DAMAGE
            if code == 0 and frames > 0:
                output_elapsed = elapsed
                report(('verifying-damage' if noticed_damage else 'finalizing', None, 0.0, duration))
                return
        if noticed_damage:
            raise UserError("The source is too damaged to save a complete, playable video. No file was saved.")
        raise UserError("This video couldn't be converted. Check that it plays normally and that the destination has free space.")

    def validate(temp):
        output_duration = _streams(probe,temp,expected_mux=OUTPUTS[fmt][1])
        _check_duration(duration, positive_duration(output_duration,output_elapsed))
        code,issue,frames,_ = _encode(_with_progress(_validation_command(ffmpeg,temp)),
                                      time_left(),None,lambda event: None)
        if code or issue or not frames:
            raise UserError("The exported video did not pass playback verification. No file was saved.")
        if noticed_damage and on_damage is not None:
            on_damage()

    return safe_output(destination,[original],write,validate)
