import multiprocessing
from pathlib import Path
import tempfile
import time
import unittest

from PIL import Image

from fileorbit.platform import wake_name
from fileorbit.preview_worker import PreviewLane


class ResidentTransportTests(unittest.TestCase):
    def test_cross_language_wake_name_and_profile_separation(self):
        # The C++ header hashes low/high bytes of the same UTF-16 code units.
        base=r'C:\Users\QA\AppData\Local'
        self.assertEqual(wake_name(base),r'Local\FileOrbit-Wake-v1-89ffae33cca4da42')
        self.assertEqual(wake_name(base),wake_name(base.lower()))
        self.assertNotEqual(wake_name(base),wake_name(base.replace('QA','QB')))
        self.assertNotEqual(wake_name(base),wake_name(base + 'あ'))

    def test_one_warmed_decoder_reused_without_reading_until_request(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'source.png'
            Image.new('RGBA',(30,22),(70,153,209,150)).save(source)
            lane=PreviewLane(multiprocessing.get_context('spawn'))
            received=[]
            try:
                self.run_until(lane,lambda:lane.ready)
                pid=lane.process.pid
                self.assertTrue(lane.process.is_alive())
                self.assertIsNone(lane.current)
                self.assertEqual(received,[])
                self.assertFalse(lane.busy)
                lane.submit('first',(str(source),),lambda *data:received.append(data))
                lane.submit('cancelled',(str(source)+'-does-not-exist',),lambda *_:received.append('cancelled'))
                self.assertIsNotNone(lane.cancel('cancelled'))
                self.run_until(lane,lambda:len(received)>=1)
                self.assertTrue(received[0][0],received)
                blob,_,dims=received[0][1]
                self.assertEqual(dims,(30,22))
                self.assertTrue(blob.startswith(b'\x89PNG'))
                lane.submit('second',(str(source),),lambda *data:received.append(data))
                self.run_until(lane,lambda:len(received)>=2)
                self.assertTrue(received[1][0],received)
                self.assertEqual(lane.process.pid,pid)
                self.assertIsNone(lane.current)
            finally:
                lane.close()

    def run_until(self,lane,condition):
        end=time.monotonic()+10
        while not condition() and time.monotonic()<end:
            lane.tick()
            time.sleep(.01)
        self.assertTrue(condition(),'Preview worker did not respond')


if __name__=='__main__':
    unittest.main()
