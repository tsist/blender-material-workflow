"""Compare cold Blender readback to source codes and independent equations."""
import json
import math
from isolated import write_json
from fixture import texel


def mix(a,b,w):
    return [(1-w)*x+w*y for x,y in zip(a,b,strict=True)]


def unit(v):
    length=math.sqrt(sum(x*x for x in v))
    return [x/length for x in v]


def bench(x,y):
    def code(k):
        c=texel(k,x,y)
        if k=="pH":
            return [int.from_bytes(c,"big")/65535]*3
        return [n/255 for n in (c*3)[:3]]
    raw={k:code(k) for k in ("pC","sC","pO","sO","pN","sN","pH","gR","gM","chip")}
    def srgb(k):
        return [((v+.055)/1.055)**2.4 if v>.04045 else v/12.92 for v in raw[k]]
    def normal(k):
        return unit([2*v-1 for v in raw[k]])
    paint=1-raw["chip"][0]
    w=.75*raw["gM"][0]
    ao,r,m=mix(raw["sO"],raw["pO"],paint)
    # Compare direction before the very small height gradient. Observe the
    # actual height separately, do not claim an exact analytic bump derivative.
    n=unit(mix(normal("sN"),normal("pN"),paint))
    return dict(color=mix(srgb("sC"),srgb("pC"),paint),rma=[r*(1-w)+w*raw["gR"][0],m,ao],
                weights=[paint,w,0],normal=[v*.5+.5 for v in n]),raw


def other(key,x,y):
    check=(x//16+y//16)%2
    glaze=check*{"noGlaze":0,"zero":0,"independent":.25}.get(key,.75)
    haze=0 if key in ("noHaze","zero","independent") else .5
    u,v=(x+.5)/64,(y+.5)/64
    gray=32769/65535 if key=="sixteen" else 128/255
    w=((0 if u<16/47 else gray if u<31/47 else 1) if v<15/31 else (1 if u<16/47 else 0))
    if key=="noPolish":
        w=0
    value=[.025,.09,.16,(170 if v<.5 else 210)/255]
    layers=[([.9,.24,.024,.2],glaze),([.1,.65,.42,.84],haze)]
    if key=="reorder":
        layers.reverse()
    for c,strength in layers:
        value=mix(value,c,strength)
    return dict(color=value[:3],rma=[value[3]*(1-w),0,.7],weights=[glaze,haze,w])


def compare(out):
    measurements=json.loads((out/"measurements.json").read_bytes())
    points=measurements["points"]
    checks={}
    def error(a,b):
        return max(abs(x-y) for x,y in zip(a,b,strict=True))
    maxima={}
    for key,case in measurements["readings"].items():
        rows=checks[key]=[]
        peak=maxima[key]={}
        for i,(x,y) in enumerate(points):
            if key=="ten":
                expected,raw=bench(x,y)
            else:
                expected=other(key,x,y)
            actual={k:case[k][i] for k in expected}
            errors={k:error(actual[k],expected[k]) for k in expected}
            if key=="ten":
                errors["decoded"]=max(error(case["decoded"][k][i],v) for k,v in raw.items())
            for k,err in errors.items():
                limit=(2e-7 if k=="decoded" else 0.0005) if key=="ten" else 2e-6
                assert err<limit,(key,k,x,y,err,actual,expected)
                peak[k]=max(err,peak.get(k,0))
            rows.append(dict(x=x,y=y,actual=actual,expected=expected,max_abs=errors))
    r=measurements["readings"]
    assert len(maxima)==9 and len(points)==10
    for k in ("color","rma"):
        assert all(r["hybrid"][k]!=r[v][k] for v in ("reorder","noHaze","noGlaze"))
    assert r["hybrid"]["color"]==r["noPolish"]["color"]
    assert r["hybrid"]["rma"]!=r["noPolish"]["rma"]
    assert all(v[1:]==u[1:] for v,u in zip(r["hybrid"]["rma"],r["noPolish"]["rma"],strict=True))
    t1={}
    for key, expected in dict(minimal=.34,zeroS=.34,halfS=.245,fullS=.15,quarterW=.2925).items():
        actual=measurements["t1"][key]
        assert max(abs(v-expected) for v in actual)<2e-6
        t1[key]=dict(expected=expected,actual=actual)
    write_json(out/"comparisons.json",dict(maxima=maxima,rows=checks,t1=t1))
    print(json.dumps(maxima,indent=2))
