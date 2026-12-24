# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import json,sys
root=Path(sys.argv[1]);report=json.loads((root/"roof-direction.json").read_text())
font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",18)
bold=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",20)
im=Image.new("RGB",(1980,1090),(28,31,37));d=ImageDraw.Draw(im)
d.text((12,7),"Standing-seam roof | same actual sloped folded sheet, same camera/lights",font=bold,fill="white")
d.text((12,35),"Image top = ridge; bottom = eave. Real shader roughness data below. Source broad, weathered tail narrow.",font=font,fill="white")
for n,angle in enumerate((0,90,180)):
    x=n*660;item=report["results"][str(angle)]
    a=Image.open(root/f"roof-uv{angle}.png");b=Image.open(root/f"actual-data-uv{angle}.png")
    assert a.size==b.size==(960,700)
    label=["Correct: downhill","Wrong: across the slope","Wrong: uphill"][n]
    d.text((x+8,65),f"UV {angle} degrees | {label}",font=bold,fill="white")
    im.paste(a.resize((660,481),Image.Resampling.LANCZOS),(x,91))
    d.text((x+8,580),f"Actual roughness | alignment {item['downhill_alignment']:+.3f}",font=font,fill="white")
    im.paste(b.resize((660,481),Image.Resampling.LANCZOS),(x,607))
im.save(root/"roof-drainage-board.png")
print(json.dumps(report,indent=2))
