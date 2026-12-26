"""Repeatable surface field examples. Run from the Blender AI project root."""
import argparse
from pathlib import Path
import json
from hashlib import sha256
import sys
import numpy as np

sys.path.insert(0, str(Path.cwd() / "tools"))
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


def cluster_layout(seed, count):
    """Capture all centres first, then all members, preserving the legacy draw order."""
    rng = np.random.default_rng([seed, 13])
    groups = []
    for i, centre in enumerate(rng.random((count, 2)), 1):
        name = f"cluster-{i:03d}"
        members = rng.uniform([-.017, -.035, .003], [.017, .035, .008], (7, 3))
        groups.append(dict(id=name, uv=centre.tolist(), enabled=True,
                           shells=[dict(id=f"{name}.shell-{j:02d}", uvr=row.tolist())
                                   for j, row in enumerate(members, 1)]))
    return groups


def rim_field(p, groups, disabled):
    # Even when the last cluster is disabled, keep the baseline's numeric precision.
    dtype = np.result_type(p.u, np.float64(0)) if groups else p.u.dtype
    rim = np.zeros(p.u.shape, dtype=dtype)
    for group in groups:
        if group["id"] in disabled:
            continue
        cx, cy = np.asarray(group["uv"], dtype=np.float64)
        for item in group["shells"]:
            ox, oy, radius = np.asarray(item["uvr"], dtype=np.float64)
            du = (p.u[0]-cx-ox+.5)%1-.5
            dv = ((p.v[:, 0]-cy-oy+.5)%1-.5)/2
            # The profile rounds to zero beyond q=8.2 even in binary64.
            xs = np.flatnonzero(abs(du) <= 8.2 * radius)
            ys = np.flatnonzero(abs(dv) <= 8.2 * radius)
            q = np.hypot(du[xs][None, :], dv[ys][:, None]) / radius
            window = np.ix_(ys, xs)
            rim[window] = np.maximum(rim[window], np.exp(-((q-.68)/.27)**2))
    return rim


def lattice(p, gain, columns=6, rib_width=.138, clusters=9, waves=1, *, layout=None, disabled=()):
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
    groups = cluster_layout(p.seed, clusters) if layout is None else layout
    rim = rim_field(p, groups, disabled)
    shell = saturate(1.6*rim)
    bronze = np.array([.31,.158,.067],dtype='f')
    green = np.array([.034,.142,.119],dtype='f')
    rgb = mix(bronze,green,oxide[...,None])*(.74+.2*grit+.28*rivet-.25*pits)[...,None]
    rgb = mix(rgb,np.array([.49,.41,.29],dtype='f'),shell[...,None])
    z = gain*(.002*rim+.0028*rib+.0034*rivet+.00065*wave-.00047*pits+.00016*grit)
    return dict(base_color=rgb, roughness=.33+.34*oxide+.11*shell+.05*grit,
                metallic=(1-oxide)**2*(1-shell), mask=oxide,
                coat_weight=.17*wet*(1-shell)), z, dict(coat_roughness=.24)


COORDINATES = "UV V up, radius in fractions of width"
DEFAULTS = dict(width=1024, seed=46, gain=1, samples=1, columns=6,
                rib_width=.138, clusters=9, waves=1)


def layout_hash(record):
    raw = json.dumps(record, allow_nan=False, sort_keys=True, separators=(',', ':'))
    return sha256(raw.encode()).hexdigest()


def load_layout(path):
    """Read a frozen all-on fixture. Visibility is an operation, never an in-place edit."""
    def check(value, why="invalid lattice layout"):
        if not value:
            raise ValueError(why)

    def unique(items):
        obj = dict(items)
        check(len(items) == len(obj), "duplicate layout field")
        return obj

    def vector(v, n):
        return type(v) is list and len(v) == n and all(type(x) in (int, float) for x in v)

    check(path.is_file(), "layout file not found")
    with path.open('rb') as f:
        raw = f.read(262145)
    check(len(raw) <= 262144, "layout exceeds 256 KiB")
    doc = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)
    check(type(doc) is dict and doc.get("schema") in ("lattice.layout.v1", "lattice.layout.v2"),
          "unknown layout version")
    legacy = doc["schema"] == "lattice.layout.v1"
    extra = {"target"} if legacy else {"sha256", "relief_sigma", "subdivision"}
    keys = set(DEFAULTS) - {"width"}
    check(set(doc) == keys | extra | {"schema", "size_m", "resolution", "coordinates", "height"},
          "unexpected layout fields")
    check(doc["coordinates"] == COORDINATES)
    check(vector(doc["size_m"], 2) and .001 <= doc["size_m"][0] <= 100
          and doc["size_m"][1] == doc["size_m"][0]/2)
    res = doc["resolution"]
    check(vector(res, 2) and all(type(v) is int for v in res)
          and res[0] in (512, 1024, 2048, 4096) and res[1] * 2 == res[0])
    check(all(type(doc[k]) is int for k in ("seed", "samples", "columns", "waves"))
          and 0 <= doc["seed"] < 2**32 and doc["samples"] in (1, 2)
          and doc["columns"] in range(4, 17, 2) and doc["waves"] in (1, 2))
    check(type(doc["gain"]) in (int, float) and 0 < doc["gain"] <= 5
          and type(doc["rib_width"]) in (int, float) and .06 <= doc["rib_width"] <= .35)
    height = doc["height"]
    check(type(height) is dict and set(height) == {"zero", "scale_m"} and height["zero"] == .5
          and type(height["scale_m"]) in (int, float) and 1e-9 <= height["scale_m"] <= 1e3)
    groups = doc["clusters"]
    check(type(groups) is list and len(groups) <= 48)
    ids = set()
    for g in groups:
        check(type(g) is dict and set(g) == {"id", "uv", "enabled", "shells"} and g["enabled"] is True)
        check(type(g["id"]) is str and g["id"] not in ids, "duplicate cluster ID")
        ids.add(g["id"])
        check(vector(g["uv"], 2) and all(0 <= x < 1 for x in g["uv"]))
        check(type(g["shells"]) is list and len(g["shells"]) == 7)
        for s in g["shells"]:
            check(type(s) is dict and set(s) == {"id", "uvr"} and type(s["id"]) is str
                  and vector(s["uvr"], 3))
            x, y, r = s["uvr"]
            check(abs(x) <= .017 and abs(y) <= .035 and .003 <= r <= .008)
        g["shells"].sort(key=lambda s: s["id"])
        check([s["id"] for s in g["shells"]] == [f"{g['id']}.shell-{i:02d}" for i in range(1, 8)],
              "missing or duplicate shell ID")
    groups.sort(key=lambda g: g["id"])
    check(ids == {f"cluster-{i:03d}" for i in range(1, len(groups)+1)}, "invalid cluster IDs")
    if legacy:
        # The P0 record predates checksums. Independently reproduce its original
        # layout now and the full-state range before writing any files.
        check(doc["target"] in ids and groups == cluster_layout(doc["seed"], len(groups)),
              "changed legacy layout")
    else:
        sigma, subdiv = doc["relief_sigma"], doc["subdivision"]
        check(sigma is None or (type(sigma) in (int, float) and .25 <= sigma <= 24))
        check(subdiv is None or (type(subdiv) is int and 1 <= subdiv <= 6 and sigma is not None))
        check(doc.pop("sha256") == layout_hash(doc), "changed layout or height range")
    return doc


def prepare_layout(a, out):
    if a.field != 'lattice' and (a.layout or a.save_layout or a.disable_cluster):
        raise ValueError("layout options require lattice")
    if a.disable_cluster and not a.layout:
        raise ValueError("--disable-cluster requires --layout")
    doc = load_layout(a.layout) if a.layout else None
    if doc:
        settings = dict(DEFAULTS, width=doc["resolution"][0], metres=doc["size_m"][0],
                        relief_sigma=doc.get("relief_sigma"), subdivision=doc.get("subdivision"))
        settings.update({k: doc[k] for k in DEFAULTS if k not in ("width", "clusters")})
        settings["clusters"] = len(doc["clusters"])
        for key, value in settings.items():
            supplied = getattr(a, key)
            if supplied is not None and supplied != value:
                raise ValueError("--" + key.replace('_', '-') + " conflicts with frozen layout")
            setattr(a, key, value)
        missing = set(a.disable_cluster) - {g["id"] for g in doc["clusters"]}
        if missing or len(set(a.disable_cluster)) != len(a.disable_cluster):
            raise ValueError("unknown or duplicate --disable-cluster ID")
    else:
        for key, value in DEFAULTS.items():
            if getattr(a, key) is None:
                setattr(a, key, value)
    if a.metres is None:
        raise ValueError("--metres is required unless --layout is supplied")
    if a.save_layout:
        path = a.save_layout
        file = path.resolve()
        if (path.suffix.lower() != '.json' or path.exists() or path.is_symlink()
                or file in (out, out / 'maps.json') or file in out.parents):
            raise ValueError("--save-layout needs a new .json file distinct from maps.json")
        if not (0 <= a.seed < 2**32):
            raise ValueError("frozen seed must be in 0..4294967295")
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('field', choices=['filament','lattice'])
    parser.add_argument('out', type=Path)
    parser.add_argument('--width', type=int, choices=[512,1024,2048,4096])
    parser.add_argument('--seed', type=int)
    parser.add_argument('--metres', type=float, help='period width, required without --layout')
    parser.add_argument('--gain', type=float)
    parser.add_argument('--preview', type=int, default=320)
    parser.add_argument('--samples',type=int,choices=[1,2],help='samples per axis at fixed output pitch')
    parser.add_argument('--columns', type=int, choices=range(4,17,2))
    parser.add_argument('--rib-width', type=float, help='fraction of panel pitch')
    parser.add_argument('--clusters', type=int, help='regenerate distribution, default 9')
    parser.add_argument('--waves', type=int, choices=[1,2])
    layouts = parser.add_mutually_exclusive_group()
    layouts.add_argument('--save-layout', type=Path, help='lattice: freeze all placements and height range in a new JSON')
    layouts.add_argument('--layout', type=Path, help='lattice: use a frozen JSON. Omit disabled IDs to restore')
    parser.add_argument('--disable-cluster', action='append', default=[], metavar='ID',
                        help='with --layout only. Repeat for multiple IDs, e.g. cluster-009')
    parser.add_argument('--relief-sigma', type=float, help='wrapped separation radius in output pixels')
    parser.add_argument('--subdivision', type=int, choices=range(1,7), default=None)
    parser.add_argument('--proof', action='store_true', help='full material witness set')
    a = parser.parse_args()
    out = a.out.resolve()
    try:
        doc = prepare_layout(a, out)
    except (OSError, ValueError, TypeError, RecursionError, OverflowError) as exc:
        parser.error(str(exc))
    if a.subdivision is not None and a.relief_sigma is None:
        parser.error('subdivision requires relief-sigma')
    if a.relief_sigma is not None and not .25 <= a.relief_sigma <= 24.:
        parser.error('relief-sigma .25..24')
    if a.width*a.samples > 4096 or not .06 <= a.rib_width <= .35 or not 0 <= a.clusters <= 48:
        parser.error('width * samples <= 4096, rib width .06.. .35, clusters 0..48')
    if not (.001 <= a.metres <= 100 and 0 < a.gain <= 5 and 128 <= a.preview <= 2048 and a.seed >= 0):
        parser.error('metres .001..100, gain (0,5], preview 128..2048, seed >= 0')
    if out.exists():
        parser.error('output directory already exists')
    p = Period(a.width,a.metres,a.seed,a.samples)

    def down(v):
        return v.reshape(a.width//2,2,a.width,2,*v.shape[2:]).mean(axis=(1,3))

    def check_scale(baseline):
        if float(np.max(abs(baseline))) * 2.01 != doc["height"]["scale_m"]:
            parser.error('stored scale does not match original all-on height range')

    if a.field == 'filament':
        fields,z,params = filament(p,a.gain)
    else:
        groups = doc["clusters"] if doc else cluster_layout(a.seed, a.clusters)
        args = (p, a.gain, a.columns, a.rib_width, a.clusters, a.waves)
        # A checksum cannot establish the physical height range. When disabling
        # groups, replay the all-on field first, then release it before the edit.
        if a.disable_cluster:
            original_z = lattice(*args, layout=groups)[1]
            check_scale(down(original_z) if a.samples == 2 else original_z)
            del original_z
        fields,z,params = lattice(*args, layout=groups, disabled=a.disable_cluster)
        del args
    if a.samples == 2:
        # Integrate linear signals over each pixel before deriving tangent slopes.
        fields = {k:down(v) for k,v in fields.items()}
        z = down(z)
        p = Period(a.width,a.metres,a.seed)
    if doc and not a.disable_cluster:
        check_scale(z)
    scale = doc["height"]["scale_m"] if doc else float(np.max(abs(z)))*2.01
    if doc or a.save_layout:
        if not (1e-9 <= scale <= 1e3 and np.max(abs(z)) <= scale / 2):
            parser.error('height out of frozen range, refusing to clip or rescale')
    fields.update(height=.5+z/scale,normal=p.normal(z))
    out.mkdir(parents=True,exist_ok=False)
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
    if a.save_layout:
        frozen = dict(schema="lattice.layout.v2", coordinates=COORDINATES, seed=a.seed,
                      clusters=groups, size_m=p.span, resolution=req["resolution"],
                      samples=a.samples, columns=a.columns, rib_width=a.rib_width,
                      waves=a.waves, gain=a.gain, height=req["height"],
                      relief_sigma=a.relief_sigma, subdivision=a.subdivision)
        frozen["sha256"] = layout_hash(frozen)
        a.save_layout.parent.mkdir(parents=True, exist_ok=True)
        with a.save_layout.open('x', encoding='utf-8') as f:
            json.dump(frozen, f, allow_nan=False, indent=2)
    with (out/'maps.json').open('x', encoding='utf-8') as f:
        json.dump(req,f,indent=2)
    print(out/'maps.json')


if __name__ == '__main__':
    main()
