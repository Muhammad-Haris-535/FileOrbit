"""Verify the requested blur and tint using synthetic images only."""
import ctypes as ct
import unittest
from PIL import Image, ImageDraw

from fileorbit.backdrop import capture_size, effect_alpha, softened, LIGHT_BLACK
from fileorbit.winlayer import Layer


class BackdropTest(unittest.TestCase):
    def test_respects_full_monitor_proportions_and_bounds_memory(self):
        self.assertEqual(capture_size(1920,1080),(480,270))
        self.assertEqual(capture_size(3840,2160),(640,360))
        self.assertEqual(capture_size(2160,3840),(360,640))
        self.assertEqual(capture_size(0,1080),(0,0))
        self.assertLessEqual(max(capture_size(8640,8640)),640)

    def test_softens_edges_without_coloring_the_screen(self):
        source=Image.new('RGB',(480,270),(30,30,30))
        ImageDraw.Draw(source).rectangle((240,0,479,269),fill='white')
        treated=softened(source,(1920,1080))
        self.assertEqual(treated.size,source.size)
        self.assertEqual(treated.getpixel((450,44)),(255-LIGHT_BLACK,)*3)
        self.assertEqual(treated.getpixel((55,44)),(26,)*3)
        samples=[treated.getpixel((x,44))[0] for x in range(233,247)]
        self.assertTrue(all(a<=b for a,b in zip(samples,samples[1:])))
        self.assertGreater(len(set(samples)),7)
        self.assertGreater(samples[0],25)
        self.assertLess(samples[-1],221)
        self.assertEqual(source.getpixel((450,44)),(255,255,255))

    def test_compositor_alpha_fade_and_light_black_fallback(self):
        self.assertEqual([effect_alpha(v,True) for v in (-1,0,.25,.5,1,2)],
                         [1,1,64,128,255,255])
        self.assertEqual([effect_alpha(v,False) for v in (0,.5,1)],
                         [1,18,LIGHT_BLACK])
        self.assertEqual(effect_alpha(1,False,24),24)

    def test_buffer_is_cleared_when_dropped(self):
        layer=Layer.__new__(Layer)
        mem=ct.create_string_buffer(b'blurred pixel bytes')
        layer.backdrop=(None,mem)
        layer._clear_backdrop()
        self.assertIsNone(layer.backdrop)
        self.assertFalse(any(mem.raw))
        layer._clear_backdrop()


if __name__=='__main__':
    unittest.main()
