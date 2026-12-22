"""Anisotropy witness. One physical plate, a round light and two orthogonal UV bases."""
from math import pi
from pathlib import Path
import bpy

from ..jobs import require, sha
from . import controls
from .studio import _settings, _object
from .worker import _empty


def _load(path):
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        require(len(src.materials)==1 and not any((src.objects,src.meshes,src.scenes,src.texts,
                                                   src.node_groups,src.actions)), "expected one local material")
        dst.materials=list(src.materials)
    mat,=dst.materials
    recipe, gains=controls.state(mat)
    require(mat.asset_data and not mat.library and all(v==1. for v in gains.values()) and
            "anisotropy" in gains and recipe["size_m"]==[.24,.12], "expected stock metric B01")
    nodes=mat.node_tree.nodes
    bsdf=next(n for n in nodes if n.type=="BSDF_PRINCIPLED")
    tangent=bsdf.inputs["Tangent"].links[0].from_node
    require(tangent.type=="TANGENT" and tangent.direction_type=="UV_MAP" and not tangent.uv_map,
            "expected active UV tangent")
    require(all(n.uv_map=="" and n.space=="TANGENT" for n in nodes if n.type=="NORMAL_MAP"),
            "unexpected normal basis")
    mapping=next(n for n in nodes if n.type=="MAPPING")
    require(mapping.vector_type=="POINT" and tuple(mapping.inputs['Scale'].default_value)==(1,1,1)
            and not any(mapping.inputs['Rotation'].default_value)
            and not any(mapping.inputs['Location'].default_value), "expected untransformed active UV")
    return mat, recipe, gains, bsdf.inputs["Anisotropic Rotation"].default_value


def _orient(mesh, width, height, turn):
    # Rotate the physical axes around the material centre. The map's aspect ratio
    # must be preserved so its brush marks do not double in length after turning.
    uv=mesh.uv_layers.active
    for loop in mesh.loops:
        x,y,_=mesh.vertices[loop.vertex_index].co
        u,v=(-y,x) if turn else (x,y)
        uv.uv[loop.index].vector=(.5+u/width,.5+v/height)
    mesh.update()
    mesh.calc_tangents(uvmap=uv.name)
    basis=list(mesh.loops[0].tangent)
    require(abs(basis[1]+1 if turn else basis[0]-1)<1e-5, "unverified active UV basis")
    mesh.free_tangents()
    return basis


def run(job):
    token=job["token"]
    path, folder=Path(token["source"]),Path(job["folder"])
    require(folder.is_dir() and sha(path)==token["expected"],"missing proof folder or changed library")
    _empty()
    mat,recipe,gains,rotation=_load(path)
    # Diagnostic copies only. Never edit the loaded material or the file.
    mapping_only=mat.copy()
    mapping=next(n for n in mapping_only.node_tree.nodes if n.type=="MAPPING")
    mapping.inputs["Scale"].default_value=(2.,.5,1.)
    mapping.inputs["Rotation"].default_value=(0.,0.,pi/2)
    mapping.inputs["Location"].default_value=(.75,-.5,0.)
    isotropic=mat.copy()
    isotropic.node_tree.nodes[controls.CONTROL+"anisotropy"].inputs[1].default_value=0.

    width,height=recipe["size_m"]
    # Centimetre scene. Scale all positions, light diameter, camera footprint and
    # point-equivalent radiant power together; aspect ratio and UV density stay fixed.
    units=100.
    bpy.ops.mesh.primitive_plane_add(size=1.)
    plate=bpy.context.object
    mesh=plate.data
    for vertex in mesh.vertices:
        vertex.co.x*=width*units
        vertex.co.y*=height*units
    mesh.uv_layers.active.name="Brushing test UV"
    mesh.materials.append(mat)
    scene=bpy.context.scene
    scene.unit_settings.system="METRIC"
    scene.unit_settings.scale_length=1./units
    _settings(scene, dict(device="CPU",world=[.025]*3),768)
    scene.render.threads_mode="FIXED"
    scene.render.threads=6
    scene.cycles.samples=32
    scene.cycles.max_bounces=2
    scene.cycles.use_denoising=False
    scene.cycles.use_adaptive_sampling=False
    scene.render.filter_size=1.2
    scene.eevee.taa_render_samples=48
    scene.eevee.shadow_pool_size="128"
    cam=bpy.data.cameras.new("Orthographic plate")
    scene.camera=_object(scene,"Camera",cam)
    scene.camera.location=(0.,0.,.4*units)
    cam.type="ORTHO"
    cam.ortho_scale=.1152*units
    cam.clip_start=.001*units
    cam.clip_end=1.*units
    lamp=bpy.data.lights.new("Disk","AREA")
    lamp.shape="DISK"
    lamp.size=.006*units
    lamp.energy=.025*units**2
    key=_object(scene,"Round light",lamp)
    positions={"left":(-.018,.012,.072),"right":(.018,-.012,.072)}
    rows=[]
    for engine in ("BLENDER_EEVEE","CYCLES"):
        scene.render.engine=engine
        for name,witness in (("stock",mat),("mapping90",mapping_only),("uv90",mat),("isotropic",isotropic)):
            mesh.materials[0]=witness
            basis=_orient(mesh,width*units,height*units,name=="uv90")
            for light,position in positions.items():
                key.location=[axis*units for axis in position]
                output=folder/f"{engine.lower()}_{name}_{light}.png"
                require(not output.exists(),"refusing to overwrite evidence")
                scene.render.filepath=str(output)
                require("FINISHED" in bpy.ops.render.render(write_still=True), "direction proof failed")
                rows.append(dict(engine=engine,view=name,light=light,xyz_m=list(position),
                                 tangent=basis,texture_turn_deg=90 if name in ("mapping90","uv90") else 0,
                                 gain=0 if name=="isotropic" else 1,
                                 path=str(output),sha256=sha(output)))
    require(controls.state(mat)==(recipe,gains) and sha(path)==token["expected"],"material changed")
    return dict(schema="surface.direction.v1",material=mat.name,source_sha256=token["expected"],
                map_size_m=[width,height],uv=mesh.uv_layers.active.name,anisotropic_rotation=rotation,
                frame_m=cam.ortho_scale/units,metres_per_pixel=cam.ortho_scale/units/768,resolution=[768,768],
                light_type=lamp.shape,diameter_m=lamp.size/units,blender_energy=lamp.energy,
                units_per_metre=units,scene_scale_length=scene.unit_settings.scale_length,
                view_transform=scene.view_settings.view_transform,look=scene.view_settings.look,
                cycles_cpu_samples=scene.cycles.samples,eevee_samples=scene.eevee.taa_render_samples,
                mapping90="(u,v) -> (.75-.5v, 2u-.5), tangent unchanged",
                uv90="(u,v) -> (.75-.5v, 2u-.5), active U tangent follows -Y",
                views=rows,source_unchanged=True)
