"""Repeatable surface field examples. Run from the Blender AI project root."""
import argparse
from pathlib import Path
import json
from hashlib import sha256
import sys
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from surface_workflow.tiling.cycles_png import write_png


def saturate(a):
    return np.clip(a, 0., 1.)


def mix(a, b, t):
    return a + (b-a)*t


class Period:
    """Texel centres, increasing V up, lengths in metres."""
    def __init__(self, width, metres, seed, samples=1):
        self.grid = width
        width *= samples
        self.width, self.height = width, width//2
        self.span = (metres, metres/2)
        self.u, self.v = np.meshgrid((np.arange(width, dtype='f')+.5)/width,
                                     (np.arange(self.height, dtype='f')+.5)/self.height)
        self.seed = seed

    def noise(self, key, nx, ny, warp=0):
        """Independent wrapped lattices keep unchanged layers stable during edits."""
        rng = np.random.default_rng([self.seed, key])
        z = rng.standard_normal((ny,nx), dtype='f')
        x, y = self.u*nx, (self.v+warp)*ny
        i, j = np.floor(x).astype('i'), np.floor(y).astype('i')
        tx, ty = x-i, y-j
        tx, ty = tx*tx*(3-2*tx), ty*ty*(3-2*ty)
        def row(k):
            return mix(z[k%ny,i%nx], z[k%ny,(i+1)%nx], tx)
        return mix(row(j), row(j+1), ty).astype('f')

    def normal(self, z):
        dx = (np.roll(z,-1,1)-np.roll(z,1,1))*self.width/(2*self.span[0])
        dy = (np.roll(z,-1,0)-np.roll(z,1,0))*self.height/(2*self.span[1])
        return .5+.5*np.stack((-dx,-dy,np.ones_like(z)),2)/np.sqrt(1+dx*dx+dy*dy)[...,None]


def filament(p, gain):
    drift = .001*p.noise(3,5,3)
    fine = p.noise(5,33,p.grid//2,drift)
    brush = .64*p.noise(7,13,p.grid//4,drift)+.55*fine
    haze = p.noise(9,19,29)
    scratch = np.zeros_like(brush)
    rng = np.random.default_rng([p.seed,11])
    for cx, cy, slope in rng.uniform([0,0,-1],[1,1,1],(16,3)):
        x, y = (p.u-cx+.5)%1-.5, (p.v-cy+.5)%1-.5
        scratch = np.maximum(scratch,np.exp(-((y+slope*x)*(p.grid//2))**2-(x/.012)**4))
    metal = np.array([.53,.55,.58],dtype='f')
    z = (4*brush-17*scratch)*1e-6*gain
    return dict(base_color=metal*(1+.058*brush+.02*haze)[...,None],
                roughness=.32+.041*brush+.021*haze+.08*scratch,
                anisotropy=.76+.03*brush-.16*scratch, metallic=np.ones_like(z),
                wear=scratch), z, dict(anisotropic_rotation=.25)


def lattice(p, gain, columns=6, rib_width=.138, clusters=9, waves=1):
    # Rounded bronze ribs, rivet crown, oxide, waterline and clustered shell rims.
    x, y = (p.u*columns+.31)%1-.5, (p.v*(columns//2)+.18)%1-.5
    r = np.hypot(x,y)
    d = np.minimum(abs(x),abs(y))
    rib = saturate((rib_width/2-d)/.021)
    rivet = np.sqrt(saturate(1-(r/.086)**2))
    wave_y = y-.28-.08*np.sin(2*np.pi*x)
    if waves == 2:
        wave_y = abs(wave_y)-.036
    wave = np.exp(-(wave_y/.021)**2)*(1-rib)
    cloud = p.noise(10,17,9)
    grit = p.noise(11,p.grid//3,p.grid//6)
    pits = saturate(-grit-.83)
    wet = saturate(.44+.24*cloud+.18*np.sin(2*np.pi*p.v+cloud))
    oxide = saturate(wet+.23*grit+.23*p.noise(12,87,51)-.28*rib-.52*rivet)
    rim = np.zeros_like(r)
    rng = np.random.default_rng([p.seed,13])
    for cx, cy in rng.random((clusters,2)):
        for ox, oy, radius in rng.uniform([-.017,-.035,.003],[.017,.035,.008],(7,3)):
            a = (p.u-cx-ox+.5)%1-.5
            b = ((p.v-cy-oy+.5)%1-.5)/2
            q = np.hypot(a,b)/radius
            rim = np.maximum(rim,np.exp(-((q-.68)/.27)**2))
    shell = saturate(1.6*rim)
    bronze = np.array([.31,.158,.067],dtype='f')
    green = np.array([.034,.142,.119],dtype='f')
    rgb = mix(bronze,green,oxide[...,None])*(.74+.2*grit+.28*rivet-.25*pits)[...,None]
    rgb = mix(rgb,np.array([.49,.41,.29],dtype='f'),shell[...,None])
    z = gain*(.002*rim+.0028*rib+.0034*rivet+.00065*wave-.00047*pits+.00016*grit)
    return dict(base_color=rgb, roughness=.33+.34*oxide+.11*shell+.05*grit,
                metallic=(1-oxide)**2*(1-shell), mask=oxide,
                coat_weight=.17*wet*(1-shell)), z, dict(coat_roughness=.24)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('field', choices=['filament','lattice'])
    parser.add_argument('out', type=Path)
    parser.add_argument('--width', type=int, choices=[512,1024,2048,4096], default=1024)
    parser.add_argument('--seed', type=int, default=46)
    parser.add_argument('--metres', type=float, required=True)
    parser.add_argument('--gain', type=float, default=1)
    parser.add_argument('--preview', type=int, default=320)
    parser.add_argument('--samples',type=int,choices=[1,2],default=1,help='samples per axis at fixed output pitch')
    parser.add_argument('--columns', type=int, choices=range(4,17,2), default=6)
    parser.add_argument('--rib-width', type=float, default=.138, help='fraction of panel pitch')
    parser.add_argument('--clusters', type=int, default=9)
    parser.add_argument('--waves', type=int, choices=[1,2], default=1)
    parser.add_argument('--relief-sigma', type=float, help='wrapped separation radius in output pixels')
    parser.add_argument('--subdivision', type=int, choices=range(1,7), default=None)
    parser.add_argument('--proof', action='store_true', help='full material witness set')
    a = parser.parse_args()
    if a.subdivision is not None and a.relief_sigma is None:
        parser.error('subdivision requires relief-sigma')
    if a.relief_sigma is not None and not .25 <= a.relief_sigma <= 24.:
        parser.error('relief-sigma .25..24')
    if a.width*a.samples > 4096 or not .06 <= a.rib_width <= .35 or not 0 <= a.clusters <= 48:
        parser.error('width * samples <= 4096, rib width .06.. .35, clusters 0..48')
    if not (.001 <= a.metres <= 100 and 0 < a.gain <= 5 and 128 <= a.preview <= 2048 and a.seed >= 0):
        parser.error('metres .001..100, gain (0,5], preview 128..2048, seed >= 0')
    out = a.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    p = Period(a.width,a.metres,a.seed,a.samples)
    if a.field == 'filament':
        fields,z,params = filament(p,a.gain)
    else:
        fields,z,params = lattice(p,a.gain,a.columns,a.rib_width,a.clusters,a.waves)
    if a.samples == 2:
        # Integrate linear signals over each pixel before deriving tangent slopes.
        def down(v):
            return v.reshape(a.width//2,2,a.width,2,*v.shape[2:]).mean(axis=(1,3))
        fields = {k:down(v) for k,v in fields.items()}
        z = down(z)
        p = Period(a.width,a.metres,a.seed)
    scale = float(np.max(abs(z)))*2.01
    fields.update(height=.5+z/scale,normal=p.normal(z))
    maps = {}
    for key, values in fields.items():
        path = out/(key+'.png')
        if values.ndim == 2:
            values = np.broadcast_to(values[...,None],(*z.shape,3))
        write_png(path,key,saturate(values))
        maps[key] = dict(path=str(path),sha256=sha256(path.read_bytes()).hexdigest())
    req = dict(schema='surface.tile.v1',mode='maps',name=a.field+' '+str(a.seed),
               size_m=p.span,resolution=[p.width,p.height],maps=maps,params=params,
               height=dict(zero=.5,scale_m=scale),preview=a.preview,engines=['CYCLES','BLENDER_EEVEE'])
    if a.relief_sigma is not None:
        req['relief']=dict(**req['height'],split_sigma_px=a.relief_sigma,units_per_metre=2*np.pi/a.metres,
                           method='DISPLACEMENT',subdivision=a.subdivision or 4)
    if a.proof:
        req['studio']=dict(proof=True,device='AUTO',samples=24,rig='strip' if a.field=='filament' else 'neutral')
    with (out/'maps.json').open('x', encoding='utf-8') as f:
        json.dump(req,f,indent=2)
    print(out/'maps.json')


if __name__ == '__main__':
    main()
