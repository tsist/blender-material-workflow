"""Independent image checks. Only the proof uses local NumPy, Pillow and bundled FFmpeg."""
from hashlib import sha256
from pathlib import Path
import os
import subprocess
import sys

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from common import check, read, save, sha

# Working regression budgets for these 352 px comparison renders, fixed before proof.
LIMITS = dict(base_color=3e-5, data=8e-6, repeat_mae=.1, paired_mae=.5, paired_p95=2)
POINTS = {
    "ten": [(45,195),(68,195),(125,200),(200,165),(200,340),(420,299),(420,180)],
    "five": [(48,70),(140,70),(186,70),(279,70),(325,70),(371,70),(192,231),(432,328)]}


def external(path, spec, n):
    fmt = "rgb48be" if spec["components"] == "RGB" else "gray16be"
    raw = subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-nostdin",
        "-threads","1","-i",str(path),"-f","rawvideo","-pix_fmt",fmt,"-threads","1","-"],timeout=30)
    check(sha256(raw).hexdigest() == spec["scanline_sha256"], "FFMPEG " + path.name)
    arr = np.frombuffer(raw, dtype=">u2").reshape(n,n,-1)[::-1]
    check(arr.shape[2] == (3 if fmt == "rgb48be" else 1), "CHANNEL_COUNT")
    return arr


def locate(g, x, y, n):
    uv = (np.array([x,y])+.5)/n
    coords = np.array(g["uv"])
    for i, indices in enumerate(g["triangles"]):
        a,b,c = coords[indices]
        u,v = np.linalg.solve(np.column_stack([b-a,c-a]),uv-a)
        if min(u,v,1-u-v) >= -1e-8:
            face = int(np.searchsorted(np.cumsum([len(f) for f in g["faces"]]),indices[0],side="right"))
            return dict(x=x,y=y,uv=uv.tolist(),face=face,tri=i,loops=indices,
                        barycentric=[float(1-u-v),float(u),float(v)],raw={},cold={},png16={})
    raise ValueError(f"off chart {x} {y}")


def channels(case, src, cold, pack, d):
    g = read(pack/"geometry.json")
    n = d["resolution"]
    probes = [locate(g,x*n//512,y*n//512,n) for x,y in POINTS[case]]
    def values(file):
        return np.memmap(file,mode="r",dtype="<f4",shape=(n,n,4))
    metrics = {}
    passes = read(src/"result.json")["passes"]
    for key,item in passes.items():
        raw_path = src/"raw"/item["path"]
        check(sha(raw_path) == item["sha256"], "RAW_CHANGED")
        raw = values(raw_path)
        count = 3 if key in ["normal","base_color"] else 1
        for p in probes:
            p["raw"][key] = raw[p["y"],p["x"],:count].tolist()
        if key.startswith("W:"):
            continue
        spec = d["maps"][key]
        codes = external(pack/spec["path"],spec,n)
        decoded = values(cold/(key+".f32"))
        actual = decoded[:,:,:count]
        expected = raw[:,:,:count]
        raw_max = float(np.max(np.abs(actual-expected)))
        if key == "normal":
            v = expected.astype(np.float64)*2-1
            length = np.linalg.norm(v,axis=-1,keepdims=True)
            check(np.max(abs(length-1))<=.005,"INVALID_NORMAL")
            expected = .5+.5*v/length
            del v, length
        diff = np.abs(actual - expected)
        peak = float(diff.max())
        check(peak <= LIMITS["base_color" if key=="base_color" else "data"], (key,peak))
        metrics[key] = dict(max_abs=peak,raw_max_abs=raw_max,mean_abs=float(diff.mean(dtype=np.float64)),
                            pixels=n*n,ffmpeg_scanlines="exact",png_codes_sha256=spec["scanline_sha256"])
        for p in probes:
            x,y = p["x"],p["y"]
            p["cold"][key] = decoded[y,x,:count].tolist()
            p["png16"][key] = codes[y,x].tolist()
        for mark in spec["direction_marks"]:
            check(codes[mark["y"],mark["x"]].tolist() == mark["rgb16"], "DIRECTION_MARK")
    # Compare to the independent fixture equations at named points away from the seams.
    if case == "ten":
        steel,mixed,paint = [p["raw"] for p in probes[:3]]
        check(abs(steel["metallic"][0]-1)<2e-6 and abs(mixed["metallic"][0]-128/255)<2e-6 and
              abs(paint["metallic"][0])<2e-6, "METAL_BOUNDARY")
        check(abs(mixed["W:paint"][0] - 127/255)<2e-6, "PAINT_WEIGHT")
        check(abs(probes[3]["raw"]["W:grip"][0]-.75*128/255)<2e-6, "GRIP_WEIGHT")
        for p in probes:
            r,g,b = p["raw"]["normal"]
            check((g-.5)*(p["uv"][1]-.5)>0 and (r-.5)*(p["uv"][0]-.5)<0
                  and b>.98, "NORMAL_DIRECTION")
            p["direction"] = dict(tangent=[2*v-1 for v in (r,g,b)], flipped_y=1-2*g)
    else:
        for p in probes:
            raw = p["raw"]
            v = p["uv"][1]
            ceramic = (170 if v<.5 else 210)/255
            glaze, haze, polish, grip = (raw["W:"+k][0] for k in ("glaze","haze","polish","grip"))
            before = (ceramic*(1-glaze)+.2*glaze)*(1-haze)+.84*haze
            expected = before*(1-polish)*(1-grip) + .1*grip
            check(abs(expected-raw["roughness"][0])<2e-6, ("FIVE_LAYERS",p,expected))
            p["roughness_expected"] = expected
        check(probes[3]["raw"]["W:grip"][0] == 1. and probes[4]["raw"]["W:grip"][0] == 0.,
              "GRIP_POINTS")
    return dict(channels=metrics,points=probes)


def pixels(path):
    with Image.open(path) as img:
        return np.array(img.convert("RGBA"),dtype=np.int16)


def errors(a,b):
    mask = (a[:,:,3]==255) & (b[:,:,3]==255)
    check(mask.sum()>40000, "EMPTY_FRAME")
    diff = np.abs(a[:,:,:3]-b[:,:,:3])
    q = diff[mask]
    y,x = np.unravel_index(np.argmax(diff.max(axis=2)*mask),mask.shape)
    return dict(opaque=int(mask.sum()),alpha_mismatch=int(np.sum(a[:,:,3]!=b[:,:,3])),
                mae=float(q.mean()),p95=float(np.percentile(q,95)),maximum=int(q.max()),
                over_12=int((q.max(axis=1)>12).sum()),peak_xy_from_top=[int(x),int(y)])


def frame(a):
    alpha = a[:,:,3:4]/255.
    return Image.fromarray((a[:,:,:3]*alpha + 27*(1-alpha)).astype("uint8"))


def sheet(root, src, cold, fault, label):
    metrics = {}
    fontpath = Path(os.environ["WINDIR"])/"Fonts/msyh.ttc"
    font = ImageFont.truetype(str(fontpath),17)
    title = ImageFont.truetype(str(fontpath),23)
    width = 352
    canvas = Image.new("RGB",(width*4+5*16, 4*(width+52)+110),(19,23,29))
    draw = ImageDraw.Draw(canvas)
    draw.text((16,15),label,fill="#f2f5f9",font=title)
    for i,t in enumerate(("作者节点","标准图冷重开","绝对差 × 12","强制错误对照")):
        draw.text((16+i*(width+16),62),t,fill="#a6cbdf",font=font)
    for j,(engine,light) in enumerate((("cycles","upper"),("cycles","lower"),
                                        ("eevee","upper"),("eevee","lower"))):
        key = engine+"-"+light
        f = key+".png"
        a,b,c = [pixels(p/f) for p in (src,cold,fault)]
        pair, bad = errors(a,b),errors(a,c)
        check(pair["mae"]<=LIMITS["paired_mae"] and pair["p95"]<=LIMITS["paired_p95"]
              and pair["alpha_mismatch"]==0, (key,pair))
        check(bad["mae"] > pair["mae"]*4, ("INSENSITIVE_FAULT",key,bad))
        row = dict(author_vs_cold=pair,author_vs_fault=bad)
        if light=="upper":
            for name,base,img in [("author",src,a),("cold",cold,b)]:
                rep = row[name+"_repeat"] = errors(img,pixels(base/(key+"-repeat.png")))
                check(rep["mae"]<=LIMITS["repeat_mae"], ("REPEAT",key,rep))
        metrics[key] = row
        delta = np.abs(a[:,:,:3]-b[:,:,:3])*12
        delta[np.minimum(a[:,:,3],b[:,:,3])<255] = 0
        y = 95+j*(width+52)
        for i,img in enumerate((frame(a),frame(b),Image.fromarray(np.clip(delta,0,255).astype("uint8")),frame(c))):
            canvas.paste(img,(16+i*(width+16),y))
        caption = ("Cycles" if engine=="cycles" else "EEVEE") + ("   上方光" if light=="upper" else "   下方光")
        caption += f"        重建平均绝对差 {pair['mae']:.4f}    最大 {pair['maximum']}        错误版平均绝对差 {bad['mae']:.4f}    （8 位 RGB 色阶）"
        draw.text((16,y+width+7),caption,fill="#c6d1dd",font=font)
    for light in ("upper","lower"):
        metrics["cross_engine_"+light] = {
            name:errors(pixels(p/("cycles-"+light+".png")),pixels(p/("eevee-"+light+".png")))
            for name,p in [("author",src),("cold",cold)]}
    canvas.save(root/"compare.png")
    return metrics


def evaluate(root):
    result = dict(budgets=LIMITS,ffmpeg=imageio_ffmpeg.get_ffmpeg_version(),cases={})
    for case in ("ten","five"):
        path = root/case
        exp,rec = [read(path/(op+".json")) for op in ("export","rebuild")]
        src = Path(exp["artifacts"]["folder"])/"author"
        cold = Path(rec["artifacts"]["folder"])/"cold"
        pack = Path(exp["data"]["manifest"]).parent
        d = read(pack/"manifest.json",exp["data"]["manifest_sha256"])
        details = channels(case,src,cold,pack,d)
        stage = read(src/"result.json")["stage"]
        ctrl = read(path/"faults/result.json")
        check(stage == read(cold/"result.json")["stage"] == ctrl["forced_flip" if case=="ten" else "forced_uv"],
              "STAGE_DIFFERENCE")
        label = ("十图混合    /    法线绿通道翻转" if case=="ten" else "五层混合    /    误用 WrongUV")
        fault = path/"faults"/("forced-flip" if case=="ten" else "forced-uv")
        details["renders"] = sheet(path,src/"renders",cold/"renders",fault,label)
        details["render_sha256"] = {str(f.relative_to(path)):sha(f)
            for directory in (src/"renders",cold/"renders",fault) for f in directory.glob("*.png")}
        details["manifest_sha256"] = exp["data"]["manifest_sha256"]
        details["rejected"] = sorted(read(path/"rejections.json"))
        save(path/"measurements.json",details)
        result["cases"][case] = dict(channels=details["channels"],renders=details["renders"],
                                     render_count=len(details["render_sha256"]),
                                     measurements_sha256=sha(path/"measurements.json"))
    save(root/"checked.json",result)
    print("Independent checks passed at",root)


if __name__ == "__main__":
    evaluate(Path(sys.argv[1]).resolve())
