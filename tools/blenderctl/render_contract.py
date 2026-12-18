"""Only the single-frame PNG profile produced by Surface inspection is accepted."""
import math
import re
from surface_workflow.inspection.contract import spec
from surface_workflow.jobs import require, encode


def normalize_run(value):
    require(isinstance(value, dict), "Expected an inspection manifest")
    for key in ("scene", "view_layer", "camera"):
        name = value.get(key)
        require(isinstance(name, str) and name.strip() and "\0" not in name and len(name) <= 255,
                "Invalid " + key)
    require(re.fullmatch(r"SI\.0[0-9]|SI\.1[0-5]", value["camera"]), "Invalid inspection camera")
    frames = value.get("frames")
    require(isinstance(frames, list) and len(frames) == 1 and type(frames[0]) is int
            and 1 <= frames[0] <= 100000, "Expected a single positive frame")
    for key, lower, upper in (("width", 96, 2048), ("height", 96, 2048), ("samples", 1, 128)):
        require(type(value.get(key)) is int and lower <= value[key] <= upper, "Invalid " + key)
    engine = value.get("engine")
    require(engine in ("CYCLES", "BLENDER_EEVEE"), "Unsupported engine")
    require(isinstance(value.get("color"), dict), "Missing inspection transform")
    exposure = value["color"].get("exposure")
    require(type(exposure) in (int, float) and math.isfinite(exposure) and -6 <= exposure <= 6,
            "Invalid exposure")
    expected = spec(dict(scene=value["scene"], exposure=exposure, samples=value["samples"]),
                    value, engine, value["camera"], value["view_layer"], frames[0])
    require(encode(value) == encode(expected), "Only the Surface inspection render profile is supported")
    return expected
