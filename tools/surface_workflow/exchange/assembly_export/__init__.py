"""Atomic multi-target standard maps, with the original white file as geometry."""
from contextlib import ExitStack
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re
import time
import uuid

from ..cli import worker
from ..common import HOST, check, encode, local, native, read, required_sha, save, sha, spec

HERE = Path(__file__).resolve().parent
CORE = HERE.parent/"target/release/surface-exchange.exe"
SCHEMA = "surface.assembly.v1"
SHEEN = {"sheen_weight": "Sheen Weight", "sheen_roughness": "Sheen Roughness",
         "sheen_tint": "Sheen Tint"}
ROLES = ("base_color","roughness","metallic","normal","ao","coat_weight","coat_roughness","ior",*SHEEN,"height")


def _request(p, files):
    # The managed Windows transaction still requires its original handles.
    from ...transfer.frozen import local as absolute
    check(type(p) is dict and set(p)=={"file","white","white_sha256","expected_sha256","targets","resolution"},
          "EXPECTED_ASSEMBLY_REQUEST")
    check(type(p["resolution"]) is int and 64<=p["resolution"]<=2048, "BAD_RESOLUTION")
    targets = p["targets"]
    check(type(targets) is list and 1<=len(targets)<=64, "EXPECTED_1_TO_64_TARGETS")
    pairs = set()
    for t in targets:
        check(type(t) is dict and set(t) in ({"object","uv","slot"}, {"object","uv","slot","height_mode"}) and type(t["slot"]) is int
              and 0<=t["slot"]<32767, "INVALID_SLOT_OR_FIELDS")
        check(t.get("height_mode","flatten") in ("flatten","separate"), "INVALID_HEIGHT_MODE")
        for name in (t["object"],t["uv"]):
            check(type(name) is str and name.strip() and len(name.encode("utf8"))<=255
                  and not re.search(r"[\\/:<>\x00-\x1f]", name), "INVALID_NAME")
        pair = (t["object"],t["slot"])
        check(pair not in pairs, "DUPLICATE_SLOT")
        pairs.add(pair)
    for name,key in (("white","white_sha256"),("file","expected_sha256")):
        check(type(p[name]) is str, "ABSOLUTE_BLEND_REQUIRED")
        src = absolute(p[name],".blend")
        check(src.is_file() and src.stat().st_nlink==1, "DIRECT_BLEND_REQUIRED")
        files.pin(src,required_sha(p[key]))
    check(p["white_sha256"]!=p["expected_sha256"], "DISTINCT_WHITE_REQUIRED")


def _codec(key):
    # Reuse the independently round-tripped RGB16/sRGB and linear Y16 codecs.
    check(key in ROLES, "BAD_CODEC_ROLE")
    if key == "sheen_tint":
        return "base_color"
    return key if key in ROLES[:5] else "roughness"


def _pack(path, raw, key, n, record, core):
    check(raw.stat().st_size==16*n*n and sha(raw)==record["sha256"], "PASS_CHANGED "+key)
    stats = native(core,"pack",_codec(key),n,raw,path)
    check(sha(raw)==record["sha256"] and sha(path)==stats["sha256"], "PACK_CHANGED "+key)
    return stats


def _verify(root, manifest, stats, files, core):
    for target in manifest["targets"]:
        for key,desc in target["maps"].items():
            path = local(root,desc["path"])
            info = stats[path.name]
            check(path.stat().st_nlink==1 and path.stat().st_size==info["bytes"]<=32*1024*1024,
                  "UNSAFE_MAP "+path.name)
            files.pin(path,required_sha(desc["sha256"]))
            check(native(core,"verify",_codec(key),desc.get("resolution",target["resolution"]),path,
                         info["scanline_sha256"]) is True, "SCANLINE_MISMATCH "+key)
    check({f.name for f in root.iterdir()}==set(stats) and len({s.lower() for s in stats})==len(stats),
          "UNEXPECTED_FILES")


def _execute(run, p, blender, timeout, core, files, outputs):
    from ...transfer.frozen import Frozen, local as absolute
    request_sha = files.pin(run/"request.json",sha256(encode(p)).hexdigest())
    binary = absolute(blender,".exe")
    core = absolute(core if core is not None else CORE,".exe")
    implementation = dict(core=str(core), core_sha256=files.pin(core), blender=str(binary),
                          blender_sha256=files.pin(binary), package=str(HERE),
                          source={s.name:files.pin(s) for s in sorted(HERE.glob("*.py"))})
    deadline = time.monotonic()+timeout

    def remaining():
        left = deadline-time.monotonic()
        check(left>0, "ASSEMBLY_TIMEOUT")
        return left

    def launch(role, **kwargs):
        job = dict(role=role,params=p,core=str(core),**kwargs)
        output = worker(binary,run/role,str(HERE/"worker.py"),job,remaining())
        files.pin(run/role/"job.json",sha256(encode(job)).hexdigest())
        files.pin(run/role/"result.json",sha256(encode(output)).hexdigest())
        check(Path(output["worker"])==HERE/"worker.py" and output["host"]==HOST
              and output["request_sha256"]==request_sha, "WORKER_MISMATCH")
        return output

    white = launch("white")
    for i,record in enumerate(white["frames"]):
        for kind,evidence in record.items():
            files.pin(run/"white"/f"t{i:03}_{kind}.f32",evidence["tangent_sha256"])
    ref = run/"white"/"result.json"
    white_sha = files.pin(ref)
    check(read(ref,white_sha)==white, "WHITE_WITNESS_CHANGED")
    author = launch("author",white_result=white_sha)
    check(author["inventory"]==white["inventory"] and author["source_sha256"]==p["expected_sha256"]
          and white["source_sha256"]==p["white_sha256"], "INVENTORY_MISMATCH")
    chosen = {(t["object"],t["slot"]) for t in p["targets"]}
    used = white["inventory"]["used"]
    skipped = [r for r in used if (r["object"],r["slot"]) not in chosen]
    coverage = dict(scope="partial" if skipped else "all_mesh_faces", selected=len(chosen),
                    assigned_slots=len(used), unselected=skipped)
    n = p["resolution"]
    stage = run/".staging"
    stage.mkdir()
    manifest = dict(schema=SCHEMA,host=HOST,white_sha256=p["white_sha256"],
                    author_sha256=p["expected_sha256"],targets=[])
    stats = {}
    for i,(target,material) in enumerate(zip(p["targets"],author["materials"],strict=True)):
        channels = material["channels"]
        check(set(ROLES[:3])<=set(channels)<=set(ROLES) and len(channels)==len(set(channels))
              and set(channels)==set(material["passes"]) and material["covered"]>0,"BAD_PASS_SET")
        sources = set(material.get("sheen_inputs", {}))
        check(sources == set(SHEEN).intersection(channels) and (not sources or sources == set(SHEEN)),
              "INCOMPLETE_SHEEN")
        bump = material.get("bump", {})
        separate = target.get("height_mode") == "separate"
        check(("height" in channels) == separate and set(bump) == ({"height","normal"} if separate else set()),
              "BUMP_CHANNELS")
        maps = {}
        for key in channels:
            remaining()
            raw = local(run/"author"/f"t{i:03}",key+".f32")
            name = f"t{i:03}_{key}.png"
            rec = material["passes"][key]
            if key in SHEEN:
                check(rec["socket"] == SHEEN[key] and rec["pass_type"] == "EMIT", "SHEEN_PASS " + key)
            with ExitStack() as held:
                Frozen(held).pin(raw,rec["sha256"])
                attrs = bump.get(key, {})
                if attrs:
                    check(rec["pass_type"] == "DIRECT_BUMP_INPUT", "BUMP_PASS " + key)
                packed = _pack(stage/name,raw,key,attrs.get("resolution",n),rec,core)
            stats[name] = dict(**packed,role=key,space=spec(key)["space"],bits=16)
            maps[key] = dict(path=name,sha256=packed["sha256"],**attrs)
        manifest["targets"].append(dict(object=target["object"],slot=target["slot"],uv=target["uv"],resolution=n,maps=maps))
    _verify(stage,manifest,stats,outputs,core)
    # No manifest until even the last independent decode has passed.
    path = stage/"manifest.json"
    save(path,manifest)
    digest = outputs.pin(path)
    check(read(path,digest)==manifest, "MANIFEST_CHANGED")
    dest = run/"package"
    result = dict(manifest=str(dest/path.name),manifest_sha256=digest,coverage=coverage,
                  independent_reopen=dict(white=white["pid"],author=author["pid"],host=HOST),
                  diagnostics=str(run/"diagnostics.json"),local_only=True,
                  warnings=sorted({w for row in author["materials"] for w in row["warnings"]}))
    save(run/"diagnostics.json",dict(implementation=implementation,stats=stats,request_sha256=request_sha,
         white_result=white_sha,author_result=sha(run/"author"/"result.json"),coverage=coverage))
    remaining()
    return result


def execute(params, *, blender, jobs_dir, timeout=600, core=None):
    """Return committed manifest and digest. Failure raises and leaves only private diagnostics."""
    from ...transfer.frozen import Frozen
    start = time.monotonic()
    check(Path(jobs_dir).is_absolute(), "ABSOLUTE_JOBS_DIR_REQUIRED")
    check(type(timeout) in (float,int) and 0<timeout<float("inf"), "BAD_TIMEOUT")
    run = Path(jobs_dir).resolve()/"assembly_export"/uuid.uuid4().hex
    run.mkdir(parents=True)
    try:
        with ExitStack() as held:
            p = deepcopy(params)
            _request(p,files:=Frozen(held))
            save(run/"request.json",p)
            # Windows denies directory rename while a deny-delete child is open.
            # Keep sources pinned; release output handles only for the final rename.
            with ExitStack() as staging:
                result = _execute(run,p,blender,timeout,core,files,Frozen(staging))
                result["wall_s"] = round(time.monotonic()-start,4)
                save(run/"ready.json",result)
            (run/".staging").rename(run/"package")
            return result
    except Exception as exc:
        save(run/"failed.json",dict(error=str(exc),wall_s=round(time.monotonic()-start,4)))
        raise ValueError(f"{exc} [{run}]") from exc
