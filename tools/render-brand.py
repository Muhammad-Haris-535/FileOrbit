"""Bake the original line-icon SVGs for the native layer (no SVG runtime required)."""
from pathlib import Path
import xml.etree.ElementTree as ET
from PIL import Image

root=Path(__file__).resolve().parents[1]
dest=root/'Icons'/'Raster'
dest.mkdir(exist_ok=True)
# The user-provided kit is local reviewed artwork. Do not resolve media links.
for src in sorted((root/'Icons').glob('*.svg')):
    text=src.read_text(encoding='utf-8')
    xml=ET.fromstring(text)
    assert all(e.tag.rsplit('}',1)[-1] in {'svg','path','rect','line','circle','polyline','polygon','ellipse','g'}
               and all('href' not in k for k in e.attrib) for e in xml.iter())
    # SVG circles/glyph strokes are rasterized with native alpha via CairoSVG.
    import cairosvg
    for name,tint in [('white','#FFFFFF'),('blue','#215CE3'),('grey','#617089')]:
        out=(dest/f'{src.stem}-{name}.png')
        cairosvg.svg2png(bytestring=text.replace('currentColor',tint).encode(),write_to=str(out),
                         output_width=144,output_height=144)
        with Image.open(out) as im:
            if im.mode!='RGBA' or im.getchannel('A').getbbox() is None:
                raise ValueError(f'No alpha glyph in {out}')
