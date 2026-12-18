"""Capture the shipping FileOrbit renderer offscreen, not the Windows desktop."""
from argparse import ArgumentParser
from collections import deque
import io
from pathlib import Path
import statistics
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import zipfile

from PIL import Image, ImageDraw, ImageFilter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fileorbit.context_view import DESKTOP_DIM
from fileorbit.jobs import run
from fileorbit.orbit_render import Layout, Renderer, LABELS, poses
from fileorbit.selection import capabilities


def backdrop(w,h):
    bg=Image.new('RGBA',(w,h),(9,20,51,255))
    blooms=Image.new('RGBA',(w,h))
    brush=ImageDraw.Draw(blooms)
    brush.ellipse((-.40*w,.16*h,.37*w,1.12*h),fill=(14,45,191,205))
    brush.ellipse((.57*w,-.49*h,1.2*w,.67*h),fill=(18,102,219,222))
    brush.ellipse((.64*w,.60*h,1.27*w,1.45*h),fill=(21,99,238,220))
    brush.ellipse((.71*w,.07*h,.99*w,.39*h),fill=(10,176,238,228))
    side=blooms.filter(ImageFilter.GaussianBlur(h*.14))
    bg.alpha_composite(side)
    bg.alpha_composite(Image.new('RGBA',bg.size,(0,0,0,DESKTOP_DIM)))
    return bg


def photograph(kit):
    with TemporaryDirectory() as tmp,zipfile.ZipFile(kit) as z:
        sample=Path(tmp)/'01-Alpha.png'
        sample.write_bytes(z.read('Images/01-Alpha.png'))
        blob,_,_=run('orbit_preview',(sample,))
    with Image.open(io.BytesIO(blob)) as im:
        return im.convert('RGBA'),sample.name


def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('--kit',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    photo,label=photograph(args.kit)
    actions=[(k,LABELS.get(k,k)) for k in capabilities([label])]
    w,h=1440,878
    scene=Layout.from_screen((0,0,w,h,1.25),(146,339),(114,307,178,371)).viewport()
    render=Renderer(scene)
    preview=[photo]
    def draw(hover=False,ratio=1):
        active=([0,0,1,0,0,0,0,0] if hover else None)
        geometry=poses(scene,len(actions),[ratio]*len(actions),[min(1,ratio*1.5)]*len(actions),active)
        return render.draw(actions,preview,label,travel=ratio,ring=ratio,opacity=1,geometry=geometry)
    wheel=draw(True)
    page=backdrop(w,h)
    page.alpha_composite(wheel,scene.origin)
    ImageDraw.Draw(page).text((18,h-31),'FileOrbit 0.2.3 | shipping renderer on a synthetic backdrop, not a Windows screen capture',
                               fill=(216,229,252,235),font_size=14)
    page.convert('RGB').save(args.out/'FileOrbit-0.2.3-Glass-Wheel-Renderer.png',optimize=True)
    draw(True).save(args.out/'FileOrbit-0.2.3-Glass-Wheel-Alpha.png',optimize=True)
    # Include upload packing, but not compositor, Tk dispatch, or monitor timing.
    samples=deque()
    for i in range(126):
        start=perf_counter_ns()
        draw((i//8)%2==1,min(1,.77+i/98)).convert('RGBa').tobytes('raw','BGRa')
        samples.append((perf_counter_ns()-start)/1e6)
    path=args.out/'Renderer-timings.txt'
    path.write_text(
        f'Shipping renderer and premultiplied upload packing: {scene.size[0]} x {scene.size[1]}; {len(samples)} frames.\n'
        f'Median: {statistics.median(samples):.2f} ms; p95: {statistics.quantiles(samples,n=20)[18]:.2f} ms.\n'
        'Offscreen CPU observation only; this is not a monitor or native Windows frame-rate result.\n',
        encoding='utf-8')
    print(path.read_text(),end='')


if __name__=='__main__':
    main()
