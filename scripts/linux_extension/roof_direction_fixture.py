# SPDX-License-Identifier: GPL-3.0-or-later
"""New public, asymmetric drainage masks. A directional fixture, not a production roof texture."""
from pathlib import Path
import sys,hashlib,json
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from surface_workflow.tiling.cycles_png import write_png
W,H=256,512; WIDTH,LENGTH=.24,.48
def field(u,v):
    # Rain begins near ridge-side source deposits; channels gradually narrow
    # downhill, losing concentration after the terminus. Not 180-degree symmetric.
    def trail(x,start,end,head,tail,wiggle):
        f=np.clip((v-start)/(end-start),0,1)
        envelope=np.clip((v-start)/.045,0,1)*np.clip((end-v)/.07,0,1)
        center=x+wiggle*np.sin(2*np.pi*f)
        dx=(u-center+.5)%1-.5
        width=head*(1-f)+tail*f
        return np.exp(-.5*(dx/width)**2)*envelope
    main=trail(.5,.07,.84,.071,.010,0)
    others=np.maximum(trail(.15,.13,.64,.026,.006,.014),
                     trail(.85,.23,.92,.035,.008,.012))
    stain=np.maximum(main,.63*others)
    # Distinct diffuse chalky/light mineral residue and dry-history roughness.
    grain=.012*np.sin(2*np.pi*(31*u+4*v))+.008*np.cos(2*np.pi*51*v)
    color=np.array([.082,.095,.115])*(1+grain[...,None]*2)
    color=color*(1-stain[...,None]*.46)+np.array([.27,.245,.210])*stain[...,None]*.46
    rough=np.clip(.39+grain+.37*stain,0,1)
    # Independent micro-normal analytic ripple; stain itself is thin coating
    # residue, not represented as a large raised/displaced damaged roof.
    du=.000009*2*np.pi*31*np.cos(2*np.pi*(31*u+4*v))/WIDTH
    dv=.000009*2*np.pi*4*np.cos(2*np.pi*(31*u+4*v))/LENGTH
    n=np.stack((-du,-dv,np.ones_like(du)),axis=-1)
    n/=np.linalg.norm(n,axis=-1,keepdims=True)
    return dict(base_color=color,roughness=rough,metallic=np.zeros_like(u),normal=n*.5+.5)
if __name__=="__main__":
    root=Path(sys.argv[1]);u,v=np.meshgrid((np.arange(W)+.5)/W,(np.arange(H)+.5)/H);maps={}
    for k,data in field(u,v).items():
        rgba=np.ones((H,W,4),np.float32);rgba[...,:3]=data[...,None] if data.ndim==2 else data
        p=root/(k+".png");write_png(p,k,rgba)
        maps[k]=dict(path=str(p.resolve()),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
    req=dict(schema="surface.tile.v1",mode="maps",name="Coated roof rain direction witness",
             size_m=[WIDTH,LENGTH],resolution=[W,H],params={},maps=maps,preview=0,engines=["CYCLES"])
    (root/"request.json").write_text(json.dumps(req))
