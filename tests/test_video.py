import json
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from fileorbit.core import family, UserError
from fileorbit.jobs import run
from fileorbit.selection import capabilities
from fileorbit.video import OUTPUTS, convert_video
from fileorbit.video_formats import VIDEO_EXTS

class VideoRouteTests(unittest.TestCase):
    def test_windows_bridge_and_python_agree_on_video_formats(self):
        source = (Path(__file__).resolve().parents[1]/'bridge'/'bridge.cpp').read_text()
        exts = set(re.findall(r'L"\.([0-9a-z]+)"',source))
        self.assertLessEqual(VIDEO_EXTS,exts)
        for ext in VIDEO_EXTS:
            self.assertEqual(family("clip."+ext.upper()),'video')
            self.assertIn('Convert to MP4',capabilities(["clip."+ext]))

    def test_mixed_video_never_goes_to_pdf_or_image_job(self):
        self.assertEqual(capabilities(['sample.MKV','photo.PNG']),['Create ZIP','More'])

    def test_ui_quick_and_other_actions_dispatch_to_video_worker(self):
        from fileorbit.app import App
        stub=Mock()
        stub.save_as.return_value='/tmp/result.mp4'
        App.choose(stub,'Convert to MP4',['/tmp/sample.mov'],(0,0))
        stub.export.assert_called_once_with('video_convert',('/tmp/sample.mov','/tmp/result.mp4'))
        stub.reset_mock()
        with patch('fileorbit.app.VideoFormat') as panel:
            App.choose(stub,'Convert Video',['/tmp/sample.mov'],(0,0))
            panel.assert_called_once_with(stub,'/tmp/sample.mov',(0,0))

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Developer FFmpeg required')
class VideoEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.tmp.name)
        cls.source=cls.root/'input clip.mkv'
        cmd=['ffmpeg','-nostdin','-loglevel','error','-f','lavfi','-i','testsrc2=size=128x96:rate=24',
             '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','0.54','-c:v','ffv1',
             '-c:a','pcm_s16le','-threads','2',str(cls.source)]
        subprocess.run(cmd,check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def probe(self,path):
        return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
            'format=format_name:stream=codec_type,codec_name,width,height','-of','json',str(path)]))

    def test_all_six_outputs_have_audio_and_video_and_keep_original(self):
        original=self.source.read_bytes()
        for fmt,(_,mux,audio) in OUTPUTS.items():
            with self.subTest(format=fmt):
                dst=self.root/('output.'+fmt)
                self.assertEqual(Path(run('video_convert',(str(self.source),str(dst)))),dst)
                got=self.probe(dst)
                self.assertIn(mux,got['format']['format_name'].split(',') if fmt not in ('mkv','mpg') else [mux])
                if fmt=='mkv': self.assertIn('matroska',got['format']['format_name'])
                if fmt=='mpg': self.assertIn('mpeg',got['format']['format_name'])
                self.assertEqual(got['streams'][0]['width'],128)
                self.assertEqual(got['streams'][0]['height'],96)
                self.assertEqual(got['streams'][1]['codec_name'],audio)
        self.assertEqual(original,self.source.read_bytes())
        self.assertFalse(list(self.root.glob('.fileorbit-*.tmp')))

    def test_wrong_type_corrupt_and_existing_are_fail_closed(self):
        for ext in ('mkv','txt'):
            src=self.root/('bad.'+ext)
            src.write_bytes(b'not a video')
            out=self.root/('bad-'+ext+'.mp4')
            with self.assertRaises(UserError):
                convert_video(src,out)
            self.assertFalse(out.exists())
        exists=self.root/'occupied.mp4'
        exists.write_bytes(b'keep this')
        with self.assertRaises(UserError):
            convert_video(self.source,exists)
        self.assertEqual(b'keep this',exists.read_bytes())

    def test_decoder_cannot_follow_local_playlist_as_a_video(self):
        fake=self.root/'playlist.mov'
        fake.write_text("ffconcat version 1.0\nfile 'input clip.mkv'\n")
        out=self.root/'playlist.mp4'
        with self.assertRaises(UserError):
            convert_video(fake,out)
        self.assertFalse(out.exists())

    def test_same_extension_creates_copy_not_inplace(self):
        out=self.root/'reencoded.mkv'
        convert_video(self.source,out)
        self.assertTrue(out.is_file())
        with self.assertRaises(UserError):
            convert_video(self.source,self.source)

if __name__=='__main__':
    unittest.main()
