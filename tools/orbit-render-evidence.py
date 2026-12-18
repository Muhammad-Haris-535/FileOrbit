"""Run the shipping renderer offscreen. This does not install or record Windows."""
import argparse
import io
from pathlib import Path
import statistics
import subprocess
import tempfile
from time import perf_counter_ns
from types import SimpleNamespace
import zipfile

from PIL import Image, ImageDraw, ImageFont

from fileorbit.context_view import ContextView
from fileorbit.backdrop import capture_size, softened, LIGHT_BLACK, BLUR_DIP
from fileorbit.jobs import run
from fileorbit.orbit_motion import HoverBank, close_factor
from fileorbit.orbit_render import OUTER, Layout, Renderer, poses, proximity, LABELS
from fileorbit.selection import capabilities


def get_previews(kit):
    with zipfile.ZipFile(kit) as z, tempfile.TemporaryDirectory() as tmp:
        for folder,name in [('Images','01-Alpha.png'),('Images','02-Target.jpg'),('PDF','04-Three-Pages.pdf')]:
            location=Path(tmp)/name
            location.write_bytes(z.read(f'{folder}/{name}'))
            blob,*_=run('orbit_preview',(location,))
            with Image.open(io.BytesIO(blob)) as image:
                yield name,image.convert('RGBA')

def synthetic_backdrop(desktop, scale):
    reduced=desktop.convert('RGB').resize(capture_size(*desktop.size),Image.Resampling.BOX)
    return softened(reduced,desktop.size,scale).resize(desktop.size,Image.Resampling.BILINEAR).convert('RGBA')

def lab_preview(path, previews, root_name, scene, clock, contrasts=False):
    motion=ContextView.__new__(ContextView)
    motion.had_preview=True
    motion.opened=motion.lift_at=0.
    motion.motion=True
    motion.bank=HoverBank(8,0)
    motion.submenu_at=None
    motion.app=SimpleNamespace()
    renderer=Renderer(scene)
    source=clock['actions']
    dt=1000/60
    close_at=1600
    desktop=clock['desktop']
    blur=synthetic_backdrop(desktop,scene.scale)
    sharp=desktop.copy()
    capture=ImageDraw.Draw(sharp)
    f=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',12)
    capture.text((16,desktop.height-24),"FileOrbit actual renderer replay | not a Windows screen capture",font=f,
                 fill=(245,245,245,255))
    ff=subprocess.Popen(['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pixel_format','rgba',
        '-video_size',f'{desktop.width}x{desktop.height}','-framerate','60','-i','-',
         '-c:v','libx264','-pix_fmt','yuv420p','-crf','21',str(path)],stdin=subprocess.PIPE)
    close_start=None
    try:
        for i in range(114):
            now=i*dt
            if i in (44,56,70,83):
                n=(i//10)%8
                target,_=proximity(scene,*scene.location(n,8),8)
                motion.bank.move(target,now)
            args=motion.visuals(now,source)
            if now>=close_at:
                if close_start is None:
                    close_start=args
                t,r,a,d,spread,fades,weights,*_=close_start
                q=close_factor(now-close_at)
                args=t*q,r*q,a*q,d*q,[v*q for v in spread],[v*q for v in fades],[v*q for v in weights],None,True
            travel,ring,alpha,dim,spread,fades,weights,previous,_=args
            geo=poses(scene,len(source),spread,fades,weights)
            lab=Image.blend(desktop,blur,max(0,min(1,dim)))
            lab.paste(sharp.crop((0,sharp.height-31,sharp.width,sharp.height)),(0,sharp.height-31))
            layer=renderer.draw(source,previews,root_name,travel=travel,ring=ring,opacity=alpha,
                      geometry=geo,HighContrast=contrasts,previous=previous)
            lab.alpha_composite(layer,scene.origin)
            if i==64:
                lab.save(path.with_name('Orbit-0.2.5-PNG-Renderer.png'))
            ff.stdin.write(lab.tobytes())
    finally:
        ff.stdin.close()
        if ff.wait():
            raise RuntimeError('ffmpeg did not encode the renderer replay.')

def sample_metric(scene,actions,previews):
    renderer=Renderer(scene)
    samples=[]
    # Exercise the same foreground conversion and native upload packing path,
    # but omit OS presentation. Include the first, deliberately cold cycle.
    for k in range(240):
        t=perf_counter_ns()
        age=(k%45)*1000/60
        travel=(min(1,age/320))
        spread=min(1,age/420)
        w=tuple((max(0,1-(k+i*13)%80/80.))**4 if i in {k%8,(k+1)%8,(k+7)%8} else 0. for i in range(8))
        g=poses(scene,len(actions),[spread]*len(actions),[min(1,age/110)]*len(actions),w)
        out=renderer.draw(actions,previews,'Alpha PNG, JPG, PDF',travel=travel,ring=spread,geometry=g)
        out.convert('RGBa').tobytes('raw','BGRa')
        samples.append((perf_counter_ns()-t)/1e6)
    return samples

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--kit',required=True,type=Path)
    ap.add_argument('--out',required=True,type=Path)
    args=ap.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    loaded=list(get_previews(args.kit))
    names,images=zip(*loaded)
    area=(0,0,980,760,1)
    anchor=(381,285,445,349)
    scene=Layout.from_screen(area,(415,330),anchor).viewport()
    actions=[(k,LABELS.get(k,k)) for k in capabilities([names[0]])]
    # Deliberately put both neutral light and dark surfaces behind the wheel.
    # No wallpaper or real Explorer content is necessary for testing alpha.
    base=Image.new('RGBA',area[2:4],(30,30,30,255))
    d=ImageDraw.Draw(base)
    d.rounded_rectangle((70,44,488,705),radius=20,fill=(53,53,53,255))
    d.rounded_rectangle((494,44,910,705),radius=20,fill=(215,215,215,255))
    for left,right,color in ((96,462,(70,70,70,255)),(520,884,(191,191,191,255))):
        for y in range(99,687,56):
            d.rounded_rectangle((left,y,right,y+22),radius=7,fill=color)
    lab_preview(args.out/'Orbit-0.2.5-Renderer-Replay.mp4',[images[0]],names[0],
                scene,{'desktop':base,'actions':actions})
    d=Renderer(scene)
    a=[(k,LABELS.get(k,k)) for k in capabilities([names[2]])]
    lab=synthetic_backdrop(base,scene.scale)
    lab.alpha_composite(d.draw(a,[images[2]],names[2]),scene.origin)
    lab.save(args.out/'Orbit-0.2.5-PDF-Renderer.png')
    lines=[f'Wheel body diameter: {2*OUTER} DIP. Backdrop: {BLUR_DIP} DIP blur and {LIGHT_BLACK}/255 black tint.',
           'Offline shipping Pillow foreground render + Windows premultiplied upload packing, 240 synthetic frames per mode.',
           'Timed CPU wall time only. This is not a Windows compositor/present/monitor FPS measurement. First cycle included.']
    for physical in ((1920,1080),(3840,2160)):
        low=base.convert('RGB').resize(capture_size(*physical),Image.Resampling.BOX)
        ts=[]
        for i in range(20):
            start=perf_counter_ns()
            softened(low,physical)
            ts.append((perf_counter_ns()-start)/1e6)
        lines.append(f'{physical[0]}×{physical[1]} one-time backdrop CPU filter at '
                     f'{low.width}×{low.height}: {statistics.median(ts):.2f} ms median; excludes Win32 capture/present.')
    for ratio in (1,1.25,1.5,1.75,2):
        monitor=(-2560,-140,0,1300,ratio)
        test=Layout.from_screen(monitor,(-1800,450),(-1770,390,-1700,450)).viewport()
        vals=sample_metric(test,actions,images)
        count=sum(x<=1000/60 for x in vals)
        line=(f'{ratio*100:.0f}% DPI; {test.size[0]}×{test.size[1]} reused surface; '
              f'median {statistics.median(vals):.2f} ms; p95 {statistics.quantiles(vals,n=20)[18]:.2f} ms; '
              f'max {max(vals):.2f} ms; {count}/{len(vals)} budgeted at 16.67 ms')
        lines.append(line)
    (args.out/'Orbit-0.2.5-Renderer-Performance.txt').write_text('\n'.join(lines)+'\n',encoding='utf8')
    print(*lines,sep='\n')

if __name__=='__main__':
    main()
