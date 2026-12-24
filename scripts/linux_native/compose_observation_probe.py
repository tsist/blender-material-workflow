# SPDX-License-Identifier: GPL-3.0-or-later
"""Decode the five synthetic project QA observations. This checks pixel evidence and receipt binding, not artistic approval."""
from pathlib import Path
import hashlib, json, stat, sys
from PIL import Image,ImageStat
from math import sqrt
job=Path(sys.argv[1]); state=json.loads((job/'state.json').read_bytes())
def sha(p):
    with p.open('rb') as s: return hashlib.file_digest(s,'sha256').hexdigest()
assert state['phase']=='accepted' and len(state['observations'])==1
viewid,viewsha=next(iter(state['observations'].items()))
view=job/viewid/'view.json'
assert sha(view)==viewsha
report=json.loads(view.read_bytes()); assert report['candidate_sha256']==state['head']['sha256']
assert report['receipt_sha256']==state['receipt_sha256']
summary={}
for i in report['images']:
    p=Path(i['path']); assert p.parent==view.parent and p.is_file() and sha(p)==i['sha256']
    with Image.open(p) as im:
        assert im.format=='PNG' and im.size==(512,512) and im.mode=='RGB'
        im.load(); std=ImageStat.Stat(im).stddev
        assert max(std)>1, (p.name,std)
        summary[p.name]=dict(independent_pixel_review=[round(x,2) for x in std], amount=p.stat().st_size)
layers=state['base']['request']['edit']['layers']['recipe']['layers']
expected='weight.png' if len(layers)>1 else 'base_color.png'
assert set(summary)=={'front.png','left.png','right.png','roughness.png',expected} and len({i['sha256'] for i in report['images']})>=4
print('NONAUTHOR_EVIDENCE',json.dumps(summary))
