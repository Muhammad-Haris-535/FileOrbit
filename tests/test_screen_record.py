"""Synthetic tests; no real screen/user pixels are captured by this suite."""
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image
from fileorbit.record_avi import AVI
from fileorbit.record_windows import Source, FrameGrabber, overlaps, Windows, EXCLUDE
from fileorbit.screen_record import indicator_positions
from fileorbit import record_worker


class AviTests(unittest.TestCase):
    def test_riff_chunk_sizes_and_independent_jpeg_decode(self):
        buf = io.BytesIO()
        avi = AVI(buf, 64, 48, 10)
        for c in ('red', 'green', 'blue'):
            self.assertTrue(avi.add(avi.encode(Image.new('RGB', (64, 48), c))))
        self.assertEqual(avi.finish(), 3)
        self.assertEqual(avi.finish(), 3)
        data = buf.getvalue()
        self.assertEqual(data[:4], b'RIFF')
        self.assertEqual(struct.unpack_from('<I', data, 4)[0], len(data)-8)
        index = data.index(b'idx1')
        self.assertEqual(struct.unpack_from('<I', data, index+4)[0], 48)
        movi = data.index(b'movi')
        for i, channel in enumerate((0, 1, 2)):
            tag, flags, offset, size = struct.unpack_from('<4sIII', data, index+8+i*16)
            self.assertEqual((tag, flags), (b'00dc', 16))
            chunk = movi+offset
            self.assertEqual(data[chunk:chunk+4], b'00dc')
            self.assertEqual(struct.unpack_from('<I', data, chunk+4)[0], size)
            with Image.open(io.BytesIO(data[chunk+8:chunk+8+size])) as image:
                self.assertEqual(image.size, (64, 48))
                channels = image.getpixel((32,24))
                self.assertEqual(max(range(3), key=channels.__getitem__), channel)
        self.assertRaises(ValueError, avi.add, b'jpeg')

    def test_limit_does_not_corrupt_prior_frames(self):
        buf = io.BytesIO()
        avi = AVI(buf, 32, 32, 10)
        jpeg = avi.encode(Image.new('RGB', (32, 32), 'cyan'))
        self.assertTrue(avi.add(jpeg))
        avi.MAX_BYTES = buf.tell()+len(jpeg)
        self.assertFalse(avi.add(jpeg))
        self.assertEqual(avi.finish(), 1)

    @unittest.skipUnless(shutil.which('ffprobe') and shutil.which('ffmpeg'), 'independent MF-free decoder not installed')
    def test_ffmpeg_decodes_video_only_at_expected_rate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'synthetic.avi'
            with path.open('wb') as f:
                avi = AVI(f, 100, 72, 10)
                for phase in range(10):
                    self.assertTrue(avi.add(avi.encode(Image.new('RGB', avi.size, (phase*23, 0, 0)))))
                avi.finish()
            probe = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(path)],
                                   capture_output=True, check=True, text=True)
            stream, = json.loads(probe.stdout)['streams']
            self.assertEqual((stream['codec_name'], stream['width'], stream['height'], stream['nb_frames'], stream['r_frame_rate']),
                             ('mjpeg', 100, 72, '10', '10/1'))
            subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'null', '-'],
                           capture_output=True, check=True)


class SourceTests(unittest.TestCase):
    bounds = (0,0,1920,1080)
    right = (1920,0,3840,1080)
    left = (-1920,0,0,1080)

    def test_prefer_physical_exclusion_on_negative_coordinates(self):
        area = Source('monitor', 'Main', self.bounds)
        choices = indicator_positions([(self.left, self.left, False), (self.bounds, self.bounds, True)], area, 200, 40)
        self.assertTrue(choices)
        self.assertFalse(overlaps(choices[0], area.bounds))
        self.assertLess(choices[0][0], 0)

    def test_keep_status_outside_region_on_same_display(self):
        area = Source('region', 'Selection', (420,300,1000,800))
        choices = indicator_positions([(self.bounds, self.bounds, True)], area, 200, 40)
        self.assertFalse(overlaps(choices[0], area.bounds))

    def test_single_full_monitor_requires_exclusion(self):
        source = Source('monitor','Full',self.bounds)
        choices = indicator_positions([(self.bounds, self.bounds, True)], source, 200, 40)
        self.assertTrue(all(overlaps(choice, source.bounds) for choice in choices))
        api = MagicMock()
        api.is_window.return_value = api.is_visible.return_value = True
        api.is_iconic.return_value = False
        api.bounds.return_value = choices[0]
        api.current_excluded.return_value = False
        self.assertFalse(Windows.check_indicator(api, 77, source))
        api.current_excluded.return_value = True
        self.assertTrue(Windows.check_indicator(api, 77, source))

    def test_reject_reused_window_identifier_without_any_desktop_fallback(self):
        g = FrameGrabber.__new__(FrameGrabber)
        g.source = Source('window','selected',(0,0,96,96),123,42,13)
        g.owner_pid = 111
        g.api = MagicMock()
        g.api.is_capturable.return_value = True
        g.api.owner.return_value = (42,99)
        g.blit = MagicMock()
        g.printwindow = MagicMock()
        with self.assertRaisesRegex(OSError,'selected window'):
            g.frame()
        g.blit.assert_not_called()
        g.printwindow.assert_not_called()

    def test_capture_restricted_window_excluded_before_read(self):
        api = MagicMock()
        api.is_window.return_value = api.is_visible.return_value = True
        api.is_iconic.return_value = False
        api.get_attr.return_value = 0
        def restricted(_handle, ptr):
            ptr._obj.value = EXCLUDE
            return 1
        api.affinity.side_effect = restricted
        self.assertFalse(Windows.is_capturable(api, 12))

    def test_process_never_captures_without_start_or_visible_owner(self):
        conn = MagicMock()
        conn.poll.return_value = True
        for message in ('stop','start'):
            conn.recv.return_value = message
            with tempfile.TemporaryDirectory() as folder, patch.object(record_worker,'FrameGrabber') as grab, patch.object(record_worker,'Windows') as api:
                api.return_value.owner.return_value = (9999,10)
                temp = Path(folder)/'check.part'
                temp.write_bytes(b'')
                record_worker.run(conn, Source('monitor','test',(0,0,10,10)), 63, 9998, temp)
                grab.assert_not_called()
                self.assertFalse(temp.exists())

    def test_stop_publishes_decodable_file_without_replacing_existing(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        source = Source('monitor','test',(0,0,32,32))
        temp = Path(folder.name)/'check.part'
        temp.write_bytes(b'')
        previous = Path(folder.name)/'Recording.avi'
        previous.write_bytes(b'existing')
        conn = MagicMock()
        conn.poll.side_effect = [True, False, True]
        conn.recv.side_effect = ['start','stop']
        with patch.object(record_worker,'FrameGrabber') as grab, patch.object(record_worker,'Windows') as api, patch.object(record_worker,'timestamped_stem',return_value='Recording'):
            api.return_value.owner.return_value = (1000,10)
            api.return_value.check_indicator.return_value = True
            grab.return_value.frame.return_value = Image.new('RGB', source.size, 'yellow')
            record_worker.run(conn, source, 63, 1000, temp)
            grab.return_value.frame.assert_called_once()
        result = conn.send.call_args.args[0]
        self.assertEqual(result[0], 'saved')
        self.assertEqual(Path(result[1]).name, 'Recording (2).avi')
        self.assertIn(b'00dc', Path(result[1]).read_bytes())
        self.assertEqual(previous.read_bytes(), b'existing')
        self.assertFalse(temp.exists())


if __name__ == '__main__':
    unittest.main()
