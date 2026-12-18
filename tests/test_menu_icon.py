"""The Explorer menu resource is branded, reproducible, and has no white matte."""
from pathlib import Path
import unittest

from PIL import Image
from tools.icons import encode, SIZES

ROOT = Path(__file__).resolve().parents[1]


class ExplorerIconTests(unittest.TestCase):
    def test_exact_brand_resolution_and_premultiplied_alpha(self):
        resource = (ROOT/'bridge'/'menu-icon.bgra').read_bytes()
        self.assertEqual(len(resource), sum(4*n*n for n in SIZES))
        offset = 0
        with Image.open(ROOT/'Brand'/'FileOrbit.png') as source:
            brand = source.convert('RGBA')
        for size in SIZES:
            with self.subTest(size=size):
                raw = resource[offset:offset+4*size*size]
                self.assertEqual(raw, encode(brand, size))
                self.assertEqual(raw[:4], bytes(4))
                self.assertEqual(raw[-4:], bytes(4))
                pixels = list(zip(raw[::4], raw[1::4], raw[2::4], raw[3::4]))
                self.assertTrue(all(max(b, g, r) <= a for b, g, r, a in pixels))
                self.assertTrue(any(a == 0 for _, _, _, a in pixels))
                self.assertTrue(any(0 < a < 224 for _, _, _, a in pixels))
                self.assertTrue(any(a > 240 for _, _, _, a in pixels))
                self.assertTrue(any(b-r > 120 and a > 240 for b, _, r, a in pixels))
                offset += len(raw)

    def test_static_folder_verb_icon_has_clear_corners_and_antialiasing(self):
        # Explorer paints this .ico directly for the native folder menu verb.
        with Image.open(ROOT/'installer'/'fileorbit.ico') as icofile:
            sizes = icofile.ico.sizes()
            self.assertTrue({(16,16),(20,20),(24,24),(32,32)} <= sizes)
            for w,h in sizes:
                with self.subTest(size=(w,h)):
                    icon = icofile.ico.getimage((w,h)).convert('RGBA')
                    self.assertTrue(all(icon.getpixel((x,y))[3] == 0 for x in (0,w-1) for y in (0,h-1)))
                    histogram = icon.getchannel('A').histogram()
                    self.assertGreater(sum(histogram[1:255]), 0)
                    self.assertGreater(histogram[255], 0)

    def test_bridge_uses_bgra_resource_not_opaque_bitmap(self):
        resource = (ROOT/'bridge'/'resources.rc').read_text()
        self.assertIn('101 RCDATA "menu-icon.bgra"', resource)
        self.assertNotIn('menu.bmp', resource)
