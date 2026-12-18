"""Interaction and compositing contract of the reference-shaped orbit."""
import math
import unittest
from PIL import Image, ImageChops
from fileorbit.orbit_render import OUTER, Layout, Renderer, hit_tool, poses, proximity
from fileorbit.selection import capabilities


class GlassWheelTest(unittest.TestCase):
    def test_centered_wheel_keeps_distinct_lift_source(self):
        area=(-1600,-220,0,720,1.25)
        layout=Layout.from_screen(area,(-1470,100),(-1520,120,-1440,200))
        expected=((area[2]-area[0])/2,(area[3]-area[1])/2)
        self.assertAlmostEqual(layout.center[0],expected[0],delta=2)
        self.assertAlmostEqual(layout.center[1],expected[1],delta=8)
        scene=layout.viewport()
        ax,ay,*_=scene.preview_pose((300,200),0)
        self.assertEqual((scene.origin[0]+ax,scene.origin[1]+ay),(-1480,160))

    def test_each_wedge_is_addressable_and_hub_is_not_a_tool(self):
        for ratio in (1,1.25,1.5,1.75,2):
            layout=Layout.from_screen((0,0,1440,900,ratio),(150,200)).viewport()
            g=poses(layout,8)
            for i,p in enumerate(g):
                with self.subTest(ratio=ratio,sector=i):
                    self.assertEqual(hit_tool(g,p.x,p.y,layout.scale),i)
                    self.assertEqual(proximity(layout,p.x,p.y,8)[1],i)
            self.assertIsNone(hit_tool(g,*layout.center,layout.scale))
            self.assertIsNone(hit_tool(g,-50,-50,layout.scale))
            cx,cy=layout.center
            r=math.dist(layout.center,(g[0].x,g[0].y))
            angle=math.pi/8
            self.assertIsNone(hit_tool(g,cx+r*math.sin(angle),cy-r*math.cos(angle),layout.scale))

    def test_glass_has_transparent_outside_and_a_visible_dynamic_highlight(self):
        layout=Layout.from_screen((0,0,1280,800,1),(100,150)).viewport()
        tools=capabilities(['sample.png'])
        self.assertEqual(tools,['To PDF','Change Format','Compress','Crop','Resize','Rotate','Text Reader','More'])
        actions=[(k,k) for k in tools]
        renderer=Renderer(layout)
        sample=Image.new('RGBA',(192,128),(248,133,27,255))
        base=renderer.draw(actions,[sample],'sample.png',geometry=poses(layout,8)).copy()
        hover=renderer.draw(actions,[sample],'sample.png',
                           geometry=poses(layout,8,weights=[0,0,1,0,0,0,0,0])).copy()
        self.assertEqual(base.getpixel((0,0))[3],0)
        mx,my,*_=layout.preview_pose(sample.size,1)
        self.assertEqual(hover.getpixel((round(mx),round(my))),(248,133,27,255))
        same_left=((0,0,round(layout.center[0]-50*layout.scale),base.height))
        self.assertEqual(base.crop(same_left).tobytes(),hover.crop(same_left).tobytes())
        self.assertNotEqual(base.tobytes(),hover.tobytes())

    def test_compact_glass_contains_no_tint_and_passes_desktop_light(self):
        self.assertEqual(2*OUTER,412)
        layout=Layout.from_screen((0,0,1440,900,1),(760,500)).viewport()
        actions=[(k,k) for k in capabilities(['sample.png'])]
        renderer=Renderer(layout)
        def render(hover):
            weights=[0]*8
            weights[2]=hover
            return renderer.draw(actions,[],'sample.png',
                                 geometry=poses(layout,8,weights=weights)).copy()
        base,active=render(0),render(1)
        for image in (base,active):
            r,g,b,alpha=image.split()
            self.assertIsNone(ImageChops.difference(r,g).getbbox())
            self.assertIsNone(ImageChops.difference(r,b).getbbox())
            bx=alpha.point(lambda v: 255 if v>20 else 0).getbbox()
            self.assertTrue(403<=bx[2]-bx[0]<=424)
        point=(round(layout.center[0]+OUTER-24),round(layout.center[1]+10))
        a=base.getpixel(point)[3]
        b=active.getpixel(point)[3]
        self.assertTrue(42<=a<105,(a,b))
        self.assertTrue(a+20<b<178,(a,b))
        for background in ((23,23,23,255),(225,225,225,255)):
            desktop=Image.new('RGBA',layout.size,background)
            desktop.alpha_composite(base)
            center=desktop.getpixel(point)[0]
            self.assertGreater(abs(center-background[0]),3)
            self.assertEqual(desktop.getpixel((0,0)),background)


if __name__=='__main__':
    unittest.main()
