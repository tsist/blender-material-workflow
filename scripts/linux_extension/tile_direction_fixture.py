# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a public analytic direction-test material request. Maps are not geometry baked."""
import hashlib
import json
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from surface_workflow.tiling.cycles_png import write_png

W,H=512,256
WIDTH,HEIGHT=.24,.12
TAU=2*np.pi

def channels(u,v):
    # A small periodic physical height, primarily varying across the stock.
    a=TAU*5*v
    b=TAU*(2*u+3*v)
    c=TAU*17*v
    du=.00017*TAU*2*np.cos(b)/WIDTH
    dv=(.00027*TAU*5*np.cos(a)+.00017*TAU*3*np.cos(b)+.000045*TAU*17*np.cos(c))/HEIGHT
    normal=np.stack((-du,-dv,np.ones_like(u)),axis=-1)
    normal/=np.linalg.norm(normal,axis=-1,keepdims=True)
    roughness=.30+.07*np.sin(TAU*3*v)+.025*np.cos(TAU*(u+2*v))
    brush=.94+.06*np.cos(TAU*9*v)
    return normal*.5+.5,roughness,brush

def main(root):
    assert root.is_dir()
    u,v=np.meshgrid((np.arange(W)+.5)/W,(np.arange(H)+.5)/H)
    normal,roughness,brush=channels(u,v)
    values=dict(base_color=np.asarray([.43,.47,.51])*brush[...,None],
                roughness=roughness,metallic=np.full_like(u,.91),
                anisotropy=np.full_like(u,.82),normal=normal)
    maps={}
    for k,arr in values.items():
        rgba=np.ones((H,W,4),np.float32)
        rgba[...,:3]=arr[...,None] if arr.ndim==2 else arr
        file=root/(k+".png")
        write_png(file,k,rgba)
        maps[k]=dict(path=str(file.resolve()),sha256=hashlib.sha256(file.read_bytes()).hexdigest())
    p=dict(schema="surface.tile.v1",mode="maps",name="Directional brushed metal test",
        size_m=[WIDTH,HEIGHT],resolution=[W,H],params={},maps=maps,preview=0,
        engines=["CYCLES"],channels=list(maps))
    # maps-mode expects no explicit projection channel list.
    del p["channels"]
    (root/"request.json").write_text(json.dumps(p),encoding="utf8")
if __name__=="__main__":
    main(Path(sys.argv[1]))
