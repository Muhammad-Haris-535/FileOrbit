import multiprocessing as mp
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from fileorbit.video_progress import ProgressRecords, EVENT, positive_duration
from fileorbit.video_toast import anchor
from fileorbit.jobs import worker

class ProgressTest(unittest.TestCase):
    def test_duration_is_not_invented(self):
        self.assertIsNone(positive_duration('N/A', 'inf', -1, None))
        self.assertEqual(positive_duration('N/A','240.4'), 240.4)

    def test_uses_output_timestamp_not_wall_time_and_never_premature_100(self):
        p = ProgressRecords('120')
        self.assertIsNone(p.feed(b'out_time_us=42000000\r\n'))
        self.assertEqual(p.feed(b'progress=continue\r\n'),('encoding',35,42.0,120.0))
        p.feed(b'out_time_us=30000000\n')
        self.assertEqual(p.feed(b'progress=continue\n')[1],35)
        p.feed(b'out_time_us=130000000\n')
        self.assertEqual(p.feed(b'progress=continue\n')[1],99)
        self.assertEqual(p.feed(b'progress=end\n')[:2],('encoding',99))

    def test_unknown_duration_stays_indeterminate(self):
        p = ProgressRecords(None)
        p.feed(b'out_time_us=3000000\n')
        self.assertEqual(p.feed(b'progress=continue\n'),('encoding',None,3.0,None))

    def test_anchor_respects_taskbar_and_negative_monitors(self):
        self.assertEqual(anchor((-1920,-200,0,840,1.25),438,128),(-457,693))
        self.assertEqual(anchor((0,0,1920,1040,1),350,120),(1555,905))

    def test_dispatch_keeps_progress_distinct_from_terminal(self):
        from fileorbit.app import App
        from fileorbit.video_toast import Row
        from queue import SimpleQueue
        from collections import deque
        ctx=Mock()
        ctx.events=SimpleQueue()
        ctx.spool=None
        ctx.closing=False
        ctx.capture_exiting=False
        ctx.requests=deque()
        ctx.preview_lane=None
        ctx.queue=deque()
        proc=Mock()
        pipe=Mock()
        pipe.poll.side_effect=[True,True]
        event=('encoding',42,8,19)
        pipe.recv.side_effect=[(EVENT,event),(True,'done.mp4')]
        cb=Mock()
        row=Mock(spec=Row)
        ctx.active={'one':(proc,pipe,time.monotonic()+30,cb,row,())}
        App.work_tick(ctx)
        row.update_video.assert_called_once_with(event)
        ctx.retire.assert_called_once_with('one',(True,'done.mp4'))
        cb.assert_called_once_with(True,'done.mp4')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'Requires FFmpeg')
    def test_real_worker_emits_progress_and_then_a_verified_output(self):
        with tempfile.TemporaryDirectory() as temp:
            incoming=Path(temp)/'in.mkv'
            outgoing=Path(temp)/'out.mp4'
            subprocess.run(['ffmpeg','-hide_banner','-nostdin','-v','error','-f','lavfi','-i',
                            'testsrc2=size=128x96:rate=24','-t','0.7','-c:v','mpeg4',str(incoming)],
                           check=True,timeout=10)
            ctx=mp.get_context('spawn')
            rx,tx=ctx.Pipe(duplex=False)
            job=ctx.Process(target=worker,args=(tx,'video_convert',(str(incoming),str(outgoing)),'.progress-test-'))
            job.start()
            tx.close()
            try:
                events=[]
                deadline=time.monotonic()+20
                while True:
                    self.assertTrue(rx.poll(max(0,deadline-time.monotonic())))
                    kind,value=rx.recv()
                    if kind!=EVENT:
                        break
                    events.append(value)
                self.assertTrue(kind,value)
                self.assertEqual(Path(value),outgoing)
                self.assertEqual(events[0][0],'probing')
                self.assertEqual(events[-1][0],'finalizing')
                self.assertTrue(any(e[0]=='encoding' and e[1] is not None for e in events),events)
                self.assertTrue(all(e[1] is None or 0<=e[1]<=99 for e in events))
                self.assertGreater(outgoing.stat().st_size,0)
            finally:
                job.join(2)
                if job.is_alive():
                    job.terminate()
                    job.join(2)
                rx.close()
                job.close()

if __name__=='__main__': unittest.main()
