"""Local, in-memory backdrop treatment, separate from the crisp radial foreground."""
from PIL import Image, ImageFilter

LIGHT_BLACK = 35                    # 13.7% black at rest
HIGH_CONTRAST_BLACK = 24
BLUR_DIP = 8.5
DOWNSAMPLE = 4
LONG_EDGE_LIMIT = 640                 # at most 1.6 MiB of pixels, never desktop-sized

def _clamp(t):
    return min(1.,max(0.,t))

def capture_size(width,height):
    if width<2 or height<2:
        return 0,0
    factor=max(float(DOWNSAMPLE),max(width,height)/LONG_EDGE_LIMIT)
    return max(1,round(width/factor)),max(1,round(height/factor))

def softened(image,physical_size,dpi_scale=1.):
    """Blur at the capture scale, then mix a neutral black into that image once."""
    native_w,native_h=physical_size
    if min(native_w,native_h,image.width,image.height)<1:
        raise ValueError('Invalid FilesOrbit backdrop size.')
    # Approximate a fixed DIP blur independently of capture size and monitor DPI.
    factor=(image.width/native_w+image.height/native_h)*.5
    blur=image.convert('RGB').filter(ImageFilter.GaussianBlur(max(.38,BLUR_DIP*max(.5,dpi_scale)*factor)))
    return blur.point([round(v*(255-LIGHT_BLACK)/255) for v in range(256)]*3)

def effect_alpha(visibility,has_blur,dim=LIGHT_BLACK):
    # A minimum invisible alpha is needed to let the outside-click layer hit-test.
    return max(1,round((255 if has_blur else dim)*_clamp(visibility)))
