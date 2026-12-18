"""Fixed local worker. No command strings, external scripts, saved preferences or window access."""
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy

from guard import COPY, HOST, decode, encode, file_hash, need
import stock


def main(root, mode, p):
    need(bpy.app.background and not bpy.app.online_access and
         bpy.app.version_string + " " + bpy.app.build_hash.decode() == HOST
         and Path(bpy.utils.user_resource("CONFIG")).resolve() == root/"config"
         and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "UNSAFE_HOST")
    if mode != "build":
        stock.open_file(p["file"], p["expected_sha256"])
    if mode == "cold":
        result = dict(audit=stock.cold(p))
    elif mode in ("preview", "reference"):
        obj = stock.target(p)
        before = stock.uv_state()
        if mode == "preview":
            mat = stock.append_material(p["material"], p["blend_sha256"], p["name"], obj)
            need(decode(mat[COPY]) == p["provenance"], "WRONG_APPENDED_MATERIAL")
        result = dict(render=stock.render(obj, root/"image.png"), uv_before=before,
                      uv_after=stock.uv_state())
        need(before == result["uv_after"], "UV_CHANGED")
    else:
        import author
        result = author.run(mode, p, root)
    if mode != "build":
        need(file_hash(p["file"]) == p["expected_sha256"], "INPUT_CHANGED")
    imported = "surface_workflow" in sys.modules
    need(imported == (mode in ("extract", "build", "verify")), "UNEXPECTED_IMPORT")
    return dict(result, mode=mode, pid=os.getpid(), host=HOST, surface_imported=imported)


if __name__ == "__main__":
    task = Path(sys.argv[sys.argv.index("--")+1]).resolve()
    root = task.parent
    need(task.name == "job.json" and root == Path.cwd() and root.parent.parent.name == "portable",
         "BAD_WORKER_ROOT")
    request = decode(task.read_bytes())
    data = main(root, root.name, request)
    with (root/"result.json").open("xb") as stream:
        stream.write(encode(data))
