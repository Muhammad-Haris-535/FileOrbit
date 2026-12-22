"""One-shot and memory-only previews and selection art for the recording picker."""
from io import BytesIO

from PIL import Image, ImageDraw

from . import platform as win
from .record_windows import FrameGrabber, Windows

PREVIEW_BOUNDS = (920, 540)
BYTE_LIMIT = 850_000


def fit_size(size, within, *, enlarge=False):
    width, height = size
    avail_w, avail_h = within
    if min(width, height, avail_w, avail_h) < 1:
        return 1, 1
    factor = min(avail_w / width, avail_h / height)
    if not enlarge:
        factor = min(1, factor)
    return max(1, round(width * factor)), max(1, round(height * factor))


def thumbnail(image):
    if image.size == fit_size(image.size, PREVIEW_BOUNDS):
        return image
    return image.resize(fit_size(image.size, PREVIEW_BOUNDS), Image.Resampling.LANCZOS)


def preview_frame(source, owner_pid, *, api_factory=Windows, grabber_factory=FrameGrabber):
    """Capture exactly one requested source, shrink before returning, never save."""
    grabber = grabber_factory(api_factory(), source, owner_pid)
    try:
        return thumbnail(grabber.frame())
    finally:
        grabber.close()


def preview_child(connection, source, owner_pid):
    """Isolated so a non-responsive application's PrintWindow cannot hang Tk."""
    try:
        win.dpi()
        image = preview_frame(source, owner_pid)
        stream = BytesIO()
        image.convert('RGB').save(stream, 'JPEG', quality=82)
        data = stream.getvalue()
        if len(data) > BYTE_LIMIT:
            raise OSError('The preview frame is too large.')
        connection.send((True, data))
    except Exception as exc:
        try:
            connection.send((False, str(exc) or 'No preview was available.'))
        except (EOFError, OSError):
            pass
    finally:
        connection.close()


def mode_icon(kind, size, color):
    """Small geometric icons that remain legible at Windows scaling settings."""
    logical = 64
    im = Image.new('RGBA', (logical, logical))
    d = ImageDraw.Draw(im)
    if kind == 'display':
        d.rounded_rectangle((8, 10, 56, 44), 5, outline=color, width=4)
        d.line((32, 45, 32, 54), fill=color, width=4)
        d.line((22, 55, 42, 55), fill=color, width=4)
    elif kind == 'region':
        for x, y, dx, dy in ((10, 10, 1, 1), (54, 10, -1, 1), (10, 54, 1, -1), (54, 54, -1, -1)):
            d.line((x + dx*13, y, x, y, x, y + dy*13), fill=color, width=4, joint='curve')
        d.rounded_rectangle((23, 23, 41, 41), 2, outline=color, width=3)
    else:
        d.rounded_rectangle((8, 12, 56, 51), 5, outline=color, width=4)
        d.line((9, 24, 55, 24), fill=color, width=3)
        d.ellipse((14, 16, 18, 20), fill=color)
        d.ellipse((21, 16, 25, 20), fill=color)
    return im.resize((size, size), Image.Resampling.LANCZOS)
