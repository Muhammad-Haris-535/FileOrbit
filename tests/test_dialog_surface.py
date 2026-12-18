import unittest

from fileorbit.dialog_chrome import PANEL_RGBA, backdrop


class DialogSurfaceTest(unittest.TestCase):
    def test_dpi_alpha_premultiplication_and_widget_seam(self):
        for scale in (1,1.25,1.5,1.75,2):
            with self.subTest(scale=scale):
                m,(w,h),surface=backdrop((round(460*scale),round(265*scale)),scale)
                def pixel(x,y):
                    o=4*(y*w+x)
                    return tuple(surface[o:o+4])
                self.assertLess(pixel(0,0)[3],8)
                self.assertLess(pixel(m,m)[3],60)
                expected = (PANEL_RGBA[2], PANEL_RGBA[1], PANEL_RGBA[0], PANEL_RGBA[3])
                self.assertEqual(pixel(m+round(12*scale),m+round(12*scale)),expected)
                self.assertEqual(pixel(w//2,h//2),expected)
                self.assertTrue(any(60<pixel(x,m+1)[3]<255 for x in range(m,m+round(32*scale))))
                self.assertTrue(all(max(surface[i:i+3])<=surface[i+3]
                                    for i in range(0,len(surface),4)))
                self.assertIs(surface,backdrop((round(460*scale),round(265*scale)),scale)[2])

    def test_alpha_frame_never_covers_tk_controls_if_raised(self):
        for scale in (1,1.25,1.5,2):
            with self.subTest(scale=scale):
                size=(round(460*scale),round(265*scale))
                inset=round(12*scale)
                m,(w,h),pixels=backdrop(size,scale,content_inset=inset)
                def pixel(x,y):
                    offset=4*(y*w+x)
                    return pixels[offset:offset+4]
                edge=m+inset
                self.assertEqual(pixel(edge,edge),bytes(4))
                self.assertEqual(pixel(w-edge-1,h-edge-1),bytes(4))
                self.assertEqual(pixel(w//2,h//2),bytes(4))
                self.assertEqual(pixel(edge-1,h//2)[3],255)
                self.assertEqual(pixel(w-edge,h//2)[3],255)
