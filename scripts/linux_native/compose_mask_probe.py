# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure the actual paired roughness and coverage in the interior of a known two-layer test sphere."""
import argparse
import json
from PIL import Image

def measure(folder, low, high, strength, base, coat):
    with Image.open(folder/'weight.png') as w, Image.open(folder/'roughness.png') as r:
        assert w.size==r.size==(512,512) and w.mode==r.mode=='RGB'
        sw, sr = w.load(), r.load()
        expected = [(int(255*x*strength+0.5),int(255*(base+(coat-base)*x*strength)+0.5)) for x in (low,high)]
        assert abs(expected[1][0]-expected[0][0])>30 and abs(expected[1][1]-expected[0][1])>20
        good=[0,0]; opposite=0; total=0; notgray=0
        for y in range(128,385):
            for x in range(128,385):
                if (x-256)**2+(y-256)**2>128**2:continue
                total+=1
                wc,rc=sw[x,y],sr[x,y]
                if max(wc)-min(wc)>1 or max(rc)-min(rc)>1: notgray+=1;continue
                mw=[abs(wc[0]-ew)<=3 for ew,er in expected]
                mr=[abs(rc[0]-er)<=3 for ew,er in expected]
                good[0]+=mw[0] and mr[0]; good[1]+=mw[1] and mr[1]
                opposite+=((mw[0] and mr[1]) or (mw[1] and mr[0]))
        result=dict(pixels=total,expected_pairs=expected,paired_counts=good,opposite=opposite,color_pixels=notgray)
        assert notgray==0 and min(good)>total*.08 and sum(good)>total*.80 and opposite<total*.005,result
        return result

if __name__=='__main__':
    from pathlib import Path
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('folder',type=Path)
    for k in ('low','high','strength','base','coat'):p.add_argument('--'+k,type=float,required=True)
    print('NONAUTHOR_LAYER_QA',json.dumps(measure(**vars(p.parse_args()))))
