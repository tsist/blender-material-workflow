"""Production entry. Separate factory processes see the packed asset or PNGs, never both."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copyfile
import uuid

from ..jobs import Runtime, require, write, sha, digest
from ..transfer.frozen import Frozen, local, check_hash
from .contract import validate, validate_maps, number


def full_recipe(spec):
    schema=spec.get("schema")
    require(schema in ("surface.tile.package.v1","surface.finish.maps.v1"),
            "expected a complete tile package or a full export; a delta cannot be received")
    if schema=="surface.tile.package.v1":
        require(spec.get("colorspace")=="base_color sRGB, data Non-Color" and
                str(spec.get("sampling","")).split("; ")[:3]==["active UV","REPEAT both axes","normal tangent +Y"],
                "unexpected sampling, color space or normal orientation")
    else:
        require(spec.get("normal")=="+Y" and spec.get("colorspace")=="base_color sRGB; data Non-Color",
                "unexpected color space or normal orientation")
    return spec["recipe"]


def execute(params, *, blender, jobs_dir, timeout):
    rt=Runtime(blender,jobs_dir,timeout)
    p=params
    require(p.get("schema")=="surface.finish.v1" and set(p)<=
            {"schema","manifest","expected_sha256","name","labels","edit","preview","studio","engines","quick","asset"},
            "invalid finish request", "INVALID_REQUEST")
    root=rt.root/"finishes"/uuid.uuid4().hex
    require(root.resolve()==root,"indirect output")
    root.mkdir(parents=True)
    with ExitStack() as stack:
        files=Frozen(stack)
        src=local(p["manifest"],".json")
        spec=files.json(src,check_hash(p["expected_sha256"]))
        r=full_recipe(spec)
        require(r.get("mode")=="maps" and not set(r)&{"tangent","mapping","end_projection"},
                "expected active UV maps only")
        r['name']=p.get('name',r['name'])
        for k,v in r['maps'].items():
            require(v['path']==k+'.png',"noncanonical map name")
            v['path']=str(src.parent/(k+'.png'))
        fields={k:p[k] for k in ('preview','studio','engines') if k in p}
        q=validate(dict(r,**fields))
        require(q['preview'] and q.get('studio',{}).get('proof') is True,"finish needs proof views")
        validate_maps(q['maps'],q['resolution'],files,q.get('micro'))
        r=dict(r,maps={k:dict(path=k+'.png',sha256=v['sha256']) for k,v in q['maps'].items()})
        labels=p.get('labels',{})
        edit=p['edit']
        require(isinstance(labels,dict) and set(labels)<=set(r['maps']) and all(
            type(v)==str and v.isprintable() and len(v.encode())<48 for v in labels.values()),"invalid labels")
        require(isinstance(edit,dict) and len(edit)==1 and set(edit)<=set(r['maps']) and
                all(number(v,0,8) and abs(v-1)>.01 for v in edit.values()),"need one nontrivial edit")
        quick=p.get("quick",False)
        require(type(quick)==bool,"invalid quick")
        opts=dict(recipe=r,studio=q["studio"],size=q["preview"],engines=q["engines"],quick=quick,edit=edit)
        pkg=root/'package'
        pkg.mkdir()
        asset=p.get("asset")
        if asset is not None:
            require(type(asset)==dict and set(asset)=={"asset_id","catalog_id"} and
                    all(type(v)==str and str(uuid.UUID(v))==v and uuid.UUID(v).int for v in asset.values()),
                    "expected asset and catalog UUIDs")
        build=rt.host("finish-build",src,p['expected_sha256'],folder=str(pkg),labels=labels,asset=asset,**opts)
        library=pkg/'material.blend'
        files.pin(library,check_hash(build['sha256']))
        for k,row in r['maps'].items():
            require(sha(pkg/'textures'/row['path'])==row['sha256'],"default export differs "+k)
        with TemporaryDirectory(dir=root) as iso:
            single=Path(iso)/"material.blend"
            copyfile(library,single)
            cold=rt.host('finish-reopen',single,build['sha256'],folder=str(root/'native'),**opts)
        maps=pkg/'textures'/'manifest.json'
        exported=files.json(maps,check_hash(build['manifest_sha256']))
        require(exported['recipe']==r,"unexpected export state")
        # Rebuild gets only maps and public parameters. No source library or preview geometry.
        rebuilt=rt.host("finish-rebuild",maps,build['manifest_sha256'],folder=str(root/'maps'),
                        compare=cold['views'],**opts)
        receipt=dict(schema="surface.finish.receipt.v1",source=digest(p),job=str(root),library=str(library),
                     build=build,cold=cold,rebuild=rebuilt,timings=rt.timings,accepted=False,quick=quick)
        write(root/'receipt.json',receipt)
        return receipt
