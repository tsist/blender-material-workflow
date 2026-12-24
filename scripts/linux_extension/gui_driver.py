# SPDX-License-Identifier: GPL-3.0-or-later
"""Drive only a disposable X11 display and this test's new Blender profile."""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import subprocess
import time

from PIL import ImageGrab, ImageOps


def main(root, evidence):
    root, evidence = root.resolve(), evidence.resolve()
    evidence.mkdir(exist_ok=True)
    assert os.environ.get("SURFACE_GUI_FIXTURE")=="1", "Run inside this test's isolated Xvfb display"
    assert root.is_dir() and (root/"fixture-owner").is_file()
    history=[]
    def status():
        if (root/"ui-error.json").is_file():
            raise RuntimeError((root/"ui-error.json").read_text())
        p=root/"ui.json"
        return json.loads(p.read_text()) if p.exists() else {}
    def wait(predicate, what, timeout=15):
        at=time.monotonic()
        while time.monotonic()-at<timeout:
            s=status()
            if predicate(s):
                return s
            time.sleep(.2)
        raise RuntimeError(f"{what}: {status()}")
    def screenshot(name):
        image=ImageGrab.grab(xdisplay=os.environ["DISPLAY"]).convert("RGB")
        image.save(evidence/(name+".png"))
        return image
    def x(*args):
        subprocess.run(["xdotool",*map(str,args)],check=True,timeout=5)
    def move_click(px,py, count=1):
        # XWarpPointer completion is not Blender redraw completion. Allow the
        # CPU-rendered hover frame and separate the press/release across frames.
        x("mousemove",int(px),int(py))
        time.sleep(.45)
        for _ in range(count):
            x("mousedown",1)
            time.sleep(.09)
            x("mouseup",1)
            if count>1:
                time.sleep(.07)
        time.sleep(.50)
    def image():
        return ImageGrab.grab(xdisplay=os.environ["DISPLAY"]).convert("RGB")
    def color_bounds(im,typ):
        pts=[]
        rx,ry,rw,rh=status()["region"]
        h=im.height
        for y in range(max(0,h-ry-rh),min(h,h-ry),2):
            for px in range(max(0,rx),min(im.width,rx+rw),2):
                r,g,b=im.getpixel((px,y))
                if b>175 and ((typ=="cyan" and g>175 and r<90) or (typ=="magenta" and r>175 and g<90)):
                    pts.append((px,y))
        if len(pts)<80:
            return None
        xs,ys=zip(*pts)
        return min(xs),min(ys),max(xs),max(ys)
    def color(typ):
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            bounds=color_bounds(image(),typ)
            if bounds and bounds[2]-bounds[0]>24 and bounds[3]-bounds[1]>24:
                return bounds
            time.sleep(.3)
        raise RuntimeError("No rendered "+typ+" preview")
    def words(rect,psm=6):
        im=image().crop(rect)
        # A fixed zoom improves recognition of Blender's small default labels.
        im=ImageOps.invert(im.convert("L")).resize((im.width*3,im.height*3))
        bio=io.BytesIO(); im.save(bio,format="PNG")
        cmd=["tesseract","stdin","stdout","-l","chi_sim+eng","--psm",str(psm),"tsv"]
        out=subprocess.run(cmd,input=bio.getvalue(),capture_output=True,check=True,timeout=15)
        result=[]
        for t in csv.DictReader(io.StringIO(out.stdout.decode()),delimiter="\t"):
            if t["text"].strip():
                left,top,width,height=[int(t[k])/3 for k in ("left","top","width","height")]
                result.append((t["text"],rect[0]+left+width/2,rect[1]+top+height/2))
        return result
    def locate(text,rect):
        hits=words(rect)
        for word,px,py in hits:
            if text.lower() in word.lower():
                return px,py
        raise RuntimeError(f"No visible {text}: {hits}")
    try:
        s=wait(lambda s:s.get("category_tab")=="Surface" and s["category"]=="Brick","sidebar",timeout=55)
        assert "llvmpipe" in s["renderer"].lower() or "softpipe" in s["renderer"].lower(), s
        assert not s["materials"] and s["active"]!="ZincFinish"
        r=s["region"]; h=image().height
        assert tuple(s["window"])==image().size, "Expected borderless fullscreen on private display"
        panel=(r[0],h-r[1]-r[3],r[0]+r[2],h-r[1])
        cyan=color("cyan")
        screenshot("01-brick")
        # The category button shows the fixture's unambiguous ASCII category above the thumbnail.
        header=(panel[0],panel[1],panel[2],cyan[1])
        x0,y0=locate("Brick",header)
        move_click(x0,y0)
        screenshot("02-categories")
        # Act on the visible category menu (not the initially displayed Brick label).
        popup=(max(0,panel[0]-150),max(0,y0-120),min(image().width,panel[2]+180),int(y0+190))
        popup=tuple(map(int,popup))
        move_click(*locate("Zinc",popup))
        wait(lambda s:s.get("category")=="Zinc" and s["asset"]=="ZincFinish","category change")
        magenta=color("magenta")
        screenshot("03-zinc")
        # Locate the append/assign row from its geometry: in this exact official
        # panel it lies below the thumbnail, metadata and reuse checkbox. Only
        # candidate rows with both button backgrounds are clicked. Never run the
        # operator as a fallback; a missing visible control is a test failure.
        im=image()
        x1=int(panel[0]+r[2]*.22); x2=int(panel[0]+r[2]*.62)
        box=(panel[0],magenta[3],panel[2],min(panel[3],magenta[3]+190))
        def all_rows(rect):
            hits=words(rect)
            rows=[]
            for w,px,py in sorted(hits,key=lambda i:i[2]):
                dst=next((row for row in rows if abs(row[0][2]-py)<7),None)
                if dst is None: rows.append([(w,px,py)])
                else: dst.append((w,px,py))
            return [( "".join(i[0] for i in sorted(line,key=lambda a:a[1])).replace(" ",""),
                     round(sum(i[2] for i in line)/len(line)) ) for line in rows]
        rows=all_rows(box)
        history.append({"after_preview_rows":rows})
        action_y=next((y for t,y in rows if ("追加" in t or "活动槽" in t or "应用到" in t)),None)
        if action_y is None:
            # Blender 5.3.0's Chinese button labels sit inside two short
            # adjacent buttons. OCR sometimes returns only their icons. The
            # actual window capture shows this row one standard row below the
            # reusable-material checkbox; use the visible menu-to-menu pitch.
            reuse=next((y for t,y in rows if "复用" in t and "材质" in t),None)
            _,material_y=locate("ZincFinish",(panel[0],panel[1],panel[2],magenta[1]))
            _,category_y=locate("Zinc",(panel[0],panel[1],panel[2],int(material_y-5)))
            pitch=material_y-category_y
            if reuse is None or not 17 <= pitch <= 36:
                raise RuntimeError(f"Append/apply row not identified: {rows}")
            action_y=round(reuse+pitch)
        move_click(x1,action_y)
        wait(lambda s:s.get("materials")==["ZincFinish"] and s["active"]!="ZincFinish","append without assignment")
        assigned=lambda s:s.get("materials")==["ZincFinish"] and s["active"]=="ZincFinish" and abs(s["gain"]-1)<1e-5
        for attempt in range(3):
            if assigned(status()): break
            move_click(x2,action_y)
            try:
                wait(assigned,"assign existing editable material",timeout=3)
                break
            except RuntimeError:
                if attempt==2: raise
        clickbox=(panel[0],action_y,panel[2],panel[3])
        screenshot("04-assigned")
        _,yy=locate("Roughness",clickbox)
        # Double-click enters the native number field; select-all and type via X11.
        move_click(panel[0]+r[2]*.62,yy,2)
        x("key","ctrl+a"); x("type","0.5"); x("key","Return")
        wait(lambda s:s.get("gain")==.5,"edit roughness on the real panel")
        rows=all_rows(clickbox)
        history.append({"finish_rows":rows})
        yexp=next((y for t,y in rows if "导出" in t or "平铺贴图" in t),None)
        if yexp is None: raise RuntimeError(f"Export label not found: {rows}")
        screenshot("05-gain")
        move_click(panel[0]+r[2]*.48,yexp)
        try:
            s=wait(lambda s:s.get("chooser"),"native file chooser",timeout=4)
        except RuntimeError:
            # The Return that commits a numeric field may consume the next
            # click when focus is still leaving the field. Retry only on the
            # same visible named button, never run the operator indirectly.
            if status().get("chooser") or "FILE_BROWSER" in status().get("editor_types",[]):
                raise
            x("mousemove",int(panel[0]+20),int(yexp-15))
            move_click(panel[0]+r[2]*.48,yexp)
            s=wait(lambda s:s.get("chooser"),"native file chooser after focus correction")
        screenshot("06-file-chooser")
        # The observer has set only the disposable destination path. Confirm
        # using the native chooser's Return binding, not export_finish(EXEC).
        x("key","Return")
        wait(lambda s:bool(list((root/"exports").glob("Surface-*/manifest.json"))),"file chooser confirmation")
        screenshot("07-after-export")
        (root/"save-request").touch(exist_ok=False)
        wait(lambda s:(root/"display-result.blend").is_file(),"save",timeout=20)
        (evidence/"window.json").write_text(json.dumps({"renderer":s["renderer"],"category":"Zinc",
            "thumbnail_bounds":[cyan,magenta],"panel_gain":s["gain"],"coordinates":history,
            "hardware_gpu":False,"production":False},indent=2))
    finally:
        screenshot("last-frame")
        (evidence/"ui-trace.json").write_text(json.dumps({"last":status(),"labels":history},ensure_ascii=False))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path);p.add_argument("evidence",type=Path)
    a=p.parse_args()
    main(a.root,a.evidence)
