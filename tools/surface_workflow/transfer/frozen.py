"""Read commitments for one local Windows transaction. All handles close with the caller."""
import os
from pathlib import Path
import re

from .. import api
from ..jobs import CORE, HERE, digest, read, require, sha
from ..rebind import REBIND, INHERITED_MATERIAL

HERE_T = Path(__file__).resolve().parent
MAPS = {"contact", "guard", "coverage", "baseline", "weight", "add", "erase"}


def check_hash(value):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value),
            "expected lowercase SHA-256", "INVALID_REQUEST")
    return value


def local(value, suffix):
    require(isinstance(value, (str, Path)) and re.match(r"^[a-zA-Z]:[\\/]", str(value))
            and ":" not in str(value)[2:], "local absolute path required", "INVALID_REQUEST")
    path = Path(value)
    require(path.suffix.lower() == suffix and path.resolve() == path and ".." not in path.parts,
            "need direct absolute " + suffix + " path", "INVALID_REQUEST")
    return path


class Frozen:
    """Deny writes and delete-sharing through state publication, including on replay."""
    def __init__(self, stack):
        self.stack = stack
        self.held = {}

    def pin(self, file, expected=None):
        # Pure validation helpers are importable by isolated Blender workers.
        # The actual write-denying transaction is still available only on Windows.
        require(os.name == "nt", "Windows file-sharing transaction required", "UNSUPPORTED")
        import _winapi
        path = Path(file)
        if path not in self.held:
            require(path.is_file() and path.resolve() == path, "missing or indirect file: " + str(path),
                    "CONFLICT")
            handle = _winapi.CreateFile(str(path), _winapi.GENERIC_READ, 1, 0,  # FILE_SHARE_READ
                                        _winapi.OPEN_EXISTING, 0, 0)
            self.stack.callback(_winapi.CloseHandle, handle)
            self.held[path] = sha(path)
        actual = self.held[path]
        if expected is not None:
            require(actual == check_hash(expected), "changed file: " + str(path), "CONFLICT")
        return actual

    def json(self, path, key):
        return read(path, self.pin(path, check_hash(key)))

    def implementation(self, blender):
        base = sorted(p for d in ("", "host", "grip", "layers", "studio", "lineage")
                      for p in (HERE / d).glob("*.py"))
        files = base + [HERE/"portable"/p for p in ("__init__.py", "guard.py")] + [
            HERE/"rebind"/p for p in ("__init__.py", "host.py")] + [
            HERE_T/p for p in ("__init__.py", "cli.py", "runtime.py", "worker.py", "frozen.py", "steps.py")]
        sources = {p.relative_to(HERE).as_posix():self.pin(p) for p in files}
        return dict(blender=str(blender), build="5.3.0 02f0899d78e3", blender_sha256=self.pin(blender),
                    rebind=str(REBIND), rebind_sha256=self.pin(REBIND),
                    core=str(CORE), core_sha256=self.pin(CORE), adapter=sources, surface=api.engine())

    def maps(self, snapshot_file, data):
        rows = data["grip"]["maps"]
        require({k for k,v in rows.items() if "path" in v} == MAPS, "incomplete source planes")
        for key in MAPS:
            row = rows[key]
            path = local(row["path"], ".png")
            require(path == snapshot_file.parent/"maps"/(key+".png"), "foreign plane")
            self.pin(path, check_hash(row["sha256"]))

    def bind(self, path, key, blender):
        request = self.json(path, key)
        require(set(request) == {"schema", "plan", "chart", "material"}
                and request["schema"] == "surface.transfer.v1", "invalid transfer schema", "INVALID_REQUEST")
        name = request["material"]
        require(isinstance(name, str) and name.strip() and len(name.encode("utf8")) <= 63
                and "\x00" not in name, "invalid restored material name", "INVALID_REQUEST")
        require(name != INHERITED_MATERIAL, "restored material name reserved for inheritance",
                "INVALID_REQUEST")
        def item(ref):
            require(set(ref) == {"path","sha256"}, "expected path and sha256", "INVALID_REQUEST")
            return self.json(local(ref["path"], ".json"), ref["sha256"])
        plan, chart = item(request["plan"]), item(request["chart"])
        require(set(plan) == {"snapshot","snapshot_sha256","target","engine_sha256",
                              "chart","chart_sha256"}, "invalid rebind plan")
        require(digest(chart) == digest(plan["chart"]) == plan["chart_sha256"],
                "chart does not match plan", "CONFLICT")
        snap = local(plan["snapshot"], ".json")
        donor = self.json(snap, plan["snapshot_sha256"])
        self.maps(snap, donor)
        source = donor["source"]
        receipt = source["receipt"]
        require(receipt["permit"]["instance_id"] == receipt["report"]["instance"] and
                receipt["report"]["independent_reopen"] is True, "invalid donor receipt")
        target = plan["target"]
        for side in (source, target):
            require(isinstance(side["object"], str) and side["object"].strip() and
                    type(side["slot"]) is int and side["slot"] >= 0, "invalid object or slot")
        require({"object","slot","source","sha256","geometry","fields","grip"} <= set(target)
                <= {"object","slot","source","sha256","geometry","fields","grip",
                    "orientation","active_uv","protected_polygons"}, "invalid target fields")
        old = local(receipt["candidate"], ".blend")
        new = local(target["source"], ".blend")
        self.pin(old, check_hash(receipt["candidate_sha256"]))
        self.pin(new, check_hash(target["sha256"]))
        require(not new.samefile(old), "donor and recipient must be distinct")
        engine = self.implementation(blender)
        require(engine["rebind_sha256"] == plan["engine_sha256"], "rebind engine changed", "CONFLICT")
        self.plan, self.donor, self.name = plan, donor, name
        self.binding = dict(request=str(path), request_sha256=key, plan=request["plan"],
            chart=request["chart"], chart_sha256=digest(chart), snapshot=str(snap),
            snapshot_sha256=plan["snapshot_sha256"], donor=str(old), donor_sha256=self.held[old],
            donor_object=source["object"], donor_slot=source["slot"], donor_receipt_sha256=digest(receipt),
            planes={k:donor["grip"]["maps"][k]["sha256"] for k in sorted(MAPS)},
            template_sha256=digest(donor["author"]["base"]), target=target, material=name, engine=engine)
        return self.binding
