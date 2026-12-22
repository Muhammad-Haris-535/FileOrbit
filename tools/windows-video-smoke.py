"""Run with the installed/staged Windows Python. Uses only synthetic media."""
import json
from pathlib import Path
import multiprocessing as mp
import subprocess
import tempfile

from fileorbit.jobs import worker
from fileorbit.video import OUTPUTS, engine
from fileorbit.video_progress import EVENT
import time

def main():
    ffmpeg, ffprobe = engine('ffmpeg'), engine('ffprobe')
    ctx = mp.get_context('spawn')
    with tempfile.TemporaryDirectory(prefix='FilesOrbit-video-smoke-') as directory:
        folder = Path(directory)
        source = folder / 'synthetic input.mkv'
        subprocess.run([ffmpeg,'-hide_banner','-nostdin','-loglevel','error','-f','lavfi',
                        '-i','testsrc2=size=128x96:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=48000',
                        '-t','0.8','-c:v','mpeg4','-c:a','aac',str(source)],check=True,timeout=30)
        for ext in OUTPUTS:
            target = folder / ('converted.'+ext)
            read,write = ctx.Pipe(duplex=False)
            job = ctx.Process(target=worker,args=(write,'video_convert',(str(source),str(target)),'.smoke-'))
            job.start()
            write.close()
            try:
                deadline=time.monotonic()+75
                checkpoints=[]
                while True:
                    assert read.poll(max(0,deadline-time.monotonic())), 'Video worker timed out'
                    ok,value=read.recv()
                    if ok!=EVENT:
                        break
                    checkpoints.append(value)
                assert checkpoints and checkpoints[0][0]=='probing'
                assert checkpoints[-1][0]=='finalizing'
                assert ok,value
                probe = subprocess.check_output([ffprobe,'-v','error','-show_entries','stream=codec_type,codec_name',
                                                 '-of','json',str(target)],timeout=15)
                streams=json.loads(probe)['streams']
                assert {s['codec_type'] for s in streams}=={'video','audio'}
                subprocess.run([ffmpeg,'-nostdin','-v','error','-xerror','-i',str(target),'-f','null','-'],
                               check=True,timeout=20)
                print(ext, ", ".join(s['codec_name'] for s in streams), 'decoded OK', flush=True)
            finally:
                if job.is_alive():
                    job.join(1)
                if job.is_alive():
                    job.terminate()
                    job.join(3)
                read.close()
                job.close()

if __name__=='__main__':
    mp.freeze_support()
    main()
