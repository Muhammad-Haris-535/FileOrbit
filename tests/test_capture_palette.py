import os
import sys
import tkinter as tk
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from fileorbit.capture_palette import CaptureTools, shortcut_text
from fileorbit.hotkeys import (
    Bindings, key_code, key_label, CONTROL_ALT, CAPTURE_MODIFIERS, NOREPEAT,
    SELECTION_SLOTS, CAPTURE_SLOTS, CAPTURE_KEYS, DEFAULT_CAPTURE_KEY,
    capture_key_code, normalize_capture_key,
)


class ShortcutTests(unittest.TestCase):
    def test_default_function_key_and_legacy_selection_binding(self):
        self.assertEqual(shortcut_text({'capture_key':'S'}),'F8')
        self.assertEqual(shortcut_text({'capture_key':'f9'}),'F9')
        self.assertEqual(DEFAULT_CAPTURE_KEY,'F8')
        self.assertEqual(CAPTURE_MODIFIERS,0)
        self.assertEqual(CONTROL_ALT,3)
        self.assertEqual(key_label(key_code(' Space ')),'Space')
        self.assertEqual(key_code('S'),ord('S'))
        for bad in ('', 'F8', 'F12', 'ß', 'A+B', '/', 'é', 'ſ'):
            self.assertIsNone(key_code(bad))

    def test_function_key_validation_and_migration(self):
        self.assertEqual(capture_key_code(' f8 '),0x77)
        self.assertEqual(capture_key_code('F11'),0x7A)
        self.assertIn('F9',CAPTURE_KEYS)
        for bad in ('', 'F0', 'F08', 'F10', 'F12', 'F13', 'S', 'Space', 'Ｆ８', None):
            with self.subTest(bad=bad):
                self.assertIsNone(capture_key_code(bad))
                self.assertEqual(normalize_capture_key(bad),'F8')

    def test_rebind_keeps_previous_when_conflicting_or_unsavable(self):
        active={}
        def register(slot, mods, code):
            if code==capture_key_code('F9'):
                return False
            active[slot]=(mods,code)
            return True
        def unregister(slot):
            active.pop(slot)
        hot=Bindings(register,unregister)
        f=lambda:None
        original=capture_key_code('F8')
        self.assertTrue(hot.bind(SELECTION_SLOTS,CONTROL_ALT,32,f))
        self.assertTrue(hot.bind(CAPTURE_SLOTS,CAPTURE_MODIFIERS,original,f))
        self.assertEqual(active[CAPTURE_SLOTS[0]],(NOREPEAT,original))
        attempted=[]
        self.assertFalse(hot.bind(CAPTURE_SLOTS,CAPTURE_MODIFIERS,capture_key_code('F9'),f,
                                  commit=lambda:attempted.append(True)))
        self.assertFalse(attempted)
        self.assertIn(CAPTURE_SLOTS[0],active)
        candidate=capture_key_code('F7')
        def cannot_save():
            self.assertEqual(active[CAPTURE_SLOTS[0]],(NOREPEAT,original))
            self.assertEqual(active[CAPTURE_SLOTS[1]],(NOREPEAT,candidate))
            raise OSError('read-only settings')
        with self.assertRaisesRegex(OSError,'read-only'):
            hot.bind(CAPTURE_SLOTS,CAPTURE_MODIFIERS,candidate,f,commit=cannot_save)
        self.assertIn(CAPTURE_SLOTS[0],active)
        self.assertNotIn(CAPTURE_SLOTS[1],active)
        self.assertTrue(hot.bind(CAPTURE_SLOTS,CAPTURE_MODIFIERS,candidate,f,
                                 commit=lambda:attempted.append(True)))
        self.assertEqual(attempted,[True])
        self.assertNotIn(CAPTURE_SLOTS[0],active)
        self.assertIn(CAPTURE_SLOTS[1],active)
        self.assertIn(SELECTION_SLOTS[0],active)
        hot.close()
        self.assertFalse(active)
        self.assertFalse(hot.callbacks)

    def test_queued_event_does_not_open_recycled_slot(self):
        hot=Bindings(lambda *_:True,lambda _:None)
        fired=[]
        old,new=map(capture_key_code,('F8','F7'))
        first=CAPTURE_SLOTS[0]
        self.assertTrue(hot.bind(CAPTURE_SLOTS,0,old,lambda:fired.append(1)))
        token=hot.event_token(first,old<<16)
        self.assertIsNotNone(token)
        self.assertIsNone(hot.event_token(first,(old<<16)|CONTROL_ALT))
        self.assertTrue(hot.bind(CAPTURE_SLOTS,0,new,lambda:fired.append(2)))
        self.assertTrue(hot.bind(CAPTURE_SLOTS,0,old,lambda:fired.append(3)))
        hot.dispatch(first,token)
        self.assertFalse(fired)
        hot.dispatch(first,hot.event_token(first,(old<<16)|NOREPEAT))
        self.assertEqual(fired,[3])

    def test_existing_profile_keeps_selection_key_and_migrates_capture(self):
        import json
        from pathlib import Path
        import tempfile
        from fileorbit.app import App

        with tempfile.TemporaryDirectory() as t:
            profile=Path(t)
            settings=profile/'settings.json'
            with patch('fileorbit.app.win.BASE',profile):
                self.assertEqual(App.load_settings(None)['capture_key'],'F8')
                settings.write_text(json.dumps({'version':1,'capture_key':'S','hotkey':'Q'}),encoding='utf-8')
                self.assertEqual(App.load_settings(None)['capture_key'],'F8')
                self.assertEqual(App.load_settings(None)['hotkey'],'Q')
                settings.write_text(json.dumps({'version':1,'capture_key':'f11','hotkey':'Q'}),encoding='utf-8')
                self.assertEqual(App.load_settings(None)['capture_key'],'F11')

    def test_app_preferences_commit_only_after_successful_native_binding(self):
        from fileorbit.app import App

        active={}
        def register(slot, modifiers, code):
            if code==capture_key_code('F9'):
                return False
            active[slot]=(modifiers,code)
            return True
        host=Bindings(register,lambda slot:active.pop(slot))
        app=SimpleNamespace(hotkey_host=host,capture=SimpleNamespace(open=lambda:None),
                            conf={'capture_key':'F8'},capture_key_active=True)
        app.bind_capture_shortcut=lambda key=None,commit=None: App.bind_capture_shortcut(app,key,commit=commit)
        self.assertTrue(app.bind_capture_shortcut())
        writes=[]
        def disk_failure():
            writes.append(app.conf['capture_key'])
            raise OSError('cannot write profile')
        app.save_settings=disk_failure
        with patch('fileorbit.app.win.WINDOWS',True):
            self.assertFalse(App.set_capture_shortcut(app,'F9')[0])
            self.assertFalse(writes)
            self.assertFalse(App.set_capture_shortcut(app,'F7')[0])
            self.assertEqual(writes,['F7'])
            self.assertEqual(app.conf['capture_key'],'F8')
            self.assertEqual(active,{CAPTURE_SLOTS[0]:(NOREPEAT,capture_key_code('F8'))})
            app.save_settings=lambda:writes.append(app.conf['capture_key'])
            self.assertEqual(App.set_capture_shortcut(app,'F7'),(True,''))
            self.assertEqual(app.conf['capture_key'],'F7')
            self.assertEqual(active,{CAPTURE_SLOTS[1]:(NOREPEAT,capture_key_code('F7'))})

    def test_capture_exit_honors_active_recorder(self):
        app=SimpleNamespace()
        capture=CaptureTools(app)
        events=[]
        capture.shot=SimpleNamespace(close=lambda:events.append('shot cancelled'))
        capture.recorder=SimpleNamespace(close=lambda:events.append('finalize'),active=True)
        self.assertFalse(capture.before_exit())
        self.assertEqual(events,['shot cancelled','finalize'])
        capture.recorder.active=False
        capture.recorder.closed=True
        self.assertTrue(capture.before_exit())


class CaptureRingRenderTests(unittest.TestCase):
    def test_three_wedges_use_logo_only_at_center(self):
        from PIL import Image
        from fileorbit.capture_ring import ACTIONS, logo, screen_layout
        from fileorbit.orbit_render import Renderer, hit_tool, poses
        with patch('fileorbit.capture_ring.platform.workarea',return_value=(-1366,-90,0,678,1)):
            screen=screen_layout(None,(-1350,-80))
        self.assertEqual(screen.origin,(-1366,-90))
        self.assertLess(screen.viewport().size[0],400)
        layout=screen.viewport()
        geom=poses(layout,len(ACTIONS))
        self.assertEqual([hit_tool(geom,p.x,p.y,layout.scale) for p in geom],[0,1,2])
        self.assertIsNone(hit_tool(geom,*layout.center,layout.scale))
        self.assertIsNone(hit_tool(geom,0,0,layout.scale))
        renderer=Renderer(layout)
        picture=renderer.draw(ACTIONS,(),'',center_logo=logo()).copy()
        cx,cy=map(round,layout.center)
        center=picture.crop((cx-30,cy-30,cx+30,cy+30))
        self.assertGreater(sum(1 for r,g,b,a in center.getdata() if a>220 and b-r>50),300)
        self.assertLess(picture.getpixel((0,0))[3],10)
        if os.getenv('FILEORBIT_CAPTURE_COMPOSITE'):
            base=Image.new('RGBA',layout.size,(43,43,45,255))
            base.alpha_composite(picture)
            base.convert('RGB').save(os.environ['FILEORBIT_CAPTURE_COMPOSITE'])


@unittest.skipUnless(os.getenv('FILEORBIT_TEST_CAPTURE_UI')=='1','needs an isolated Tk display')
class CaptureUiTests(unittest.TestCase):
    def test_three_real_actions_close_wheel_before_capture(self):
        from fileorbit.app import App
        from fileorbit.capture_ring import ACTIONS
        root=tk.Tk()
        try:
            app=App(root)
            app.conf['motion']=False
            app.capture.open()
            root.update()
            ring=app.capture.dialog
            self.assertEqual([title for key,title in ACTIONS],['Screenshot','Screen recording','Settings'])
            self.assertTrue(ring.popup.overrideredirect(), 'A capture launch panel must not reopen.')
            if os.getenv('FILEORBIT_CAPTURE_SCREENSHOT'):
                from PIL import ImageGrab
                d=ring.popup
                x,y=d.winfo_rootx(),d.winfo_rooty()
                ImageGrab.grab((x,y,x+d.winfo_width(),y+d.winfo_height()),xdisplay=os.environ.get('DISPLAY')).save(os.environ['FILEORBIT_CAPTURE_SCREENSHOT'])
            called=[]
            fake_shot=SimpleNamespace(begin_screenshot=lambda a:called.append(('shot',a,ring.closed)))
            with patch.dict(sys.modules,{'fileorbit.screen_shot':fake_shot}):
                pos=ring.geometry[0]
                ring.event('click',pos.x,pos.y)
                root.update()
                self.assertEqual(called,[('shot',app,True)])
            app.capture.open()
            root.update()
            ring=app.capture.dialog
            fake_rec=SimpleNamespace(begin_recording=lambda a:called.append(('record',a,ring.closed)))
            with patch.dict(sys.modules,{'fileorbit.screen_record':fake_rec}):
                ring.event('key',50,False)
                root.update()
                self.assertEqual(called[-1],('record',app,True))
            app.capture.open()
            root.update()
            ring=app.capture.dialog
            ring.event('key',9,True)
            self.assertEqual(ring.keyboard,2)
            ring.event('key',13,False)
            root.update()
            self.assertTrue(ring.closed)
            self.assertTrue(app.capture.settings.winfo_exists())
            self.assertEqual(tuple(app.capture.settings._first_action.cget('values')),CAPTURE_KEYS)
            app.capture.settings.destroy()
            app.capture.open()
            root.update()
            ring=app.capture.dialog
            app.capture.open()  # Pressing the same shortcut dismisses, not duplicates.
            self.assertTrue(ring.closed)
            self.assertIsNone(app.capture.dialog)
            app.exit(force=True)
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass
