"""Device-independent layout and genuine per-pixel artwork for the selection overlay."""
from dataclasses import dataclass
from functools import lru_cache
import math
import os
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps
from .action_copy import LABELS
from .orbit_motion import PREVIEW_MS, TOOLS_MS, HOVER_MS, CLOSE_MS, ease, unit

BASE=Path(__file__).resolve().parent.parent
# Logical geometry (DIPs), intentionally independent of desktop size.
OUTER=206
INNER=107
DISK=101
RADIUS=154
DIAMETER=42
SHADOW_MARGIN=14
ICONS={
 'Convert to MP4':'format','Convert Video':'format','To PDF':'to-pdf','Change Format':'format','Convert All':'format','Compress':'compress',
 'Compress All':'compress','Crop':'crop','Resize':'resize','Resize All':'resize',
 'Rotate':'rotate','Rotate All':'rotate','Duplicate':'duplicate','More':'more',
 'To Images':'image','To Word':'word','Split':'split','Merge':'merge','Organize':'organize',
 'Protect':'protect','Unlock':'unlock','Compress to ZIP':'archive','Text Reader':'ocr','Create ZIP':'archive','Combine to PDF':'merge',
 'Separate PDFs':'pages','Rename Copies':'rename','Extract Text':'text','OCR to Text':'ocr',
 'Remove metadata':'info','Searchable PDF':'ocr','Back':'back','Exit FileOrbit':'close',
 'Preferences':'organize','Startup':'startup','Motion':'cursor','Shortcut':'cursor',
 'Capture screenshot':'capture-camera','Capture recording':'capture-video','Capture settings':'organize',
 'OCR language':'ocr','List view':'pages','Use orbit':'rotate','folder':'folder',
}
def icon_for(action):
    return ICONS.get(action,'image')

def vector(i,n,r=RADIUS):
    a=2*math.pi*i/n
    return r*math.sin(a),-r*math.cos(a)

@dataclass(frozen=True)
class Layout:
    origin:tuple
    size:tuple
    anchor:tuple
    center:tuple
    scale:float

    @classmethod
    def from_screen(cls,area,point,bounds=None):
        left,top,right,bottom,ratio=area
        w,h=max(1,right-left),max(1,bottom-top)
        s=min(max(.25,ratio),w*.94/(2*OUTER),h*.87/(2*OUTER))
        if bounds and (left<=bounds[0]<bounds[2]<=right and top<=bounds[1]<bounds[3]<=bottom):
            src=tuple((x-left if i%2==0 else x-top) for i,x in enumerate(bounds))
        else:
            # Explicit bounded fallback: anchor is the original invocation point,
            # never a claim that an item exists under the pointer.
            x=max(0,min(w-1,point[0]-left))
            y=max(0,min(h-1,point[1]-top))
            span=16*s
            src=(max(0,x-span),max(0,y-span),min(w,x+span),min(h,y+span))
        cx=w/2
        cy=h/2
        return cls((left,top),(w,h),src,(cx,cy),s)

    def viewport(self):
        """Keep the moving foreground on a small surface, not a desktop texture."""
        w,h=self.size
        s=self.scale
        cx,cy=self.center
        ax,ay,bx,by=self.anchor
        extent=(OUTER+SHADOW_MARGIN)*s
        left=max(0,math.floor(min(cx-extent,ax-14*s)))
        top=max(0,math.floor(min(cy-extent,ay-14*s)))
        right=min(w,math.ceil(max(cx+extent,bx+14*s)))
        bottom=min(h,math.ceil(max(cy+extent,by+14*s)))
        result=Layout((self.origin[0]+left,self.origin[1]+top),(right-left,bottom-top),
                      (ax-left,ay-top,bx-left,by-top),(cx-left,cy-top),s)
        return result

    def location(self,i,n,r=RADIUS):
        dx,dy=vector(i,n,r*self.scale)
        return self.center[0]+dx,self.center[1]+dy

    def target(self,x,y,n):
        return hit_tool(poses(self,n),x,y,self.scale)

    def preview_pose(self,im_size,fraction):
        s=self.scale
        w,h=im_size
        f=min(144*s/w,104*s/h)
        dw,dh=w*f,h*f
        ax,ay,bx,by=self.anchor
        init=max(.015,min((bx-ax)/dw,(by-ay)/dh))
        scale=init+(1-init)*fraction
        x=(ax+bx)/2+(self.center[0]-(ax+bx)/2)*fraction
        y=(ay+by)/2+(self.center[1]-12*s-(ay+by)/2)*fraction
        return x,y,max(1,round(dw*scale)),max(1,round(dh*scale))

def _text_font(size,bold=False):
    return _get_font(max(1,round(size)),bool(bold))

@lru_cache(maxsize=64)
def _get_font(size,bold):
    d=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    options=[d/'SegUIVar.ttf',d/('segoeuib.ttf' if bold else 'segoeui.ttf'),
             '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']
    for p in options:
        try:
            f=ImageFont.truetype(str(p),size)
            if p==options[0] and bold:
                try:
                    f.set_variation_by_axes([min(a['maximum'],max(a['minimum'],565 if b'weight' in a['name'].lower() else a['default'])) for a in f.get_variation_axes()])
                except (OSError,ValueError):
                    pass
            return f
        except OSError:
            pass
    return ImageFont.load_default(size=size)

@lru_cache(maxsize=64)
def _glyph(key):
    p=BASE/'Icons'/'Raster'/f'{key}-white.png'
    if not p.is_file():
        p=BASE/'Icons'/'Raster'/'image-white.png'
    with Image.open(p) as im:
        return im.convert('RGBA')

@lru_cache(maxsize=384)
def _icon_image(key,d):
    glyph=_glyph(icon_for(key)).resize((d,d),Image.Resampling.LANCZOS)
    # A restrained neutral silhouette preserves white glyphs on real white apps.
    pad=max(2,round(d*.047))
    dim=(d+2*pad,d+2*pad)
    alpha=Image.new('L',dim)
    alpha.paste(glyph.getchannel('A'),(pad,pad))
    outline=alpha.filter(ImageFilter.MaxFilter(3)).point(_alpha_table(190))
    canvas=Image.new('RGBA',dim,(17,17,17,0))
    canvas.putalpha(outline)
    neutral=Image.new('RGBA',(d,d),(249,249,249))
    neutral.putalpha(glyph.getchannel('A'))
    canvas.alpha_composite(neutral,(pad,pad))
    return canvas

@lru_cache(maxsize=256)
def _alpha_table(opacity):
    return [round(i*opacity/255) for i in range(256)]

def _over(dest,layer,x,y,opacity=1):
    a=round(unit(opacity)*255)
    if not a:
        return
    if a<255:
        layer=layer.copy()
        layer.putalpha(layer.getchannel('A').point(_alpha_table(a)))
    dest.alpha_composite(layer,(round(x-layer.width/2),round(y-layer.height/2)))

@lru_cache(maxsize=512)
def _label(text,sz,width,bold=False):
    font=_text_font(sz,bold)
    text=str(text).replace('\n',' ').replace('\r',' ')
    if font.getlength(text)>width:
        while text and font.getlength(text+'…')>width:
            text=text[:-1]
        text+='…'
    x0,y0,x1,y1=font.getbbox(text,anchor='mm')
    tile=Image.new('RGBA',(max(8,x1-x0+12),max(8,y1-y0+12)))
    d=ImageDraw.Draw(tile)
    x,y=6-x0,6-y0
    d.text((x,y+1),text,font=font,anchor='mm',fill=(16,16,16,194),
           stroke_width=1,stroke_fill=(16,16,16,202))
    d.text((x,y),text,font=font,anchor='mm',fill=(251,251,251,255))
    return tile

def _text(dest,text,xy,sz,width,alpha=1,bold=False):
    if alpha>0:
        _over(dest,_label(text,round(sz),round(width),bold),*xy,alpha)

@lru_cache(maxsize=512)
def wrapped_lines(text, size, width, max_lines=2, bold=False):
    """Choose the largest readable size that fits; do not truncate commands."""
    words=text.split()
    for px in range(size, 0, -1):
        font=_text_font(px,bold)
        lines=[]
        for word in words:
            if lines and font.getlength(lines[-1]+' '+word)<=width:
                lines[-1]+=' '+word
            else:
                lines.append(word)
        if len(lines)<=max_lines and all(font.getlength(line)<=width for line in lines):
            return px,tuple(lines)
    return 1,tuple(words)

def _wrapped_text(dest,text,xy,size,width,alpha,max_lines=2,bold=False,min_size=None):
    # Short, conventional captions stay on one line if they are still readable.
    sz=max(1,round(size))
    width=max(1,round(width))
    if min_size is not None:
        for current in range(sz,max(1,round(min_size))-1,-1):
            if _text_font(current,bold).getlength(text)<=width:
                _text(dest,text,xy,current,width,alpha,bold)
                return
    px,lines=wrapped_lines(text,sz,width,max_lines,bold)
    lead=px+max(2,round(px*.16))
    start=xy[1]-lead*(len(lines)-1)/2
    for i,line in enumerate(lines):
        _text(dest,line,(xy[0],start+i*lead),px,width,alpha,bold)

@dataclass(frozen=True)
class ToolPose:
    x:float
    y:float
    size:float
    opacity:float
    hover:float
    press:float
    apex_x:float=0
    apex_y:float=0
    angle:float=0
    edge:float=0
    n:int=8
    position:int=0

def poses(layout,n,spreads=None,fades=None,weights=None,clicked=None,squash=0):
    s=layout.scale
    out=[]
    for i in range(n):
        t=weights[i] if weights else 0
        p=squash if i==clicked else 0
        spread=spreads[i] if spreads else 1
        opacity=fades[i] if fades else 1
        x,y=layout.location(i,n,RADIUS*spread+12*t)
        dx,dy=vector(i,n,29*s*(min(1.04,spread)-1))
        # Static glass stays connected at rest; it retreats under the disk on close.
        out.append(ToolPose(x,y,DIAMETER*s*(1+.20*t-.11*p),opacity,t,p,
                            layout.center[0]+dx,layout.center[1]+dy,2*math.pi*i/n,
                            math.pi/n,n,i))
    return out

def proximity(layout,x,y,n,geometry=None):
    if not n:
        return (),None
    s=layout.scale
    cx,cy=layout.center
    dx,dy=x-cx,y-cy
    r=math.hypot(dx,dy)/s
    a=math.atan2(dx,-dy)
    pitch=2*math.pi/n
    hot=round(a/pitch)%n
    delta=abs((a-hot*pitch+math.pi)%(2*math.pi)-math.pi)
    rfade=unit((r-INNER+2)/23)*unit((OUTER-r+6)/20)
    edge=delta*r
    angular=unit((r*pitch/2-edge)/11)
    amp=rfade*angular
    power=[0.]*n
    power[hot]=amp
    if n>1:
        for i in ((hot-1)%n,(hot+1)%n):
            power[i]=max(power[i],.23*amp)
    return tuple(power),hot if amp>.03 else None

def hit_tool(geometry,x,y,scale):
    result=None
    best=float('inf')
    for i,p in enumerate(geometry):
        if p.opacity<.45:
            continue
        dx,dy=x-p.apex_x,y-p.apex_y
        r=math.hypot(dx,dy)/scale
        if not INNER+1<=r<=OUTER-1:
            continue
        angle=abs((math.atan2(dx,-dy)-p.angle+math.pi)%(2*math.pi)-math.pi)
        clear=min(4,r*(p.edge-angle))
        if clear>2.4 and angle<best:
            result,best=i,angle
    return result

def _polar(a,r):
    return r*math.sin(a),-r*math.cos(a)

def _arc(a,b,r):
    n=max(2,math.ceil(abs(b-a)*r/10))
    return [_polar(a+(b-a)*i/n,r) for i in range(n+1)]

def _curve(left,corner,right):
    return [((1-t)**2*left[0]+2*(1-t)*t*corner[0]+t*t*right[0],
             (1-t)**2*left[1]+2*(1-t)*t*corner[1]+t*t*right[1]) for t in (.18,.36,.54,.72,.89,1)]

def _wedge(a,n,r,inside):
    half=math.pi/n
    lo,hi=a-half,a+half
    p0,p1=lo+1.8/r,hi-1.8/r
    q0,q1=lo+1.8/inside,hi-1.8/inside
    ro,ri=max(2.,r*.029),max(1.,r*.018)
    start=_polar(p0+ro/r,r)
    end=_polar(p1-ro/r,r)
    inn_r=_polar(q1-ri/inside,inside)
    inn_l=_polar(q0+ri/inside,inside)
    out=_arc(p0+ro/r,p1-ro/r,r)
    out+=_curve(end,_polar(p1,r),_polar(p1,r-ro))
    out.append(_polar(q1,inside+ri))
    out+=_curve(out[-1],_polar(q1,inside),inn_r)
    out+=_arc(q1-ri/inside,q0+ri/inside,inside)[1:]
    out+=_curve(inn_l,_polar(q0,inside),_polar(q0,inside+ri))
    out.append(_polar(p0,r-ro))
    out+=_curve(out[-1],_polar(p0,r),start)
    return out

def _mask_color(color,mask,level=255):
    tile=Image.new('RGBA',mask.size,color)
    tile.putalpha(mask if level==255 else mask.point(_alpha_table(level)))
    return tile

def _soft_pool(geom,tile,mask,centers,blur):
    light=Image.new('L',tile.size)
    d=ImageDraw.Draw(light)
    for cx,cy,rx,ry,n in centers:
        x,y=geom(cx,cy)
        rx*=2;ry*=2
        d.ellipse((x-rx,y-ry,x+rx,y+ry),fill=n)
    return ImageChops.multiply(light.filter(ImageFilter.GaussianBlur(blur)),mask)

@lru_cache(maxsize=96)
def _draw_sector(radius,index,n,contrast,active):
    """Paint one closed, rounded annular tile at supersampled physical DPI."""
    ratio=radius/OUTER
    r=float(radius)
    inside=INNER*ratio
    a=2*math.pi*index/n
    ss=2
    points=_wedge(a,n,r,inside)
    pad=max(6,round(12*ratio))
    x0=math.floor(min(x for x,y in points))-pad
    y0=math.floor(min(y for x,y in points))-pad
    x1=math.ceil(max(x for x,y in points))+pad
    y1=math.ceil(max(y for x,y in points))+pad
    size=((x1-x0)*ss,(y1-y0)*ss)
    geom=lambda x,y:((x-x0)*ss,(y-y0)*ss)
    path=[geom(x,y) for x,y in points]
    canvas=Image.new('RGBA',size)
    mask=Image.new('L',size)
    draw=ImageDraw.Draw(mask)
    draw.polygon(path,fill=255)
    # Keep the drop shadow outside the surface. Compositing a solid shadow
    # underneath the full face would turn "translucent" glass almost opaque.
    cast=mask.filter(ImageFilter.GaussianBlur(max(1,3.3*ratio*ss)))
    cast=ImageChops.subtract(cast,mask)
    canvas.alpha_composite(_mask_color((10,10,10),cast,151))
    if active:
        grad=((70,)*3,(175,)*3)
        floor=116
    elif contrast:
        grad=((23,)*3,(51,)*3)
        floor=239
    else:
        grad=((51,)*3,(145,)*3)
        floor=70
    gray=Image.linear_gradient('L').resize(size,Image.Resampling.BILINEAR)
    body=ImageOps.colorize(gray,grad[1],grad[0]).convert('RGBA')
    body.putalpha(mask.point(_alpha_table(floor)) if floor<255 else mask)
    canvas.alpha_composite(body)
    line=Image.new('L',size)
    ImageDraw.Draw(line).line(path+[path[0]],fill=255,width=max(2,round(3*ratio*ss)),joint='curve')
    edge0=ImageChops.multiply(line.filter(ImageFilter.GaussianBlur(8*ratio*ss)),mask)
    edge1=ImageChops.multiply(line.filter(ImageFilter.GaussianBlur(2.7*ratio*ss)),mask)
    canvas.alpha_composite(_mask_color((206,)*3,edge0,166 if active else 117))
    canvas.alpha_composite(_mask_color((245,)*3,edge1,130 if active else 97))
    ax,ay=_polar(a-.21,r*.983)
    bx,by=_polar(a+.31,inside*1.038)
    spec=.50+.32*math.cos(a+.52)**2
    bounce=.33+.30*math.sin(a+.22)**2
    u=_soft_pool(geom,canvas,mask,[(ax,ay,28*ratio,7*ratio,round(172*spec))],max(2,10*ratio))
    v=_soft_pool(geom,canvas,mask,[(bx,by,23*ratio,9*ratio,round(156*bounce))],max(2,11*ratio))
    canvas.alpha_composite(_mask_color((246,)*3,u,198))
    canvas.alpha_composite(_mask_color((233,)*3,v,157))
    rim=Image.new('L',size)
    ImageDraw.Draw(rim).line(path+[path[0]],fill=255,width=max(2,round(1.2*ratio*ss)),joint='curve')
    bevel=ImageChops.multiply(rim,mask)
    canvas.alpha_composite(_mask_color((244,)*3,bevel,177 if active else 137))
    # Draw a second, fine outer silver rail, variable like monitor-facing glass.
    silver=Image.new('RGBA',size)
    d=ImageDraw.Draw(silver)
    half=math.pi/n
    for i in range(30):
        t0,t1=i/30,(i+1)/30
        f=math.sin(math.pi*(t0+t1)/2)**.35
        th0=a-half+.034+(2*half-.069)*t0
        th1=a-half+.034+(2*half-.069)*t1
        coords=[geom(*_polar(t,r-.85*ratio)) for t in (th0,th1)]
        d.line(coords,fill=(250,250,250,round((121+52*math.cos(a-.7))*f)),width=max(2,round(1.04*ratio*ss)))
    canvas.alpha_composite(silver)
    return canvas.resize((x1-x0,y1-y0),Image.Resampling.LANCZOS),(x0,y0)

@lru_cache(maxsize=32)
def _draw_disk(radius,contrast):
    s=radius/OUTER
    rim=DISK*s
    pad=round(14*s)+3
    c=round(rim)+pad
    side=c*4
    canvas=Image.new('RGBA',(side,side))
    mask=Image.new('L',canvas.size)
    b=(2*(c-rim),2*(c-rim),2*(c+rim)-1,2*(c+rim)-1)
    ImageDraw.Draw(mask).ellipse(b,fill=255)
    cast=ImageChops.subtract(mask.filter(ImageFilter.GaussianBlur(max(1,6.2*s))),mask)
    canvas.alpha_composite(_mask_color((9,)*3,cast,164))
    grad=Image.linear_gradient('L').resize(canvas.size,Image.Resampling.BILINEAR)
    body=ImageOps.colorize(grad,(130,)*3,(44,)*3).convert('RGBA')
    body.putalpha(mask.point(_alpha_table(245 if contrast else 77)))
    canvas.alpha_composite(body)
    stroke=Image.new('L',canvas.size)
    ImageDraw.Draw(stroke).ellipse(b,outline=255,width=max(2,round(5*s)))
    near=ImageChops.multiply(stroke.filter(ImageFilter.GaussianBlur(max(1,8*s))),mask)
    canvas.alpha_composite(_mask_color((232,)*3,near,144))
    coords=lambda x,y:(2*(c+x),2*(c+y))
    lights=_soft_pool(coords,canvas,mask,[(-rim*.61,-rim*.74,18*s,7*s,158)],max(3,14*s))
    bounce=_soft_pool(coords,canvas,mask,[(rim*.50,rim*.83,28*s,8*s,146)],max(3,15*s))
    canvas.alpha_composite(_mask_color((237,)*3,lights,186))
    canvas.alpha_composite(_mask_color((237,)*3,bounce,154))
    d=ImageDraw.Draw(canvas)
    for i in range(90):
        a0=i*4
        shine=max(0,math.cos(math.radians(a0-132)))**2
        d.arc(b,a0,a0+4,fill=(243,243,243,round(98+73*shine)),
              width=max(2,round(1.9*s)))
    return canvas.resize((c*2,c*2),Image.Resampling.LANCZOS)

_ASSET_ROOT=BASE/'Brand'/'Wheel'

def _shape_offset(radius,index,n):
    coords=_wedge(2*math.pi*index/n,n,float(radius),INNER*radius/OUTER)
    pad=max(6,round(12*radius/OUTER))
    return (math.floor(min(x for x,y in coords))-pad,math.floor(min(y for x,y in coords))-pad)

@lru_cache(maxsize=36)
def _master_asset(index,active):
    name='disk' if index is None else f'sector-{index}-{"focus" if active else "clear"}'
    p=_ASSET_ROOT/(name+'.png')
    try:
        with Image.open(p) as im:
            return im.convert('RGBA')
    except OSError:
        return _draw_disk(OUTER,False) if index is None else _draw_sector(OUTER,index,8,False,active)[0]

@lru_cache(maxsize=80)
def _sector(radius,index,n,contrast,active):
    if n!=8 or contrast:
        return _draw_sector(radius,index,n,contrast,active)
    art=_master_asset(index,active)
    x,y=_shape_offset(OUTER,index,n)
    if radius!=OUTER:
        ratio=radius/OUTER
        art=art.resize((max(1,round(art.width*ratio)),max(1,round(art.height*ratio))),
                       Image.Resampling.BICUBIC)
        return art,(round(x*ratio),round(y*ratio))
    return art,(x,y)

@lru_cache(maxsize=20)
def _disk(radius,contrast):
    if contrast:
        return _draw_disk(radius,True)
    art=_master_asset(None,False)
    if radius==OUTER:
        return art
    d=max(1,round(art.width*radius/OUTER))
    return art.resize((d,d),Image.Resampling.BICUBIC)

def bake_standard_tiles():
    """Regenerate the shipping glass-only textures. No desktop or preview content."""
    _ASSET_ROOT.mkdir(parents=True,exist_ok=True)
    _draw_disk(OUTER,False).save(_ASSET_ROOT/'disk.png',optimize=True)
    for i in range(8):
        for active in (False,True):
            art,_=_draw_sector(OUTER,i,8,False,active)
            art.save(_ASSET_ROOT/f'sector-{i}-{"focus" if active else "clear"}.png',optimize=True)


class Renderer:
    """Compose cached textures into a reusable, locally bounded foreground."""
    def __init__(self,layout):
        self.layout=layout
        self.canvas=Image.new('RGBA',layout.size)
        self.preview_sources=()
        self.preview_art=()
        self._tiles={}
        self._center_logo=None

    def _prepare(self,previews):
        if len(previews)==len(self.preview_sources) and all(a is b for a,b in zip(previews,self.preview_sources)):
            return
        self.preview_sources=tuple(previews[:3])
        self._tiles.clear()
        out=[]
        for i,im in enumerate(self.preview_sources):
            _,_,w,h=self.layout.preview_pose(im.size,1)
            # Keep a modest oversampling mip; never resample the full source per frame.
            rgb=im.resize((max(1,round(w*1.12)),max(1,round(h*1.12))),Image.Resampling.LANCZOS)
            pad=max(3,round(9*self.layout.scale))
            shadow=Image.new('RGBA',(rgb.width+2*pad,rgb.height+2*pad))
            base=Image.new('RGBA',rgb.size,(10,10,10,255))
            base.putalpha(rgb.getchannel('A').point(_alpha_table(118)))
            shadow.alpha_composite(base,(pad,pad))
            shadow=shadow.filter(ImageFilter.GaussianBlur(max(1,4.3*self.layout.scale)))
            out.append((rgb,shadow,pad))
        self.preview_art=tuple(out)

    def _preview(self,dest,x,y,w,h,idx,opacity):
        key=(idx,w,h)
        art=self._tiles.get(key)
        if art is None:
            rgb,blur,pad=self.preview_art[idx]
            factor=w/rgb.width
            pic=rgb.resize((w,h),Image.Resampling.BILINEAR)
            shadow=blur.resize((max(1,w+round(2*pad*factor)),max(1,h+round(2*pad*factor))),Image.Resampling.BILINEAR)
            art=pic,shadow
            if len(self._tiles)>=96:
                self._tiles.pop(next(iter(self._tiles)))
            self._tiles[key]=art
        pic,shadow=art
        _over(dest,shadow,x,y+2.5*self.layout.scale,opacity)
        _over(dest,pic,x,y,opacity)

    def draw(self,actions,previews,title,*,travel=1,ring=1,opacity=1,
             geometry=None,previous=None,HighContrast=False,waiting=False,fill=(0,0,0,0),folder=False,
             help_text=None, help_prompt=False, center_logo=None):
        im=self.canvas
        im.paste(fill,(0,0,*self.layout.size))
        s=self.layout.scale
        c=self.layout.center
        g=geometry if geometry is not None else poses(self.layout,len(actions))
        if previous:
            self._tools(previous[0],previous[1],HighContrast)
        self._tools(actions,g,HighContrast)
        if opacity>.005 and ring>.03:
            disc=_disk(max(30,round(OUTER*s)),HighContrast)
            _over(im,disc,*c,opacity*unit(ring*2.8))
        if center_logo is not None:
            if self._center_logo is None or self._center_logo[0] is not center_logo:
                logo=center_logo.copy()
                logo.thumbnail((max(1,round(103*s)),)*2,Image.Resampling.LANCZOS)
                self._center_logo=(center_logo,logo)
            _over(im,self._center_logo[1],*c,opacity)
            return im
        if help_text and ring>.12:
            label,description=help_text
            strength=opacity*unit(ring*3)
            _wrapped_text(im,label,(c[0],c[1]-36*s),17*s,154*s,strength,2,True)
            _wrapped_text(im,description,(c[0],c[1]+13*s),15*s,153*s,strength,4)
            return im
        self._prepare(previews)
        if previews:
            for i,art in reversed(list(enumerate(previews[:3]))):
                x,y,w,h=self.layout.preview_pose(art.size,travel)
                if i:
                    x+=(-1 if i==2 else 1)*17*s*travel
                    y-=7*s*travel
                    w=max(1,round(w*.78));h=max(1,round(h*.78))
                self._preview(im,x,y,w,h,i,
                              opacity if i==0 else opacity*unit(travel*1.18))
            _text(im,title,(c[0],c[1]+54*s),15.5*s,167*s,
                  opacity*unit(travel)**3,True)
        elif folder:
            glyph=_icon_image('folder',round(38*s))
            _over(im,glyph,c[0],c[1]-34*s,opacity)
            _text(im,title,(c[0],c[1]+18*s),15.5*s,165*s,opacity,True)
        elif waiting:
            _text(im,'Loading preview…',(c[0],c[1]),14*s,174*s,.9*opacity)
        else:
            _text(im,title,(c[0],c[1]-8*s),16*s,165*s,opacity,True)
            _text(im,'Preview unavailable',(c[0],c[1]+17*s),12*s,158*s,.87*opacity)
        if help_prompt and ring>.6:
            _text(im,'Hover for help',(c[0],c[1]+74*s),12*s,129*s,.88*opacity)
        return im

    def _tools(self,actions,geometry,contrast):
        s=self.layout.scale
        radius=max(30,round(OUTER*s))
        for (key,label),p in zip(actions,geometry):
            if p.opacity<.008:
                continue
            art,loc=_sector(radius,p.position,p.n,contrast,False)
            t=p.hover**2.1
            if t>.035:
                hot,_=_sector(radius,p.position,p.n,contrast,True)
                art=Image.blend(art,hot,unit(t+.11*p.press))
            px,py=round(p.apex_x+loc[0]),round(p.apex_y+loc[1])
            if p.opacity<.999:
                art=art.copy()
                art.putalpha(art.getchannel('A').point(_alpha_table(round(255*unit(p.opacity)))))
            self.canvas.alpha_composite(art,(px,py))
            # Match the reference's vertical pictogram / caption lockup, inside the wedge.
            icon_px=max(2,round(s*(43+2.4*p.hover-4.1*p.press)))
            dx,dy=vector(p.position,p.n,RADIUS*s)
            gx=p.apex_x+dx
            gy=p.apex_y+dy
            icon_y=gy-(17+p.press*1.8)*s
            _over(self.canvas,_icon_image(key,icon_px),gx,icon_y,p.opacity)
            if p.opacity>.15:
                max_label=min(106,2*RADIUS*math.tan(math.pi/max(3,p.n))*.82)
                _wrapped_text(self.canvas,label,(gx,gy+18*s),15*s,max_label*s,
                              p.opacity,2,True,min_size=13*s)

def frame(layout, actions, previews, title, *, travel=1, spread=1, opacity=1, hover=None,
          hover_mag=0, previous=None, previous_mag=0, high_contrast=False, waiting=False,
          action_opacity=1):
    """Standalone rendering path for tests and renderer-only evidence (not live Windows)."""
    n=len(actions)
    weights=[hover_mag if i==hover else previous_mag if i==previous else 0 for i in range(n)]
    geometry=poses(layout,n,[spread]*n,[opacity*action_opacity]*n,weights)
    scrim=(0,0,0,round((42 if high_contrast else 1)*unit(opacity)))
    return Renderer(layout).draw(actions,previews,title,travel=travel,ring=spread,
                                 opacity=opacity,geometry=geometry,HighContrast=high_contrast,
                                 waiting=waiting,fill=scrim)
