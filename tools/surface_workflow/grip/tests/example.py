"""Read the verified B0 file in a factory process and send a small host specification to Rust."""
import json
import subprocess
import sys
sys.dont_write_bytecode=True
from isolated import AUDIT, EXE, HERE, ROOT, dump, host, load, sha


def extract_example(out,src):
    import bpy
    assert (bpy.app.background and bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3"
            and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute)
    bpy.ops.wm.open_mainfile(filepath=str(src),load_ui=False,use_scripts=False)
    sys.path.insert(0,str(ROOT/"tools"))
    from surface_workflow.grip import extract
    spec=load(HERE.parent/"example.json")
    spec["exports"]={k:str(out/(k+".png")) for k in ("weight","baseline","guard","add","erase")}
    dump(out/"request.json",extract(bpy.data.objects["Case_B"],0,spec))


if __name__=="__main__":
    if not __debug__: raise RuntimeError("Enable assertions")
    out=(AUDIT/sys.argv[1]).resolve()
    assert out.parent==AUDIT
    out.mkdir()
    src=(AUDIT/"trial03"/"B0.blend")
    expected=sha(src)
    host(out,"example")
    task=subprocess.run([EXE],input=(out/"request.json").read_bytes(),capture_output=True,timeout=90,check=True)
    reply=json.loads(task.stdout)
    dump(out/"reply.json",reply)
    result=reply["data"]
    assert result["state"]=="ready" and result["writes"]==5 and expected==sha(src)
    assert [row["values"]["weight"] for row in result["probes"]]==[.5,0.]
    print(result["maps"]["weight"])
