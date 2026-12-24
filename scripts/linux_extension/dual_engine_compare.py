# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare actual saved PNGs, not screenshots, stand-ins, or an engine enumeration."""
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

root=Path(sys.argv[1])
def load(name,engine):
    return json.loads((root/(name+"-"+engine+".json")).read_text())
engines=("CYCLES","BLENDER_EEVEE")
views=("front","threequarter")
metrics={}
images={}
for engine in engines:
    reports=[load(k,engine) for k in ("native","receiver")]
    assert all(r["engine"]==engine and r["samples"]==32 and r["film_transparent"]
               and r["color_transform"]=="AgX" and r["exposure"]==0 for r in reports)
    if engine=="BLENDER_EEVEE":
        assert all(r["raytracing"] and not r["background"] for r in reports)
    for i,view in enumerate(views):
        a,b=[r["frames"][i] for r in reports]
        assert a["view"]==b["view"]==view and a["camera_matrix"]==b["camera_matrix"]
        assert a["bounds"]==b["bounds"]
        arrays=[np.asarray(Image.open(root/c["image"]).convert("RGBA"),np.int16) for c in (a,b)]
        A,B=arrays
        images[engine,view]=A
        assert A.shape==B.shape==(540,800,4)
        mask=(A[...,3]>250)&(B[...,3]>250)
        assert mask.sum()>50000 and (A[...,3]==0).sum()>50000
        delta=np.abs(A[...,:3]-B[...,:3])[mask]/255
        mae=float(delta.mean());p95=float(np.quantile(delta,.95))
        # Real exchange comparisons: color/brightness tolerances per engine;
        # do not force Cycles and EEVEE's different integrators to agree.
        assert mae<.025 and p95<.10,(engine,view,mae,p95)
        regions={}
        for ob,bounds in a["bounds"].items():
            x0,y0,x1,y1=bounds
            cx,cy=(x0+x1)/2,(y0+y1)/2;width=x1-x0;height=y1-y0
            xlo,xhi=round(cx-width*.28),round(cx+width*.28)
            ylo,yhi=round(cy-height*.28),round(cy+height*.28)
            arr=A[ylo:yhi,xlo:xhi,:]
            assert np.mean(arr[...,3]>250)>.98,(ob,bounds)
            l=arr[...,:3].astype(float)/255 @ np.array([.2126,.7152,.0722])
            regions[ob]=dict(mean=float(l.mean()),p99=float(np.quantile(l,.99)),
                 standard_deviation=float(l.std()),highlight_fraction=float((l>.73).mean()))
        # On the flat coupons the disabled-normal control must really remove
        # contrast. A dark/blank rendered image cannot pass this control.
        assert regions["Plane 1"]["standard_deviation"] > regions["Plane 2"]["standard_deviation"]+.018, (engine,view,regions)
        metrics[engine+"/"+view]=dict(native_vs_receiver_mae=mae,p95=p95,visible_pixels=int(mask.sum()),
                                      silhouette_difference=float(np.abs(A[...,3]-B[...,3]).mean()/255),
                                      measured_regions=regions)
for view in views:
    A,B=(images[e,view] for e in engines)
    mask=(A[...,3]>250)&(B[...,3]>250)
    metrics["cross_engine/"+view]={"mae":float(np.abs(A[...,:3]-B[...,:3])[mask].mean()/255),
                                  "silhouette_difference":float(np.abs(A[...,3]-B[...,3]).mean()/255)}
(root/"comparison.json").write_text(json.dumps(metrics,indent=2),encoding="utf8")
# Contact sheets preserve every pixel in the constituent RGB(A) originals.
# Only composite transparent backgrounds and label, no image manipulation.
font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",18)
bold=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",19)
for view in views:
    board=Image.new("RGB",(1600,1220),(31,34,40));drawing=ImageDraw.Draw(board)
    drawing.text((18,10),"Actual Blender renders | "+view+" | CYCLES CPU and EEVEE Mesa software",font=bold,fill="white")
    drawing.text((18,37),"Each: left original, middle half roughness, right same but normal disabled. Top: sphere; bottom: flat coupon.",font=font,fill=(210,215,220))
    for y,engine in enumerate(engines):
        for x,kind in enumerate(("native","receiver")):
            img=Image.open(root/(kind+"-"+engine+"-"+view+".png")).convert("RGBA")
            yy=66+y*570;xx=x*800
            drawing.text((xx+15,yy),engine+" | "+("native editable Surface" if kind=="native" else "PNG-only independent reconstruction"),font=bold,fill="white")
            board.paste(img,(xx,yy+26),img)
    board.save(root/("side-by-side-"+view+".png"))
print(json.dumps(metrics,indent=2))
