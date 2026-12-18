"""Reconcile Blender 5.3 bevel interpolation against one immutable float32 baseline."""
from array import array
import base64
import math

from ..jobs import require

# Bound the extra data copied to the plan and Blender Text. Bigger meshes keep
# the original exact comparison. Splitting avoids long lines in Blender Text.
LIMIT = 512 * 1024


def reference(values, eligible, frozen=None):
    """Return bytes for the evaluated hash and the original evidence, never alter the mesh."""
    current = values.tobytes()
    if frozen is None:
        if not eligible or len(current) > LIMIT:
            return current, None
        require(all(math.isfinite(v) for v in values), "invalid evaluated bevel UV")
        if not all(0 <= v <= 1 for v in values):
            return current, None
        encoded = base64.b64encode(current).decode("ascii")
        return current, [encoded[i:i+512] for i in range(0, len(encoded), 512)]

    require(eligible and 0 < len(current) <= LIMIT and isinstance(frozen, list)
            and 0 < len(frozen) <= (LIMIT + 383) // 384
            and all(isinstance(s, str) and 0 < len(s) <= 512 for s in frozen),
            "invalid evaluated bevel reference")
    expected = base64.b64decode("".join(frozen), validate=True)
    require(len(expected) == len(current), "evaluated bevel UV length changed")
    prior = array("f")
    prior.frombytes(expected)
    # No epsilon buckets or chained comparisons. Both floats must be adjacent
    # in the single tile AND within the observed absolute error on this build.
    require(all(0 <= x <= 1 and 0 <= y <= 1 and abs(x-y) <= 2**-24 and abs(i-j) <= 1
                for x,y,i,j in zip(values,prior,memoryview(current).cast("I"),
                                   memoryview(expected).cast("I"),strict=True)),
            "evaluated bevel UV changed beyond one float32 step")
    return expected, frozen
