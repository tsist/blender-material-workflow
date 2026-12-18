"""Exercise immutable working candidates, no real asset-library access."""
from copy import deepcopy
from functools import partial
from pathlib import Path
import hashlib
import sys

from examples import SCHEMA, candidate_bytes, definitions, encode, resolve_candidate, run
from surface_workflow.lineage import decode


def test(execute, out):
    out.mkdir(parents=True)
    report = {}
    for kind,original in definitions().items():
        data, trusted = candidate_bytes(execute,original)
        path = out/(kind+".json")
        path.write_bytes(data)
        baseline = path.read_bytes()
        expected = resolve_candidate(execute,[baseline],trusted)
        assert expected["definition"]["id"] == original["id"]
        other = deepcopy(original)
        other["id"] += ".other"
        other_bytes,_ = candidate_bytes(execute,other)
        assert resolve_candidate(execute,[other_bytes,baseline],trusted) == expected
        edited = deepcopy(original)
        edited["items"]["strength" if kind == "mask" else "bump"]["value"] = 0.125
        replacement,_ = candidate_bytes(execute,edited)
        forged = decode(data)
        forged["snapshot"]["definition"]["items"] = edited["items"]
        forged_data = encode(forged)
        forged_receipt = dict(trusted,file_sha256=hashlib.sha256(forged_data).hexdigest())
        cases = [
            ("missing",[],trusted,"missing or ambiguous"),
            ("same_name_other_id",[other_bytes],trusted,"missing or ambiguous"),
            ("duplicate",[data,data],trusted,"missing or ambiguous"),
            ("same_revision_changed",[replacement],trusted,"content changed"),
            ("tampered_snapshot",[forged_data],forged_receipt,"content changed"),
            ("duplicate_key",[b'{"schema":null,'+data[1:]],trusted,"duplicate JSON"),
        ]
        # Simulate replacement at the exact same path in a private subdirectory.
        stage = out/("staging-"+kind)
        stage.mkdir()
        staged = stage/path.name
        staged.write_bytes(data)
        assert resolve_candidate(execute,[staged.read_bytes()],trusted) == expected
        with staged.open("ab") as f:
            f.write(b"\n")
        cases.append(("same_path_different_bytes",[staged.read_bytes()],trusted,"content changed"))
        failures = {}
        for name,items,receipt,reason in cases:
            try:
                resolve_candidate(execute,items,receipt)
            except ValueError as exc:
                assert reason in str(exc), exc
                failures[name] = str(exc)
            else:
                raise AssertionError("accepted "+name)
        assert path.read_bytes() == baseline and resolve_candidate(execute,[baseline],trusted) == expected
        report[kind] = dict(checked=trusted, rejected=failures)
    (out/"results.json").write_bytes(encode(report))
    print("two candidate identities, two name collisions and fourteen rejection cases passed")


if __name__ == "__main__":
    test(partial(run,Path(sys.argv[1])), Path(sys.argv[2]))
