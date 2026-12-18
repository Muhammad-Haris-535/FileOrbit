"""Bake the supplied FileOrbit logo for Explorer's classic menu.

The resource contains tightly packed top-down premultiplied BGRA pixels.
It is checked in so rebuilding the bridge does not add a Pillow dependency.
"""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16, 20, 24, 28, 32, 36, 40, 48, 56, 64)


def encode(im, size):
    scaled = im.resize((size, size), Image.Resampling.LANCZOS)
    pixels = bytearray()
    raw = scaled.tobytes()
    for r, g, b, a in zip(raw[::4], raw[1::4], raw[2::4], raw[3::4]):
        pixels.extend(((b*a+127)//255, (g*a+127)//255, (r*a+127)//255, a))
    return bytes(pixels)


def main():
    with Image.open(ROOT/'Brand'/'FileOrbit.png') as source:
        logo = source.convert('RGBA')
    (ROOT/'bridge'/'menu-icon.bgra').write_bytes(b''.join(encode(logo, n) for n in SIZES))


if __name__ == '__main__':
    main()
