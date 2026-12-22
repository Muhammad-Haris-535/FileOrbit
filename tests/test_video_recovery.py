"""Regressions for the normal, one-pass damaged-source export workflow."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from fileorbit.app import App
from fileorbit.core import UserError
from fileorbit.video import _check_duration, _encode, convert_video, source_damage, source_issue
from fileorbit.video_progress import SAVED_WITH_DAMAGE
from fileorbit.jobs import worker


class DiagnosticRouting(unittest.TestCase):
    def test_windows_decoder_diagnostics_are_recognized_without_raw_text_in_ui(self):
        for line in (
            b'[mpeg2video @ 0x123] ac-tex damaged at 1 2',
            b'[mpeg2video @ 00000208BC761900] ac-tex damaged at 107 35',
            b'[mpeg @ 00000208bc761900] Packet corrupt (stream = 0, dts = 1234).',
            b'[vist#0:0/mpeg2video @ 00000208bc6cd3c0] [dec:mpeg2video @ 00000208bc760000] Error submitting packet to decoder: Invalid data found when processing input',
            b'[vist#0:0/mpeg2video @ 0x123] [dec:mpeg2video @ 0x321] corrupt decoded frame',
        ):
            with self.subTest(line=line):
                self.assertTrue(source_damage(line))
        for line in (
            b'[out#0/mp4 @ 000001c19311f600] corrupt decoded frame',
            b'[vost#0:0/mpeg4 @ 000001c19311f600] Error opening encoder',
            b'Error writing output "C:\\private\\corrupt decoded frame.mp4"',
        ):
            with self.subTest(line=line):
                self.assertIsNone(source_issue(line))

    def test_read_errors_take_priority_over_damage_even_if_encoder_exits_zero(self):
        program = (
            "import sys;"
            "print('[mpeg2video @ 00000208bc761900] ac-tex damaged at 107 35',file=sys.stderr);"
            "print('[in#0/mpeg @ 000001c19311f600] Error during demuxing: Permission denied',file=sys.stderr);"
            "print('frame=16\\nout_time_us=640000\\nprogress=end')"
        )
        code,issue,frames,elapsed=_encode([sys.executable,'-c',program],5,2,lambda event:None)
        self.assertEqual((code,issue,frames,elapsed),(0,'source-read',16,.64))
        self.assertEqual(source_issue(
            b'[in#0 @ 000001c19311f600] Error opening input: I/O error'),'source-read')
        self.assertIsNone(source_issue(
            b'[out#0/mp4 @ 000001c19311f600] Error writing header: Permission denied'))

    def test_duration_rejects_gross_loss_and_allows_minor_timing_difference(self):
        _check_duration(2.0,1.90)
        _check_duration(None,1.0)
        with self.assertRaisesRegex(UserError,'ended too early'):
            _check_duration(4901,1329)
        with self.assertRaisesRegex(UserError,'ended too early'):
            _check_duration(12,None)


def make_fixture(work):
    seed=work/'synthetic.mpg'
    subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=128x96:rate=25',
                    '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','2','-c:v','mpeg2video',
                    '-g','6','-threads','2','-c:a','mp2','-f','mpeg',str(seed)],check=True,timeout=15)
    damaged=bytearray(seed.read_bytes())
    slices=list(re.finditer(rb'\x00\x00\x01[\x01-\x09]',damaged))
    offset=slices[29].start()+7
    damaged[offset:offset+70]=b'\xff'*70
    source=work/'private name - damaged.mpg'
    source.write_bytes(damaged)
    return seed,source,bytes(damaged)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'Developer FFmpeg required')
class DefaultExport(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work=Path(self.tmp.name)
        self.healthy,self.source,self.original=make_fixture(self.work)
        self.target=self.work/'converted.mp4'

    def test_normal_worker_skips_isolated_corruption_and_verifies_complete_timeline(self):
        from fileorbit import video
        sender=Mock()
        encode=video._encode
        with patch('fileorbit.video._encode', wraps=encode) as runs:
            worker(sender,'video_convert',(str(self.source),str(self.target)),'.orbit-damage-')
        self.assertEqual(runs.call_count,2, 'One encode and one independent validation; no restart')
        self.assertEqual(sender.send.call_args.args,((True,(SAVED_WITH_DAMAGE,str(self.target))),))
        self.assertNotIn(self.source.name,str(sender.send.call_args.args))
        progress=[c.args[0][1] for c in sender.send.call_args_list if c.args[0][0]=='video-progress']
        self.assertEqual(progress[-1][0],'verifying-damage')
        self.assertTrue(all(pct is None or pct<100 for _,pct,*_ in progress))
        subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-err_detect','explode','-i',str(self.target),
                        '-map','0:v:0','-map','0:a:0','-f','null','-'],
                       check=True,timeout=15)
        self.assertEqual(self.source.read_bytes(),self.original)
        self.assertFalse(list(self.work.glob('.orbit-damage-*')))
        prior=self.target.read_bytes()
        with self.assertRaises(UserError):
            convert_video(self.source,self.target)
        self.assertEqual(self.target.read_bytes(),prior)

    def test_playable_early_fragment_is_never_published(self):
        from fileorbit import video
        original=self.healthy.read_bytes()
        command=video._command
        def stop_early(*args,**kwargs):
            cmd=command(*args,**kwargs)
            cmd[-3:-3]=['-t','0.65']
            return cmd
        with patch('fileorbit.video._command',side_effect=stop_early):
            with self.assertRaisesRegex(UserError,'ended too early'):
                convert_video(self.healthy,self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.work.glob('.fileorbit-*.tmp')))
        self.assertEqual(self.healthy.read_bytes(),original)

    def test_input_read_error_never_publishes_even_if_encoder_reports_success(self):
        sender=Mock()
        with patch('fileorbit.video._encode',return_value=(0,'source-read',32,2.0)):
            worker(sender,'video_convert',(str(self.source),str(self.target)),'.orbit-io-')
        result,value=sender.send.call_args.args[0]
        self.assertFalse(result)
        self.assertIn('read access',value)
        self.assertNotIn(self.source.name,value)
        self.assertNotIn('Permission denied',value)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.work.glob('.orbit-io-*')))

    def test_full_verification_failure_is_never_published(self):
        from fileorbit import video
        encode=video._encode
        def fail_only_validation(cmd,*args):
            if cmd[-3:]==['-f','null','-']:
                self.assertTrue(any(self.work.glob('.fileorbit-*.tmp')))
                self.assertFalse(self.target.exists())
                return 1,None,0,0
            return encode(cmd,*args)
        with patch('fileorbit.video._encode',side_effect=fail_only_validation):
            with self.assertRaisesRegex(UserError,'playback verification'):
                convert_video(self.source,self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.work.glob('.fileorbit-*.tmp')))

    def test_collision_during_validation_never_replaces_other_file(self):
        from fileorbit import video
        encode=video._encode
        def create_during_validation(cmd,*args):
            if cmd[-3:]==['-f','null','-']:
                self.target.write_bytes(b'new unrelated file')
            return encode(cmd,*args)
        with patch('fileorbit.video._encode',side_effect=create_during_validation):
            with self.assertRaisesRegex(UserError,'appeared during export'):
                convert_video(self.source,self.target)
        self.assertEqual(self.target.read_bytes(),b'new unrelated file')
        self.assertFalse(list(self.work.glob('.fileorbit-*.tmp')))

    @unittest.skipUnless(os.getenv('FILEORBIT_RECOVERY_UI'),'Enable with isolated Tk display')
    def test_default_wheel_action_finishes_damaged_source_without_modal_retry(self):
        import tkinter as tk
        root=tk.Tk()
        with patch('fileorbit.app.App.load_settings',return_value={
                    'version':1,'list':False,'motion':False,'ocr':'eng','hotkey':'Space',
                    'capture_key':'F8','theme':'Light'}):
            app=App(root)
        self.addCleanup(lambda: app.exit(force=True))
        with patch.object(app,'save_as',return_value=str(self.target)), \
             patch('fileorbit.app.messagebox.askokcancel') as unexpected:
            app.choose('Convert to MP4',[str(self.source)],(0,0))
            stop=time.monotonic()+25
            while time.monotonic()<stop:
                root.update()
                if not app.video_shelf.rows or app.video_shelf.rows[0].state!='done':
                    time.sleep(.02)
                    continue
                break
            else:
                self.fail('Video job did not reach the terminal shelf state.')
            unexpected.assert_not_called()
        row=app.video_shelf.rows[0]
        text=row.label['text']
        self.assertIn('Video saved',text)
        self.assertIn('skipped frames',text)
        self.assertNotIn(self.source.name,text)
        self.assertEqual(row.button['text'],'Open folder')
        self.assertTrue(self.target.is_file())
        self.assertEqual(self.source.read_bytes(),self.original)


if __name__=='__main__':
    unittest.main()
