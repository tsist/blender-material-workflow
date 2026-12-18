"""Read-only regression against the original proof04 inputs. Run with python -B."""
from copy import deepcopy
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from surface_workflow.jobs import Failure, digest, read, require
from surface_workflow.rebind import validate_final


def check():
    root = HERE.parents[2] / "runtime/audit/material-b3-rebind-20261217/proof04/builds"
    # This batch predates the snapshot worker's stdout commitment. Pin the
    # reviewed historical inputs independently of the test mutations.
    donor = read(root / "donor/snapshot.json",
                 "e64247d4493334fbe4d91faf51697666b000672ea3fd7bd9fed5f67e07ea2cb1")
    staged = read(root / "mapped/staged.json",
                  "ff2f5769bcefd22f2324949231a167885ab43c15ca87ea1315e42f0c8f51159d")
    frozen = "27aa98090362512773f3e9a9dbbec5ec474380d21724d43c346ca174ca62b857"
    fresh = read(root / "rebound/snapshot.json", frozen)
    receipt_hash = "c72bc50710fbfedc6934c38a1084201ed6b1c68c15fa4a6bac09ac69e5745d6f"
    restored = read(root / "restore.json")["data"]
    require(restored["phase"] == "verified" and restored["request_id"] == "restore" and
            restored["receipt_sha256"] == digest(restored["receipt"]) == receipt_hash,
            "unexpected proof04 receipt")
    good = validate_final(donor, staged, fresh, restore_receipt_sha256=receipt_hash,
                          fresh_sha256=frozen)
    require(good["state"] == "verified" and
            good["candidate_sha256"] == restored["receipt"]["candidate_sha256"],
            "valid restoration rejected")
    rejected = {}

    def reject(label, changed, reason, receipt=receipt_hash, snapshot=frozen):
        try:
            validate_final(donor, staged, changed, restore_receipt_sha256=receipt,
                           fresh_sha256=snapshot)
        except Failure as error:
            require(str(error) == reason, f"{label}: unexpected failure {error}")
            rejected[label] = str(error)
        else:
            raise AssertionError(f"{label} unexpectedly accepted")

    swapped = deepcopy(fresh)
    swapped["source"] = donor["source"]
    reject("donor_receipt", swapped, "wrong restore receipt")
    moved = deepcopy(fresh)
    moved["body"]["geometry"]["vertices"][0][0] += 50
    reject("changed_snapshot", moved, "cold snapshot changed")
    # Simulate internally consistent metadata pointing at the wrong file. The
    # real bytes must still match, even if both upstream commitments agree.
    wrong_file = deepcopy(fresh)
    receipt = wrong_file["source"]["receipt"]
    receipt["candidate"] = donor["source"]["receipt"]["candidate"]
    reject("wrong_file", wrong_file, "restore candidate changed", digest(receipt), digest(wrong_file))
    return dict(batch="proof04", state=good["state"], candidate_sha256=good["candidate_sha256"],
                restore_receipt_sha256=receipt_hash, fresh_sha256=frozen, rejected=rejected)


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
