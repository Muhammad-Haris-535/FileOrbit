"""Decode one FFmpeg progress record into measured, non-terminal UI progress."""
from math import isfinite

EVENT = 'video-progress'
SAVED_WITH_DAMAGE = 'video-saved-with-source-damage'

def positive_duration(*values):
    for value in values:
        try:
            seconds = float(value)
            if 0 < seconds < 1e9 and isfinite(seconds):
                return seconds
        except (ValueError, TypeError):
            pass
    return None

class ProgressRecords:
    def __init__(self, seconds):
        self.duration = positive_duration(seconds)
        self.last_seconds = 0.0
        self.frames = 0
        self.fields = {}

    def feed(self, raw):
        key, sep, value = raw.decode('ascii', 'ignore').strip().partition('=')
        if not sep:
            return None
        if key == 'frame':
            try:
                self.frames = max(self.frames, int(value))
            except ValueError:
                pass
        if key == 'out_time_us':
            self.fields[key] = value
        if key != 'progress':
            return None
        out = self.fields.pop('out_time_us', '')
        if value not in ('continue','end'):
            return None
        try:
            stamp = int(out) / 1_000_000
            if 0 <= stamp < 1e9:
                self.last_seconds = max(self.last_seconds, stamp)
        except (ValueError, OverflowError):
            pass
        pct = min(99, int(self.last_seconds / self.duration * 100)) if self.duration else None
        return ('encoding', pct, self.last_seconds, self.duration)
