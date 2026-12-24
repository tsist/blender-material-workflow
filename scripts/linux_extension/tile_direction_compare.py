# SPDX-License-Identifier: GPL-3.0-or-later
"""Read actual neutral-material optical renders and observe engine limits honestly."""
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image,ImageDraw,ImageFont

out=Path(sys.argv[1]);R=512
def read(path):return json.loads(path.read_text())
def pic(engine,name):
    im=Image.open(out/f"{engine}-{name}.png").convert("RGB");assert im.size==(R,R)
    return np.asarray(im,dtype=np.float32)/255
def luma(p):return p@np.array([.2126,.7152,.0722])
def ellipse(p):
    # Weighted second moments about the actual highlight centroid. The color,
    # roughness, normal state, camera, geometry and lamp are held fixed.
    a=luma(p);weights=np.maximum(a-np.quantile(a,.78),0)
    assert np.max(a)-np.min(a)>.04
    xy=np.arange(R)-R/2;X,Y=np.meshgrid(xy,-xy)
    s=weights.sum();assert s>100
    x=(weights*X).sum()/s;y=(weights*Y).sum()/s
    X=X-x;Y=Y-y
    cov=np.array([[(weights*X**2).sum(),(weights*X*Y).sum()],
                  [(weights*X*Y).sum(),(weights*Y**2).sum()]])/s
    eig,vec=np.linalg.eigh(cov)
    principal=vec[:,-1]
    return dict(axis_angle_deg=float(np.degrees(np.arctan2(principal[1],principal[0]))%180),
                ratio=float(np.sqrt(eig[1]/eig[0])),centroid=[float(x),float(y)],
                peak=float(np.quantile(a,.999)))
def diff(a,b):
    return float(np.abs(a-b).mean())
def distance(a,b):return min(abs(a-b)%180,180-abs(a-b)%180)
stats={}
for engine in ("cycles","eevee"):
    proof=read(out/(engine+"-report.json"))
    assert proof["source_unchanged"]
    if engine=="cycles":
        assert len([k for k in proof["rows"] if k.startswith("normal")])==3
    else:
        assert proof["raytracing"] and "llvmpipe" in proof["renderer"]
    a,b,c,i=[pic(engine,n) for n in ("optical0","optical90","optical180","isotropic")]
    measurements=[ellipse(im) for im in (a,b,c,i)]
    angles=[r["axis_angle_deg"] for r in measurements]
    ratios=[r["ratio"] for r in measurements]
    delta90,delta180,delta_iso=diff(a,b),diff(a,c),diff(a,i)
    if engine=="cycles":
        assert min(ratios[:3])>1.18 and ratios[3]<1.14,(measurements)
        assert distance(angles[0],angles[1])>75 and distance(angles[0],angles[2])<8,measurements
        assert delta90>.008 and delta180<delta90/4,(delta90,delta180)
        classification="anisotropic highlight rotates with UV basis, 180 is axis-symmetric"
    else:
        # Blender 5.3 explicitly documents unsupported Principled anisotropy
        # in EEVEE. Do not pretend a rotated scalar texture proves otherwise.
        classification=("anisotropic optical response observed" if min(ratios[:3])>1.18
                        and distance(angles[0],angles[1])>75 and delta90>.008 else
                        "no verified anisotropic optical response (engine limitation)")
    behavior={"ellipses":dict(zip(("0","90","180","isotropic"),measurements)),
              "90_mean_difference":delta90,"180_mean_difference":delta180,
              "isotropic_mean_difference":delta_iso,"classification":classification}
    for side in ("left","right"):
        p0,p90,p180,bad=[pic(engine,n+"-"+side) for n in ("uv0","uv90","uv180","mapping90")]
        # Normal/roughness patterns and actual sampling locations are different;
        # no black/blank images can pass a numerical visual-difference test.
        behavior[side]=dict(uv0_vs_uv90=diff(p0,p90),uv0_vs_uv180=diff(p0,p180),
                            correct_vs_only_mapping=diff(p90,bad))
        assert min(behavior[side].values())>.004
    stats[engine]=behavior
(out/"direction-comparison.json").write_text(json.dumps(stats,indent=2),encoding="utf8")
font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",19)
heading=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",24)
for engine in ("cycles","eevee"):
    image=Image.new("RGB",(4*R,2*R+135),(29,32,38));draw=ImageDraw.Draw(image)
    draw.text((15,8),engine.upper()+" actual Blender render | one physical plate, fixed orthographic camera",font=heading,fill="white")
    draw.text((15,43),"Left/right lights are separate rows; each column within the row uses the same light and object.",font=font,fill="white")
    for j,side in enumerate(("left","right")):
        y=80+j*(R+27)
        for col,(variation,label) in enumerate((("uv0","UV 0 degrees"),("uv90","UV 90 degrees"),("uv180","UV 180 degrees"),("mapping90","Wrong: mapping only 90 degrees"))):
            x=col*R
            draw.text((x+12,y),label+" | "+side,font=font,fill="white")
            image.paste(Image.open(out/f"{engine}-{variation}-{side}.png").convert("RGB"),(x,y+25))
    image.save(out/(engine+"-direction-board.png"))
img=Image.new("RGB",(4*R,2*R+135),(29,32,38));draw=ImageDraw.Draw(img)
draw.text((15,8),"Optical diagnostic: same round disk, uniform color/roughness, normal disabled",font=heading,fill="white")
draw.text((15,43),"Only UV tangent or anisotropic gain changes within each row. EEVEE has documented anisotropy limitations.",font=font,fill="white")
for j,engine in enumerate(("cycles","eevee")):
    y=80+j*(R+27)
    for col,n in enumerate(("optical0","optical90","optical180","isotropic")):
        x=col*R
        draw.text((x+12,y),engine.upper()+" "+n,font=font,fill="white")
        img.paste(Image.open(out/f"{engine}-{n}.png").convert("RGB"),(x,y+25))
img.save(out/"optical-highlight-board.png")
print(json.dumps(stats,indent=2))
