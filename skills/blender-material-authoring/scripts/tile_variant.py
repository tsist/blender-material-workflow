"""Build a Surface maps request from a complete tile or panel export.

Run from the project root. The source .blend, studio and author's project are
neither needed nor read. This utility never builds, approves or publishes an asset.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from surface_workflow.jobs import Failure, require, sha
from surface_workflow.tiling.contract import validate, validate_maps
if sys.platform == "linux":
    from surface_workflow.tiling.posix_variant import local, VariantInputs, publish_request
else:
    from surface_workflow.transfer.frozen import Frozen, local


def variant(manifest, expected, profile, name=None):
    path=local(manifest,".json")
    with ExitStack() as held:
        files=VariantInputs(held,path) if sys.platform == "linux" else Frozen(held)
        spec=files.json(path,expected)
        schema=spec.get("schema")
        if schema=="surface.finish.maps.v1":
            # Scalar edits are already baked into these PNGs. Do not multiply twice.
            require(spec.get("normal")=="+Y" and isinstance(spec.get("gains"),dict)
                    and isinstance(spec.get("changed"),list) and "accepted" not in spec,
                    "expected a complete non-attesting Surface panel export")
        else:
            require(schema=="surface.tile.package.v1" and spec.get("accepted") is False,
                    "need a full tile package or panel export, not a partial edit")
        req=spec["recipe"]
        require(req.get("mode")=="maps" and profile in {"saved","uv","flat"},"invalid profile or source")
        req=validate(req)
        require("split_sigma_px" not in req.get("relief",{}),"materialized split maps required")
        for k,entry in req["maps"].items():
            require(entry["path"]==k+".png","map must be a canonical sibling")
            entry["path"]=str(path.parent/(k+".png"))
        if sys.platform == "linux":
            files.maps(req["maps"],req["resolution"],req.get("micro"))
        else:
            validate_maps(req["maps"],req["resolution"],files,req.get("micro"))
        if name is not None:
            req["name"]=name
        if profile in {"uv","flat"}:
            for field in ("mapping","end_projection","tangent"):
                req.pop(field,None)
            if "relief" in req:
                req["relief"]["units_per_metre"]=1.
        if profile=="flat" and "relief" in req:
            if "coat_normal" in req["maps"]:
                require("coat_normal_full" in req["maps"],
                        "verify coating basis and supply coat_normal_full before flat conversion")
                req["maps"]["coat_normal"] = req["maps"].pop("coat_normal_full")
            del req["relief"],req["maps"]["detail_normal"],req["maps"]["displacement"]
            if "micro" in req:
                del req["micro"], req["maps"]["microheight"]
        return validate(req)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--expected-sha256",required=True)
    parser.add_argument("--profile",choices=("saved","uv","flat"),default="saved")
    parser.add_argument("--name")
    parser.add_argument("--maps-only", action="store_true",
                        help="Prepare ordinary active-UV maps for surface-local maps-new; no preview or proof")
    parser.add_argument("--preview",type=int)
    parser.add_argument("--proof",action="store_true")
    parser.add_argument("--both",action="store_true")
    parser.add_argument("--samples",type=int)
    parser.add_argument("--rig",choices=("neutral","strip","amber","glaze"))
    parser.add_argument("--filter-width",type=float,
                        help="studio pixel filter width in pixels (0.5 to 2, default 1.15)")
    parser.add_argument("--eevee-filter-width",type=float,
                        help="override the pixel filter only for EEVEE proofs (requires --both)")
    parser.add_argument("--eevee-shadow-pool-mb",type=int,
                        help="EEVEE studio shadow pool in MiB (requires --both)")
    parser.add_argument("--smooth-level",type=int,choices=range(5),
                        help="ordinary subdivision for a non-displaced preview, 0 disables it")
    a=parser.parse_args()
    try:
        dst=local(a.out,".json")
        require(not dst.exists() and dst.parent.is_dir(), "new output file in existing directory required")
        req=variant(a.manifest,a.expected_sha256,a.profile,a.name)
        if a.maps_only:
            require(not (a.proof or a.both or any(v is not None for v in
                    (a.preview,a.samples,a.rig,a.smooth_level,a.filter_width,
                     a.eevee_filter_width,a.eevee_shadow_pool_mb))),
                    "--maps-only does not render; omit studio and preview options")
            require(not set(req) & {"relief","micro","end_projection","tangent","mapping"},
                    "maps-new needs ordinary active-UV maps; use an explicit uv/flat profile if appropriate")
            # A saved preview rig is not part of an ordinary UV material. Never
            # drop a projection, relief or tangent basis just to satisfy a client.
            req.pop("studio",None)
            req.update(preview=0,engines=["CYCLES"])
            w,h=(req["resolution"],)*2 if type(req["resolution"]) is int else req["resolution"]
            require(max(w,h)<=4096 and w*h*len(req["maps"])<=20*1024**2,
                    "exceeds maps-new texture budget")
        else:
            req.update(preview=512 if a.preview is None else a.preview,
                       engines=["CYCLES","BLENDER_EEVEE"] if a.both else ["CYCLES"],
                       studio=dict(device="AUTO",proof=a.proof,samples=24 if a.samples is None else a.samples,
                                   rig="neutral" if a.rig is None else a.rig))
            if a.smooth_level is not None:
                req["studio"]["subdivision"]=a.smooth_level
            if a.eevee_filter_width is not None or a.eevee_shadow_pool_mb is not None:
                require(a.both,"EEVEE proof options require --both")
            for key in ("filter_width","eevee_filter_width","eevee_shadow_pool_mb"):
                value=getattr(a,key)
                if value is not None:
                    req["studio"][key]=value
        validate(req)
        if sys.platform == "linux":
            digest = publish_request(dst, req)
        else:
            with dst.open("x",encoding="utf-8") as f:
                json.dump(req,f,indent=2,ensure_ascii=False,allow_nan=False)
            digest = sha(dst)
        print(json.dumps(dict(request=str(dst),sha256=digest,profile=a.profile),ensure_ascii=False))
    except (Failure,KeyError,TypeError,ValueError,OSError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()
