"""Synchronous Surface domain. A branch head points to one reviewed immutable candidate."""
from pathlib import Path
import re
import subprocess
import uuid

from .jobs import compose_scope, core_path, HERE, Runtime, Failure, digest, lock, read, require, sha, write

VIEW_FILES = {"front.png", "left.png", "right.png", "roughness.png", "weight.png"}


def view_files(plan):
    # The legacy Windows receipt keeps its original names. On Linux, never
    # label a base-color fallback as evidence for a nonexistent cover layer.
    if compose_scope() and len(plan["request"]["edit"]["layers"]["recipe"]["layers"]) == 1:
        return (VIEW_FILES - {"weight.png"}) | {"base_color.png"}
    return VIEW_FILES


def engine():
    sources = sorted(p for folder in ("", "host", "grip", "layers", "studio", "lineage")
                     for p in (HERE/folder).glob("*.py"))
    sources.extend([HERE/"portable"/name for name in ("__init__.py", "guard.py")])
    return digest(dict(core=sha(core_path()), blender="5.3.0 02f0899d78e3",
                       adapter={str(p.relative_to(HERE)):sha(p) for p in sources}))


def baseline(rt, request):
    path = rt.root / "heads" / ("branch-" + request["branch"] + ".json")
    head = read(path) if path.exists() else None
    require(request["generation"] == (head["generation"] if head else 0), "stale generation", "CONFLICT")
    if head:
        require(head["sha256"] == request["expected_sha256"] and
                Path(head["candidate"]) == Path(request["source"]), "wrong branch source", "CONFLICT")
    require(sha(request["source"]) == request["expected_sha256"], "source changed", "CONFLICT")
    return path


def prepare(rt, request):
    edit = request.get("edit")
    require(isinstance(edit, dict), "edit required", "INVALID_REQUEST")
    spec = None
    if edit.get("op") == "build":
        path = edit.get("intake")
        require(isinstance(path, str) and re.match(r"^[A-Za-z]:[\\/]", path) and
                Path(path).suffix.lower() == ".json", "absolute intake JSON required")
        spec = read(path)
    native = rt.native("prepare", request=request, intake=spec)
    if request["schema"] == "surface.request.v2" and edit["op"] == "compose":
        from .layers._graph import image_filters
        spec = edit["layers"]["recipe"]
        images = spec.get("images", [])
        paths = edit["layers"]["paths"]
        require(len(images) == len(paths) <= 128, "unexpected input set")
        for row in images:
            path = Path(paths[row["id"]])
            require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 67108864
                    and sha(path) == row["sha256"], "input image changed", "CONFLICT")
        image_filters(spec)
    return dict(schema=request["schema"].replace(".request.", ".plan."), request=request,
                engine=engine(), **native)


def freeze(rt, base):
    r = base["request"]
    baseline(rt, r)
    decoded = rt.native("freeze", binding=base["binding"])
    observation = rt.host("plan", r["source"], r["expected_sha256"], plan=base)
    result = dict(**base, decoded=decoded, observation=observation)
    if r["edit"]["op"] == "patch_mask":
        image = rt.root / "processes" / rt.timings[-1]["process"] / "original.png"
        expected = observation["target"]["surface"]["images"]["gM"]["sha256"]
        result["expected_mask"] = rt.native("mask", file=dict(path=str(image), sha256=expected),
                                            points=r["edit"]["points"])
    return result


def preview(rt, request):
    plan = freeze(rt, prepare(rt, request))
    file = rt.root / "plans" / (uuid.uuid4().hex + ".json")
    key = write(file, plan)
    binding = plan["binding"]
    return dict(plan=str(file), plan_sha256=key, intent=plan["id"], observation=plan["observation"],
                images=len(binding["files"]) if binding else len(plan["observation"].get("files", {})),
                unbound=binding["spec"]["unbound"] if binding else plan["observation"].get("unbound", []))


class Ledger:
    def __init__(self, rt, rid):
        require(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", rid), "invalid request id", "INVALID_REQUEST")
        self.rt = rt
        self.rid = rid
        self.dir = rt.root / "requests" / ("id-" + rid)
        self.file = self.dir / "state.json"
        self.guard = self.dir / "owner.lock"
        self.state = {}

    def load(self, expected=None):
        self.state = read(self.file, expected)
        require(self.state["request_id"] == self.rid, "wrong request")
        return self.state

    def update(self, **changes):
        state = dict(self.state, **changes, sequence=self.state.get("sequence", 0)+1)
        write(self.file, state, replace=bool(self.state))
        self.state = state

    def result(self):
        state = self.state
        data = dict(state, state_sha256=digest(state))
        data.pop("base", None)
        if state.get("receipt_sha256"):
            data["receipt"] = read(self.dir / state["receipt_file"], state["receipt_sha256"])
            data["receipt_path"] = str(self.dir / state["receipt_file"])
        return data

    def lookup(self):
        self.load()
        return self.result()

    def run(self, p):
        frozen = read(p["plan"], p["expected_sha256"]) if "plan" in p else None
        if frozen is not None:
            require("request" in frozen, "invalid plan")
        request = frozen["request"] if frozen is not None else read(p["request"])
        base = prepare(self.rt, request)
        if frozen is not None:
            require(Path(p["plan"]).resolve().parent == self.rt.root / "plans"
                    and all(frozen.get(k)==v for k,v in base.items()), "plan input changed", "CONFLICT")
        if self.file.exists():
            return self.replay(base, p)
        with lock(self.guard):
            if self.file.exists():
                return self.replay(base, p)
            baseline(self.rt, request)
            self.update(request_id=self.rid, intent=base["id"], input_sha256=digest(base), base=base,
                        branch=request["branch"], generation=request["generation"], phase="planning",
                        supplied_plan=p.get("expected_sha256"))
            return self.attempt(base, frozen)

    def replay(self, base, p):
        s = self.load()
        require(s["intent"] == base["id"] and s["input_sha256"] == digest(base)
                and s["supplied_plan"] == p.get("expected_sha256"), "request id conflict", "CONFLICT")
        return dict(self.result(), replay=True)

    def attempt(self, base, frozen=None):
        rt = self.rt
        try:
            # Reproduce frozen input observations, never trust an edited plan or cached decode.
            plan = freeze(rt, base)
            require(frozen is None or digest(frozen)==digest(plan), "frozen plan changed", "CONFLICT")
            require(plan["engine"] == engine(), "implementation changed")
            baseline(rt, plan["request"])
            job_id = uuid.uuid4().hex
            folder = self.dir / job_id
            plan_hash = write(folder / "plan.json", plan)
            if self.state["supplied_plan"]:
                require(plan_hash == self.state["supplied_plan"], "noncanonical or changed plan")
            permit = dict(request_id=self.rid, job_id=job_id, intent=base["id"],
                          branch=self.state["branch"], generation=self.state["generation"],
                          plan_sha256=plan_hash, instance_id=uuid.uuid4().hex)
            write(folder / "permit.json", permit)
            self.update(phase="registered", job_id=job_id, permit=permit, error=None)
            r = plan["request"]
            rt.host("write", r["source"], r["expected_sha256"], plan=plan, permit=permit, attempt=str(folder))
            self.update(phase="written")
            return self.verify_locked()
        except Exception as exc:
            self.update(phase="failed", error=str(exc))
            raise

    def verified_inputs(self):
        s = self.state
        require(s.get("job_id"), "no registered writer")
        folder = self.dir / s["job_id"]
        permit = s["permit"]
        plan = read(folder / "plan.json", permit["plan_sha256"])
        written = read(folder / "written.json")
        require(written["permit"] == permit == read(folder / "permit.json") and
                plan["id"] == s["intent"] and plan["engine"] == engine(), "mismatched write or engine")
        candidate = folder / "candidate.blend"
        require(sha(candidate) == written["candidate_sha256"], "candidate changed", "CONFLICT")
        return plan, written, candidate

    def verify_locked(self):
        plan, written, candidate = self.verified_inputs()
        actual = self.rt.host("verify", candidate, written["candidate_sha256"], plan=plan)
        report = self.rt.native("compare", plan=plan, after=actual, written=written["observation"],
                                instance_id=self.state["permit"]["instance_id"])
        require(sha(candidate) == written["candidate_sha256"], "candidate changed during verification")
        receipt = dict(permit=self.state["permit"], candidate=str(candidate), report=report,
                       candidate_sha256=written["candidate_sha256"], written_sha256=digest(written),
                       scope="native graph, assigned mesh, packed data, isolated cold read")
        if self.state.get("receipt_sha256"):
            require(self.result()["receipt"] == receipt, "prior verification differs")
        else:
            name = "receipt-" + uuid.uuid4().hex + ".json"
            value = write(self.dir / name, receipt)
            self.update(phase="verified", receipt_file=name, receipt_sha256=value, error=None)
        return self.result()

    def verify(self):
        with lock(self.guard):
            self.load()
            require(self.state["phase"] in ("verified","accepted"), "use recover for interrupted jobs")
            return self.verify_locked()

    def observe(self):
        with lock(self.guard):
            s = self.load()
            require(s["phase"] in ("verified","accepted"), "verify before observation")
            plan, written, candidate = self.verified_inputs()
            receipt = self.result()["receipt"]
            require(receipt["written_sha256"] == digest(written), "write receipt changed")
            folder = self.dir / ("view-" + uuid.uuid4().hex)
            folder.mkdir()
            view = self.rt.host("observe", candidate, written["candidate_sha256"],
                                plan=plan, directory=str(folder))
            require(sha(candidate) == written["candidate_sha256"], "candidate changed during observation")
            images = []
            require(len(view["images"]) == len(view_files(plan))
                    and {item["file"] for item in view["images"]} == view_files(plan),
                    "incomplete observation set")
            for item in view["images"]:
                path = folder / item["file"]
                require(path.parent == folder and path.suffix == ".png", "invalid rendered file")
                images.append(dict(path=str(path), sha256=sha(path), view=item["view"]))
            sizes = self.rt.native("evidence", images=images)
            meta = dict(receipt_sha256=s["receipt_sha256"], candidate_sha256=written["candidate_sha256"],
                        scope=view["scope"], images=images, sizes=sizes)
            key = write(folder / "view.json", meta)
            self.update(observations={**s.get("observations", {}), folder.name:key})
            return dict(**meta, observation=folder.name, observation_sha256=key,
                        review=dict(observation=folder.name, observation_sha256=key,
                                    receipt_sha256=s["receipt_sha256"], decision="pending", notes=""))

    def recover(self, expected, action):
        with lock(self.guard):
            s = self.load(expected)
            require(s["phase"] in ("planning","registered","written","failed"), "not interrupted", "CONFLICT")
            base = s["base"]
            require(digest(base)==s["input_sha256"], "intent changed")
            baseline(self.rt, base["request"])
            if s.get("job_id"):
                folder = self.dir / s["job_id"]
                with lock(folder / "worker.lock"):
                    if action == "verify":
                        return self.verify_locked()
                    require(not (folder / "written.json").exists(), "completed write, recover verify")
                    # Revoke a delayed worker before allowing another attempt.
                    permit = folder / "permit.json"
                    if permit.exists():
                        permit.rename(folder / "revoked.json")
            require(action == "retry", "no write to verify")
            require(prepare(self.rt, base["request"]) == base, "inputs changed", "CONFLICT")
            self.update(phase="planning", job_id=None, permit=None, error=None)
            return self.attempt(base)

    def cancel(self, expected):
        # Retain evidence, but close the verified candidate before it can be accepted.
        with lock(self.guard):
            s = self.load()
            require(s["phase"] in ("verified", "canceled") and expected == s["receipt_sha256"],
                    "cancel requires a verified and unaccepted candidate receipt", "CONFLICT")
            plan, written, candidate = self.verified_inputs()
            receipt = self.result()["receipt"]
            require(receipt["permit"] == s["permit"] and receipt["written_sha256"] == digest(written)
                    and receipt["candidate"] == str(candidate)
                    and receipt["candidate_sha256"] == written["candidate_sha256"],
                    "receipt mismatch", "CONFLICT")
            path = self.rt.root / "heads" / ("branch-" + s["branch"] + ".json")
            with lock(path.with_suffix(".lock")):
                # Accept can have published the head before updating this request state.
                history = path.parent / "history" / path.stem / (str(s["generation"] + 1) + ".json")
                for record in (path, history):
                    require(not record.exists() or read(record)["request_id"] != self.rid,
                            "candidate is already committed", "CONFLICT")
                if s["phase"] != "canceled":
                    self.update(phase="canceled")
            return self.result()

    def accept(self, expected, review_path):
        with lock(self.guard):
            s = self.load()
            require(s["phase"] in ("verified", "accepted") and expected == s["receipt_sha256"],
                    "verified receipt required", "CONFLICT")
            receipt = self.result()["receipt"]
            plan, written, candidate = self.verified_inputs()
            require(receipt["permit"] == s["permit"] and receipt["written_sha256"] == digest(written)
                    and receipt["candidate"] == str(candidate)
                    and receipt["candidate_sha256"] == written["candidate_sha256"], "receipt mismatch")
            review = read(review_path)
            require(review.get("decision") == "accept" and review.get("receipt_sha256") == expected
                    and isinstance(review.get("notes"), str) and review["notes"].strip()
                    and re.fullmatch("view-[a-f0-9]{32}", review.get("observation", ""))
                    and re.fullmatch("[a-f0-9]{64}", review.get("observation_sha256", "")),
                    "review not bound to observation and receipt")
            folder = self.dir / review["observation"]
            require(s.get("observations", {}).get(folder.name) == review["observation_sha256"],
                    "unregistered observation", "CONFLICT")
            view = read(folder / "view.json", review["observation_sha256"])
            require(view["candidate_sha256"] == receipt["candidate_sha256"]
                    and view["receipt_sha256"] == expected and len(view["images"]) == 5
                    and {Path(i["path"]) for i in view["images"]} == {folder/n for n in view_files(plan)}
                    and view["sizes"] == self.rt.native("evidence", images=view["images"]),
                    "wrong observation or image")
            head = dict(branch=s["branch"], generation=s["generation"]+1, request_id=self.rid,
                        candidate=str(candidate), sha256=receipt["candidate_sha256"],
                        receipt_sha256=expected, review_sha256=digest(review))
            if s["phase"] == "accepted":
                require(head == s["head"], "different review", "CONFLICT")
                return self.result()
            path = self.rt.root / "heads" / ("branch-" + s["branch"] + ".json")
            with lock(path.with_suffix(".lock")):
                prior = read(path) if path.exists() else None
                history = path.parent / "history" / path.stem
                committed = history / (str(head["generation"]) + ".json")
                # If interrupted between advancing the pointer and recording 'accepted',
                # preserve the original commit even after later generations advance.
                if prior != head and not (committed.exists() and read(committed)==head):
                    baseline(self.rt, plan["request"])
                    if prior:
                        previous = history / (str(prior["generation"]) + ".json")
                        if previous.exists():
                            require(read(previous) == prior, "inconsistent history")
                        else:
                            write(previous, prior)
                    write(self.dir / ("review-"+uuid.uuid4().hex+".json"), review)
                    write(path, head, replace=True)
                self.update(phase="accepted", head=head)
            return self.result()


def dispatch(rt, action, p):
    scope = compose_scope()
    if scope:
        require(rt.root == scope/"surface" and action in ("plan","run","lookup","verify","observe","accept","cancel"),
                "Linux entry supports one plain registered Compose job only", "UNSUPPORTED")
        if action == "plan" or action == "run":
            from .linux_compose import check_request, direct
            if action == "plan":
                request = read(direct(p["request"], ".json"))
                check_request(request,scope)
                return preview(rt, request)
            else:
                planfile = direct(p["plan"], ".json")
                require(planfile.parent == rt.root/"plans", "Expected registered Compose plan")
                check_request(read(planfile,p["expected_sha256"])["request"],scope)
        if action not in ("plan", "run"):
            # Operations on an existing request must never create a new request directory.
            registered = Ledger(rt, p["request_id"])
            require(registered.file.is_file(), "No registered Compose request", "NOT_FOUND")
            if action == "cancel":
                return registered.cancel(p["expected_sha256"])

    if action == "describe":
        return dict(native=rt.native("describe"), schema="surface.request.v1", sync=True,
                    layered=dict(schema="surface.request.v2", edits=["compose","revise","retouch"],
                                 scope="layers.prepare, optional FACE grip, explicit parameter revisions",
                                 retouch=dict(target="ordinary packed DATA slot", expected_record="author_sha256",
                                              expected_instance="instance_id", change=["strength","enabled","replace_image"])),
                    batch=dict(schema="surface.batch.v1", actions=["batch-plan","batch","batch-status","batch-recover"],
                               edits=["compose","retouch"], mixed_edits=False, targets=[1,64],
                               scope="plain empty slots or private packed DATA slots", accepts_review=False),
                    reuse=dict(schema="surface.reuse.v1", action="reuse", scope="ordinary packed layers into an empty slot",
                               uv="explicit existing layer", publish_allowed=False),
                    finish=dict(schema="surface.finish.v1", action="tile-finish", input="UV map package", accepted=False),
                    tiling=dict(schema="surface.tile.v1", action="tile-bake",
                                modes=["material", "projection", "maps", "verify"],
                                bake_resolution=[64,4096], map_max_axis=8192, map_max_texels=33554432,
                                options=["--rebuild-check", "--strict-inputs"],
                                relief=dict(split="height + normal + split_sigma_px 0.25..24, or displacement16 + detail_normal in maps",
                                            requires="full height and normal, zero and scale_m",
                                            methods=["DISPLACEMENT","BOTH"], subdivision=[1,6], units="object units per metre"),
                                optics=["coat_ior","coat_normal","coat_normal_strength","subsurface_radius","subsurface_scale"],
                                mapping=["mapping.scale","mapping.offset","end_projection","tangent: UV_MAP or RADIAL_Z"],
                                studio=dict(rigs=["neutral","strip","glaze","amber"], proof="renamed UV, poles, four-way junction, relief controls"),
                                evidence=["cold.triage", "cold.triage.joint_bands", "cold.triage.crops", "cold.thumbnail",
                                          "cold.uv_consumers", "cold.relief_check", "comparison"],
                                sampling="active UV / REPEAT / tangent +Y",
                                output="Material only, no objects. Seam diagnostics are not visual acceptance."),
                    strokes=dict(schema="surface.strokes.v1", action="strokes",
                                 operations=["paint","undo","verify"], scope="external 8/16 bit grayscale PNG"),
                    procedural=dict(schema="surface.procedural.v1", action="procedural",
                                    operations=["plan","run","inspect","verify"],
                                    uv="optional for pure procedural, pre-existing named UV for images or exchange"),
                    recipe=dict(schema="surface.recipe.v1", action="recipe", operations=["draft","save","list","check","apply"],
                                produces="batch-plan request or local recipe+material", publish_allowed=False),
                    revision=dict(schema="surface.revision.v1",action="revision-check",
                                  scope="same target, UV and map sets on the same original white",
                                  protect="same-size grayscale PNG, nonzero means locked"),
                    assembly=dict(schema="surface.assembly.v1", actions=["assembly-export","assembly-receive"],
                                  height_mode=["flatten","separate"],
                                  sheen=["sheen_weight","sheen_roughness","sheen_tint"],
                                  targets=[1,64], resolution=[64,2048], tile=1001, opaque=True,
                                  scope="pinned white, named UV per slot, explicit coverage, 16-bit PNG"),
                    inspection=dict(schema="surface.inspection.v1", action="inspection",
                                    operations=["capture","verify","record","verify-record","verify-delivery"],
                                    sources=["single","batch","reuse","procedural","pair"], accepts_review=False),
                    host="5.3.0 02f0899d78e3", edits=["build","clone","set_strength","patch_mask","adopt"],
                    scope="local single-tile PNG, private material, self-contained candidates only",
                    request_id="[a-z0-9][a-z0-9_-]{0,63}", review="receipt-bound PNG evidence")
    if action in ("tile-direction","tile-retrieve"):
        import uuid
        from contextlib import ExitStack
        from .transfer.frozen import Frozen, local, check_hash
        with ExitStack() as stack:
            files=Frozen(stack)
            q=files.json(local(p['request'],'.json'),check_hash(p['expected_sha256']))
            require(set(q)=={'source','expected_sha256'},'expected source and expected_sha256')
            source=local(q['source'],'.blend')
            stamp=files.pin(source,check_hash(q['expected_sha256']))
            folder=rt.root/'receivers'/uuid.uuid4().hex
            require(folder.resolve()==folder,'indirect path')
            folder.mkdir(parents=True)
            proof=rt.host(action,source,stamp,folder=str(folder))
            if action=="tile-retrieve":
                fresh=folder/'receiver.blend'
                check=rt.host('tile-check-receiver',fresh,files.pin(fresh,proof['sha256']),asset=proof['asset'])
                proof["cold"]=check
            return dict(job=str(folder),result=proof,timings=rt.timings)
    if action in ("tile-finish", "tile-bake", "assembly-export", "assembly-receive", "inspection", "recipe", "revision-check", "procedural", "strokes"):
        from contextlib import ExitStack
        from .transfer.frozen import Frozen, local
        if action == "tile-finish":
            from .tiling.finish import execute as run
        elif action == "tile-bake":
            from .tiling import execute as run
        elif action == "strokes":
            from .strokes import execute as run
        elif action == "procedural":
            from .procedural import execute as run
        elif action == "revision-check":
            from .exchange.revision import execute as run
        elif action == "recipe":
            from .recipes import execute as run
        elif action == "assembly-export":
            from .exchange.assembly_export import execute as run
        elif action == "assembly-receive":
            from .exchange.assembly_receive import execute as run
        else:
            from .inspection import execute as run
        with ExitStack() as held:
            request = Frozen(held).json(local(p["request"], ".json"), p["expected_sha256"])
            options = {}
            if action == "tile-bake":
                options = dict(rebuild_check=p.get("rebuild_check", False),
                               strict_inputs=p.get("strict_inputs", False))
            return run(request, blender=rt.blender, jobs_dir=str(rt.root.parent), timeout=rt.timeout, **options)
    if action == "inspect":
        source = Path(p["file"]).resolve()
        require(source.suffix.lower() == ".blend" and ("slot" not in p or "object" in p),
                "expected .blend, --slot requires --object")
        return rt.host("inspect", source, p["expected_sha256"], object=p.get("object"), slot=p.get("slot",0))
    if action == "plan":
        return preview(rt, read(p["request"]))
    ledger = Ledger(rt, p["request_id"])
    if action == "run":
        return ledger.run(p)
    if action == "lookup":
        return ledger.lookup()
    if action == "verify":
        return ledger.verify()
    if action == "observe":
        return ledger.observe()
    if action == "recover":
        return ledger.recover(p["expected_sha256"], p["action"])
    if action == "accept":
        return ledger.accept(p["expected_sha256"], p["review"])
    raise Failure("unknown operation", "INVALID_REQUEST")


def execute(action, params, *, blender, jobs_dir, timeout):
    rt = None
    result = dict(schema_version="1.0", cli_version="1.0.0", command="surface."+action,
                  job_id=None, ok=False, error=None, data=None, artifacts={})
    try:
        rt = Runtime(blender, jobs_dir, timeout)
        data = dispatch(rt, action, params)
        result.update(data=data, job_id=data.get("job_id"), ok=True)
    except Exception as exc:
        code = "WORKER_FAILED"
        if isinstance(exc, Failure):
            code = exc.code
        elif isinstance(exc, subprocess.TimeoutExpired):
            code = "TIMEOUT"
        elif isinstance(exc, FileNotFoundError):
            code = "NOT_FOUND"
        elif isinstance(exc, (ValueError, KeyError, TypeError)):
            code = "INVALID_REQUEST"
        elif isinstance(exc, OSError):
            code = "IO_ERROR"
        result["error"] = dict(code=code, message=str(exc))
    result["artifacts"]["timings"] = rt.timings if rt is not None else []
    return result
