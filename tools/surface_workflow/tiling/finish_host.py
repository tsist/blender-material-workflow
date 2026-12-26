"""Isolated editable-tile build, native cold load and map-only receiver."""
from hashlib import sha256
from pathlib import Path
import bpy
from ..jobs import require, sha
from .worker import _build, _empty
from .studio import photograph
from . import controls
from .preview import compare_views


def _append(path,r):
    require(list(path.parent.iterdir())==[path],"isolation failed")
    with bpy.data.libraries.load(str(path), link=False) as (src,dst):
        require(src.materials==[r["name"]] and sorted(src.images)==sorted(k+'.png' for k in r['maps'])
                and not any((src.meshes,src.objects,src.texts,src.scenes,src.node_groups,src.actions,
                             src.collections,src.lights,src.cameras,src.curves)), "invalid library contents")
        dst.materials=list(src.materials)
    mat,=dst.materials
    require(mat and mat.asset_data and not mat.library and not any(x.library for x in bpy.data.user_map()),
            "non-local material or linked dependencies")
    require(not bpy.data.objects and not bpy.data.meshes, "unexpected object or mesh")
    require(mat.preview and mat.preview.is_image_custom and min(mat.preview.image_size)>0,
            "missing embedded custom preview")
    require(tuple(mat["tile_size_m"])==tuple(r['size_m']) and controls.state(mat)[0]==r, "metadata mismatch")
    controls.check_calibration(mat,r)
    for k,item in r["maps"].items():
        im=mat.node_tree.nodes[k].image
        require(im and im.packed_file and sha256(im.packed_file.data).hexdigest()==item["sha256"],
                "packed channel differs from approved map: "+k)
    return mat


def run(job):
    token=job["token"]
    path=Path(token['source'])
    require(sha(path)==token['expected'],"input changed")
    folder=Path(job['folder'])
    r=job['recipe']
    _empty()
    mode=token['mode']
    studio=job['studio']
    if mode=="finish-build":
        mat=_build(r,path.parent)
        info=controls.equip(mat,r,job['labels'])
        if job.get("asset"):
            mat['asset_id']=job['asset']['asset_id']
            mat.asset_data.catalog_id=job['asset']['catalog_id']
        mat.asset_data.description="平铺材质  ·  活动 UV  ·  %.2f × %.2f mm  ·  法线 +Y" % tuple(x*1000 for x in r["size_m"])
        for tag in ('PBR','Surface','Tileable'):
            mat.asset_data.tags.new(tag)
        views,_=photograph(mat,folder,384,['CYCLES'],r,studio,True)
        with bpy.context.temp_override(id=mat):
            require('FINISHED' in bpy.ops.ed.lib_id_load_custom_preview(filepath=views[0]['path']),"preview failed")
        controls.export_current(mat,folder/'textures')
        lib=folder/"material.blend"
        require(not lib.exists(),"refusing overwrite")
        bpy.data.libraries.write(str(lib),{mat},fake_user=True,path_remap="NONE",compress=True)
        return dict(sha256=sha(lib),preview=views[0],controls=info['controls'],
                    manifest_sha256=sha(folder/'textures/manifest.json'))
    folder.mkdir()
    native=mode=='finish-reopen'
    tested={}
    if native:
        mat=_append(path,r)
        pins=controls.state(mat)[1]
        require(all(v==1 for v in pins.values()),"wrong initial settings")
        k,gain=next(iter(job['edit'].items()))
        pin=mat.node_tree.nodes[controls.CONTROL+k].inputs[1]
        pin.default_value=gain
        delta=controls.export_current(mat,folder/'edit',changes_only=True)
        require(delta['changed']==[k] and delta['recipe']['maps'][k]['sha256']!=r['maps'][k]['sha256'],
                "changed control failed to change output")
        pin.default_value=1
        require(controls.state(mat)==(r,pins),"failed to restore")
        tested=dict(changed=k,gain=gain,restored=True,edit_map=delta['recipe']['maps'][k],
                    isolated=True,images=len(r['maps']),objects=0,meshes=0,preview=list(mat.preview.image_size))
    else:
        require(mode=='finish-rebuild',"unknown receiver")
        for v in r['maps'].values():
            require(sha(path.parent/v["path"])==v["sha256"],"map changed")
        mat=_build(r,path.parent)
    views,uses=photograph(mat,folder,job['size'],job['engines'],r,studio,False,
                          selection=['sphere'] if job['quick'] else None,edit=job['edit'] if native else None)
    if native:
        require(controls.state(mat)==(r,pins),"render failed to restore controls")
        return dict(views=views,uses=uses,**tested)
    compare=[v for v in job['compare'] if v["view"] not in ('edit','direction_a','direction_b')]
    return dict(views=views,uses=uses,pairs=compare_views(compare,views))
