"""Renderer and UI-state coverage without an installed Windows compositor."""
import math
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw
from fileorbit.context_view import ContextView
from fileorbit.orbit_motion import (HoverBank, CLICK_MS, CLOSE_MS, PREVIEW_MS, STAGGER_MS,
                                   SUBMENU_MS, TOOLS_MS, close_factor, lift,
                                   pressed, spring, submenu, tool_opening)
from fileorbit.orbit_render import Layout, Renderer, proximity, poses, hit_tool
from fileorbit.selection import capabilities


class MotionTest(unittest.TestCase):
    def test_preset_times_overshoot_stagger_and_snap(self):
        self.assertEqual((PREVIEW_MS, TOOLS_MS, STAGGER_MS, CLICK_MS, CLOSE_MS, SUBMENU_MS),
                         (320,420,25,90,280,220))
        self.assertEqual(lift(0),0)
        self.assertGreater(max(lift(i) for i in range(320)),1)
        self.assertEqual(lift(320),1)
        self.assertEqual(tool_opening(40,1),(0,0))
        self.assertGreater(tool_opening(49,0)[0],0)
        self.assertEqual(tool_opening(619,7),(1,1))
        self.assertEqual((close_factor(0),close_factor(280)),(1,0))
        self.assertLess(abs(submenu(220)[2]-1),.0001)
        self.assertEqual((pressed(0),pressed(90)),(0,0))
        self.assertGreater(pressed(40),.95)
        self.assertTrue(0<spring(.01)<.01)

    def test_hover_is_inertial_and_retargets_during_fast_mouse_input(self):
        for scale in (1,1.25,1.5,1.75,2):
            layout=Layout.from_screen((-1920,-100,0,980,scale),(-1150,321))
            a,b=layout.location(0,8)
            goal,i=proximity(layout,a,b,8)
            self.assertEqual(i,0)
            self.assertEqual(goal[0],1)
            self.assertGreater(goal[1],0)
            self.assertEqual(goal[3],0)
            bank=HoverBank(8,0)
            bank.move(goal,0)
            rise=bank.read(55)[0]
            self.assertTrue(0<rise[0]<1)
            goal2,i=proximity(layout,*layout.location(1,8),8)
            self.assertEqual(i,1)
            bank.move(goal2,55)
            self.assertAlmostEqual(bank.read(55)[0][0],rise[0])
            mix,active=bank.read(100)
            self.assertTrue(active)
            self.assertTrue(0<mix[0]<1 and 0<mix[1]<1)
            end,_=bank.read(250)
            self.assertAlmostEqual(end[1],1.,places=2)
            self.assertAlmostEqual(end[0],.23,places=2)
            geometry=poses(layout,8,weights=end)
            center=layout.location(1,8)
            point=geometry[1]
            # Joined glass sectors do not translate away from their neighbors on hover.
            self.assertLessEqual(math.hypot(point.x-center[0],point.y-center[1]),12.1*layout.scale)
            self.assertEqual(hit_tool(geometry,point.x,point.y,layout.scale),1)
            self.assertIsNone(hit_tool(geometry,*layout.center,layout.scale))

    def test_exact_thumb_center_viewport_and_preview_alpha(self):
        for scale in (1,1.25,1.5,1.75,2):
            box=(-1800,34,-1736,98)
            layout=Layout.from_screen((-1920,-100,0,980,scale),(-1750,95),box)
            scene=layout.viewport()
            self.assertLess(scene.size[0],layout.size[0])
            x,y,*_=scene.preview_pose((680,570),0)
            self.assertEqual((scene.origin[0]+x,scene.origin[1]+y),(-1768,66))
            sample=Image.new('RGBA',(680,570))
            ImageDraw.Draw(sample).ellipse((270,210,410,340),fill=(250,34,112,255))
            renderer=Renderer(scene)
            art=renderer.draw([], [sample], 'test.png')
            self.assertIs(art,renderer.draw([], [sample], 'test.png'))
            self.assertEqual(art.getpixel((0,0))[3],0)
            px,py,*_=scene.preview_pose(sample.size,1)
            mx,my=round(px),round(py)
            self.assertEqual(art.getpixel((mx,my)),(250,34,112,255))
            # The selected file is not flattened: empty source pixels must not
            # become the sample's solid color, even over the real glass well.
            self.assertNotEqual(art.getpixel((mx-round(49*scene.scale),my-round(20*scene.scale))),(250,34,112,255))


class ContextCycleTest(unittest.TestCase):
    def context(self,clock,files):
        timer=Mock(return_value=1)
        timer.after_cancel=Mock()
        root=SimpleNamespace(after=timer,after_idle=Mock(),after_cancel=Mock())
        app=SimpleNamespace(root=root,choose=Mock(),engine=SimpleNamespace(is_file=lambda:False),
                            cancel=Mock(),conf={'motion':True,'list':False},launcher=None)
        q=ContextView.__new__(ContextView)
        q.app=app
        app.context=q
        q.paths=tuple(files)
        q.point=(-150,26)
        q.base=capabilities(files)
        q.history=[]
        q.page='root'
        q.hover=q.keyboard=q.previous=q.picker=q.bank=q.current=None
        q.geometry=()
        q.clicking=q.submenu_from=q.submenu_at=q.pointer_at=None
        q.previews={0:Image.new('RGBA',(32,24),(85,200,231,255))}
        q.now=lambda:clock[0]
        q.tokens=[]
        q.layer=Mock()
        q.opened=q.lift_at=0
        q.wait=q.timer=q.ended=None
        q.layout=Layout.from_screen((0,0,800,640,1),(203,99),(190,80,220,110)).viewport()
        q.renderer=Renderer(q.layout)
        q.motion=q.had_preview=True
        q.closed=q.contrast=False
        q.named='fixture.png'
        return q

    def test_tools_reveal_without_waiting_for_preview_decode(self):
        clock=[0.]
        q=self.context(clock,['fixture.png'])
        q.had_preview=False
        q.lift_at=None
        q.previews.clear()
        q.draw()
        self.assertTrue(q.layer.paint.called) # loading label is painted immediately
        clock[0]=420.
        q.draw()
        self.assertTrue(any(p.opacity>.6 for p in q.geometry))
        self.assertEqual(q.current[0],0.) # never lifts a placeholder
        q.lift_at=440.
        q.had_preview=True
        clock[0]=530.
        q.draw()
        self.assertGreater(q.current[0],0.) # only the real thumbnail starts lifting
        self.assertTrue(all(p.opacity>.8 for p in q.geometry))

    def test_help_tracks_mouse_keyboard_and_idle_without_dispatch(self):
        q=self.context([700.],['fixture.png'])
        source=q.renderer
        q.renderer=Mock(wraps=source)
        q.draw()
        self.assertIsNone(q.renderer.draw.call_args.kwargs['help_text'])
        self.assertTrue(q.renderer.draw.call_args.kwargs['help_prompt'])
        q.event('motion',*q.layout.location(6,8))
        q.draw()
        self.assertEqual(q.renderer.draw.call_args.kwargs['help_text'],
                         ('Read image text','Select and copy words from the image.'))
        q.event('key',36,False)
        q.draw()
        self.assertEqual(q.renderer.draw.call_args.kwargs['help_text'],
                         ('Make PDF','Save this image as a PDF.'))
        q.event('leave')
        q.draw()
        self.assertIsNone(q.renderer.draw.call_args.kwargs['help_text'])
        q.app.choose.assert_not_called()

    def test_100_cycles_alternate_escape_and_outside(self):
        for j in range(100):
            clock=[700.]
            q=self.context(clock,['fixture.png'])
            q.draw()
            self.assertEqual(len(q.geometry),8)
            q.event('key',27,False) if j%2 else q.event('click',*q.layout.center)
            self.assertFalse(q.closed)
            clock[0]+=CLOSE_MS/2
            q.draw()
            self.assertTrue(q.layer.paint.called)
            self.assertFalse(q.closed)
            clock[0]+=CLOSE_MS/2
            native=q.layer
            q.draw()
            native.close.assert_called_once()
            self.assertTrue(q.closed)
            self.assertIsNone(q.app.context)

    def test_click_feedback_before_real_dispatch_and_submenu_transition(self):
        clock=[700.]
        q=self.context(clock,['fixture.png'])
        q.draw()
        self.assertEqual(len(q.geometry),8)
        p=q.geometry[1]
        q.event('motion',p.x,p.y)
        q.event('click',p.x,p.y)
        self.assertEqual(q.page,'root')
        clock[0]+=40
        q.draw()
        self.assertGreater(q.geometry[1].press,.8)
        clock[0]+=50
        q.draw()
        self.assertEqual(q.page,'format')
        self.assertIsNotNone(q.submenu_from)
        clock[0]+=220
        q.draw()
        self.assertIsNone(q.submenu_from)
        q.event('key',27,False)
        self.assertIsNotNone(q.ended)

    @patch('fileorbit.context_view.platform.startup',return_value=False)
    def test_batch_retains_actions_and_fills_with_real_preferences(self,mock):
        for files in (['one.png','two.jpg'],['one.pdf','two.pdf'],['one.png','two.pdf']):
            q=self.context([700.],files)
            self.assertEqual(len(q.actions),8)
            self.assertTrue(set(capabilities(files)).issubset(q.actions))
            self.assertTrue(all(q.label(k) for k in q.actions))


if __name__=='__main__':
    unittest.main()
