"""Local, bounded OCR with word geometry in the EXIF-oriented image frame."""
from dataclasses import dataclass
import io
from pathlib import Path
import os
import subprocess

from PIL import Image
from . import core as c


LANGUAGES = {'English': 'eng', 'Urdu': 'urd', 'English + Urdu': 'eng+urd'}
MAX_BOXES = 8_000
MAX_OCR_SIDE = 3600


@dataclass(frozen=True)
class Word:
    text: str
    line: tuple[int, int, int]
    box: tuple[float, float, float, float]


def tsv_words(data, size):
    """Drop metadata/unrecognized rows; preserve the engine's reading order."""
    width, height = size
    words = []
    for row in data.decode('utf-8-sig', 'replace').splitlines():
        fields = row.split('\t', 11)
        if len(fields) != 12 or fields[0] != '5':
            continue
        value = fields[11].strip()
        if not value or '\x00' in value:
            continue
        try:
            block, paragraph, line = map(int, fields[2:5])
            x, y, w, h = map(int, fields[6:10])
        except ValueError:
            continue
        if not (0 <= x < x + w <= width and 0 <= y < y + h <= height):
            continue
        words.append(Word(value, (block, paragraph, line),
                          (x / width, y / height, (x + w) / width, (y + h) / height)))
        if len(words) == MAX_BOXES:
            break
    return tuple(words)


def select_words(words, origin, end=None):
    """Select a hit word or the words whose centers fall inside a dragged region."""
    if end is None:
        x, y = origin
        return tuple(i for i, word in enumerate(words)
                     if word.box[0] <= x <= word.box[2] and word.box[1] <= y <= word.box[3])[:1]
    left, right = sorted((origin[0], end[0]))
    top, bottom = sorted((origin[1], end[1]))
    return tuple(i for i, word in enumerate(words)
                 if left <= (word.box[0] + word.box[2]) / 2 <= right
                 and top <= (word.box[1] + word.box[3]) / 2 <= bottom)


def lines_for(words, indices=None):
    """Return only selected words, with the engine's line/paragraph boundaries."""
    pieces = []
    line = None
    for i in range(len(words)) if indices is None else indices:
        word = words[i]
        if line is not None:
            pieces.append(' ' if word.line == line else
                          '\n' if word.line[:2] == line[:2] else '\n\n')
        pieces.append(word.text)
        line = word.line
    return ''.join(pieces)


def recognize(source, engine, lang='eng', timeout=25):
    """Return display PNG + normalized OCR words; no images written to disk."""
    if lang not in LANGUAGES.values():
        raise c.UserError('Choose English, Urdu, or both.')
    engine = Path(engine) if engine else None
    if engine is None or not engine.is_absolute() or not engine.is_file():
        raise c.UserError('The offline text engine is missing. Reinstall FilesOrbit to restore it.')
    im = c.open_image(source)
    max_side = max(im.size)
    if max_side > MAX_OCR_SIDE:
        im.thumbnail((MAX_OCR_SIDE, MAX_OCR_SIDE), Image.Resampling.LANCZOS)
    elif max_side < 760:
        ratio = min(3, 760 / max_side)
        im = im.resize(tuple(max(1, round(side * ratio)) for side in im.size), Image.Resampling.LANCZOS)
    im = c.white(im)
    preview = im.copy()
    preview.thumbnail((1450, 1100), Image.Resampling.LANCZOS)
    blob = c.encoded(preview, 'PNG')
    if min(im.size) < 8:
        return blob, (), 'This image is too thin to read.'
    with io.BytesIO() as png:
        im.save(png, format='PNG', dpi=(150, 150))
        src = png.getvalue()
    # The subprocess receives pixels from stdin, not a path/URL or a copy of the
    # source file. Force the private model root when present (including Windows).
    env = os.environ.copy()
    env['OMP_THREAD_LIMIT'] = '2'
    data = engine.parent / 'tessdata'
    if data.is_dir():
        env['TESSDATA_PREFIX'] = 'tessdata'  # ASCII relative to the explicit cwd
    options = [str(engine), 'stdin', 'stdout', '-l', lang, '--psm', '3', 'tsv']
    try:
        run = subprocess.run(options, input=src, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=timeout, env=env,
                             cwd=engine.parent, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                             check=False)
        if not run.returncode:
            words = tsv_words(run.stdout, im.size)
            # Sparse text (labels, short lines, captions) is easy to miss in the
            # normal page layout mode. Only retry when no words were found.
            if not words:
                options[6] = '11'
                retry = subprocess.run(options, input=src, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, timeout=min(10, timeout), env=env,
                                       cwd=engine.parent, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                                       check=False)
                if not retry.returncode:
                    words = tsv_words(retry.stdout, im.size)
            note = ('No readable text found. Try another language or a sharper image.'
                    if not words else
                    'Selection is limited to the first 8,000 words.' if len(words) >= MAX_BOXES else '')
            return blob, words, note
    except subprocess.TimeoutExpired:
        return blob, (), 'Reading took too long. Try a smaller image.'
    except OSError:
        return blob, (), 'Could not start the offline text engine. Reinstall FilesOrbit and try again.'
    return blob, (), 'Could not read text in this language. Choose another language and try again.'
