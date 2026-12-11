import subprocess,sys,json,hashlib
from pathlib import Path
import numpy as np
from PIL import Image,ImageChops,ImageDraw
from scipy.ndimage import distance_transform_edt
root=Path.cwd()
sh=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
N=2048
def gray(p):
    x=np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-threads','1','-i',str(p),'-frames:v','1','-threads','1','-f','rawvideo','-pix_fmt','rgba64be','-']),'>u2').reshape(N,N,4)
    assert np.all(x[:,:,:3]==x[:,:,:1])
    return x[:,:,0].astype(np.int32)
a,b=(gray(Path(p)) for p in sys.argv[1:3])
M=np.array(Image.open('latch-front-add-2048.png'))/65535
D=(b-a)/65535
changed=D!=0
want=M*(.81-a/65535)
distance=distance_transform_edt(~(M>0))
out={'mask_nonzero':int((M>0).sum()),'roughness_changed_texels':int(changed.sum()),
     'roughness_diff_max':float(D.max()),'roughness_diff_min':float(D.min()),
     'diff_outside_mask':int((changed & (M==0)).sum()),
     'max_changed_distance_to_mask_px':float(distance[changed].max()),
     'interior_formula_abs_max':float(np.max(np.abs(D[M>.1]-want[M>.1]))),
     'interior_formula_abs_mean':float(np.mean(np.abs(D[M>.1]-want[M>.1])))}
# Classify every changed texel center against the evaluated, named UV atlas.
yy,xx=np.where(changed)
geo=json.loads(Path('Material-R36-latch-witness-proof/replay/surface.json').read_text())
assert geo['exact_uv']=='UVMap'
covers=[set() for _ in range(len(xx))]
for tri in geo['triangles']:
    x,y=(np.array(tri['uv'])*[N,-N]+[-.5,N-.5]).T
    den=(y[1]-y[2])*(x[0]-x[2])+(x[2]-x[1])*(y[0]-y[2])
    if abs(den)<1e-10:continue
    ba=((y[1]-y[2])*(xx-x[2])+(x[2]-x[1])*(yy-y[2]))/den
    bb=((y[2]-y[0])*(xx-x[2])+(x[0]-x[2])*(yy-y[2]))/den
    for i in np.flatnonzero((ba>=-1e-9)&(bb>=-1e-9)&(1-ba-bb>=-1e-9)):
        covers[i].add(tri['face'])
out['changed_texel_centers_other_face']=sum(bool(v-{614}) for v in covers)
out['changed_texel_centers_uncovered']=sum(not v for v in covers)
out['changed_texel_centers_face_614']=sum(v=={614} for v in covers)
out['changed_bbox_xyxy']=[int(xx.min()),int(yy.min()),int(xx.max()),int(yy.max())]


print(json.dumps(out,indent=2))
