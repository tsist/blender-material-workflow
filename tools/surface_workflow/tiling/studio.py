"""Reproducible material-only previews. The scene exists only in the isolated process."""
from math import radians, cos, sin
from time import monotonic

import bpy
from mathutils import Vector

from ..jobs import require, sha
from .contract import pixel_filter_width


# All positions, dimensions and luminous power refer to a factory radius-one
# witness. World scale, shading and plain backdrop are shared by paired renders.
_WHITE = (1., .98, .955)
_COOL = (.87, .935, 1.)
_RIGS = {
    "neutral": (
        ((-3.6,-1.42,3.55), 650, 1.82, 3.35, _WHITE),
        ((3.1,-3.8,1.16), 175, 3.8, 2.98, _COOL),
        ((3.3,3.6,2.5), 184, .68, 3.86, _COOL),
        ((-.5,-4.8,.3), 50, .56, 2.03, _WHITE),
        ((-.4,1.1,4.85), 90, 2.41, .93, _WHITE)),
    "strip": (
        ((-3.88,-1.88,1.38), 685, 1.35, 4.1, _WHITE),
        ((4.38,-.28,2.2), 378, .84, 4.1, _COOL),
        ((-2.36,-3.52,-.42), 106, .71, 3.47, _WHITE),
        ((.48,-4.52,4.74), 164, 3.6, 1.1, _COOL),
        ((2.45,2.12,1.76), 125, .38, 2.33, _COOL)),
    "glaze": (
        ((-5.42,.43,3.73), 812, .721, 2.27, (1,.948,.896)),
        ((-4.11,-2.12,2.79), 121, .226, 1.57, (1,.924,.82)),
        ((-3.55,-2.65,.32), 72, .186, 1.67, (1,.874,.718)),
        ((-4.38,.31,3.44), 176, .509, 1.77, (1,.93,.81)),
        ((-3.58,-1.71,1.94), 47, .141, 1.42, _WHITE),
        ((-1.37,-4.01,4.21), 37, .223, .47, _WHITE),
        ((3.92,-4.72,1.15), 92, 4.75, 3.35, (.954,.963,1)),
        ((4.72,3.3,1.21), 184, .52, 3.50, (.71,.77,1)),
        ((-.1,.84,5.65), 42, 3.37, 1.38, _WHITE)),
    "amber": (
        ((-3.93,-1.45,3.25), 803, 1.68, 2.33, (1,.901,.757)),
        ((-1.03,-3.36,4.12), 164, 3.19, 2.25, _WHITE),
        ((2.62,-4.21,.69), 92, 2.67, .19, _COOL),
        ((3.79,2.61,1.21), 211, .55, 3.1, _COOL),
        ((-4.49,-1.11,-.7), 154, .26, 3.37, (1,.78,.57)),
        ((.44,-4.68,.13), 52, .218, 2.34, _WHITE),
        ((-2.21,3.36,3.37), 448, 1.42, 1.38, (1,.81,.54)),
        ((-1.24,-4.94,-.76), 53, 2.85, .211, _WHITE))
}


def _compute(scene, requested):
    """Use only a unique GPU. All preferences belong to this factory process."""
    scene.cycles.device = "CPU"
    if requested == "AUTO":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for backend in ("OPTIX", "CUDA"):
            try:
                prefs.compute_device_type = backend
                prefs.refresh_devices()
            except (TypeError, RuntimeError):
                continue
            available = [d for d in prefs.devices if d.type == backend]
            if len(available) == 1:
                for device in prefs.devices:
                    device.use = device.id == available[0].id
                scene.cycles.device = "GPU"
                return backend + " / " + available[0].name
    return "CPU"


def _object(scene, name, data):
    o = bpy.data.objects.new(name, data)
    scene.collection.objects.link(o)
    return o


def _aim(obj, eye, at=(0,0,0)):
    obj.location = Vector(eye)
    obj.rotation_euler = (Vector(at) - obj.location).to_track_quat("-Z","Y").to_euler()


def _paper(scene, bottom, paint):
    # Untextured cyclorama for contact shadows. Never a material carrier.
    curve = [(-10.,bottom),(1.,bottom)]
    for n in range(1,25):
        angle = n*radians(90)/24
        curve.append((1.+2.*sin(angle), bottom+2*(1.-cos(angle))))
    curve.append((3., 12.))
    mesh = bpy.data.meshes.new("Seamless paper")
    mesh.from_pydata([(x,y,z) for y,z in curve for x in (-16.,16.)], [],
                     [(i,i+1,i+3,i+2) for i in range(0,len(curve)*2-2,2)])
    for f in mesh.polygons:
        f.use_smooth = True
    paper = _object(scene, "Studio background", mesh)
    pigment = bpy.data.materials.new("Graphite")
    pigment.use_nodes = True
    p = next(n for n in pigment.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value = (*paint,1.)
    p.inputs["Roughness"].default_value = .84
    mesh.materials.append(pigment)
    return paper


def _flat(mat):
    """Full-normal receiver, for the flat comparison and the 3 × 3 diagnostics."""
    tmp = mat.copy()
    tree = tmp.node_tree
    out = tree.get_output_node("CYCLES")
    target = out.inputs["Displacement"]
    if target.is_linked:
        tree.links.remove(target.links[0])
    tmp.displacement_method = "BUMP"
    # Swap only the source of the existing tangent and end normals. An
    # independent microheight Bump must stay downstream exactly once.
    swaps = {"detail_normal": "normal"}
    if tree.nodes.get("coat_normal_full") is not None:
        swaps["coat_normal"] = "coat_normal_full"
    for n in tree.nodes:
        if n.type == "NORMAL_MAP":
            key = n.inputs["Color"].links[0].from_node.name
            if key in swaps:
                tree.links.new(tree.nodes[swaps[key]].outputs[0], n.inputs["Color"])
        if n.name.startswith("End | ") and n.name[6:] in swaps:
            n.image = tree.nodes[swaps[n.name[6:]]].image
        if n.name=="End | Core amount":
            n.inputs["To Min"].default_value=0.
    mapping = next(n for n in tree.nodes if n.type == "MAPPING")
    mapping.inputs["Scale"].default_value = (1,1,1)
    mapping.inputs["Location"].default_value = (0,0,0)
    return tmp


def _as_sheet(mat, recipe):
    """Apply the two documented receiver controls on a diagnostic copy only."""
    if recipe.get("tangent") == "RADIAL_Z":
        n=next(n for n in mat.node_tree.nodes if n.type=="TANGENT")
        n.direction_type="UV_MAP"
    if "end_projection" in recipe:
        mat.node_tree.nodes["End | Blend (0 = UV)"].outputs[0].default_value=0.
    return mat


def _corner_patch(recipe, material, level):
    """Measure the actual 4-way UV junction with object-space displacement.

    The planar probe has uniform scale, no authored contours and no external
    attributes. Post-mapping (0, 0) is at the centre. Sample the same physical
    number of texels per unit on both axes, including non-square map periods.
    """
    span=recipe["size_m"]
    units=recipe.get("relief",{}).get("units_per_metre",1.)
    side=.62*min(span)*units
    bpy.ops.mesh.primitive_plane_add(size=side)
    test=bpy.context.object
    test.data.materials.append(material)
    test.scale=(2./side,)*3
    uv=test.data.uv_layers.active
    uv.name="Crossing active UV"
    mapping=recipe.get("mapping",{})
    scale=mapping.get("scale",(1,1))
    offset=mapping.get("offset",(0,0))
    for i,loop in enumerate(test.data.loops):
        xy=test.data.vertices[loop.vertex_index].co
        uv.uv[i].vector = [(xy[j]/(span[j]*units)-offset[j])/scale[j] for j in (0,1)]
    test.data.update()
    # Ordinary SIMPLE subdivision only. Keep the UV perimeter linear and the
    # border far outside the measured region. No scene enters a library.
    steps=[]
    if "relief" in recipe:
        for count in (min(level,5),min(level,5)):
            mod=test.modifiers.new("Planar sampling","SUBSURF")
            mod.subdivision_type="SIMPLE"
            mod.uv_smooth="NONE"
            mod.levels=mod.render_levels=count
            steps.append(count)
    test.hide_render=True
    return test, dict(uv=uv.name,side_m=side/units,side_object_units=side,
                      scale=2./side,simple_subdivision=steps,post_mapping_centre=[0.,0.])


def _settings(scene, studio, size):
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.filter_size = pixel_filter_width(studio, "CYCLES")
    scene.render.use_persistent_data = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = studio.get("exposure",0.)
    scene.cycles.use_denoising = True
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = .016
    scene.cycles.seed = 39
    scene.cycles.max_bounces = 11
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 5
    scene.cycles.transmission_bounces = 8
    scene.cycles.sample_clamp_indirect = 7.
    scene.world = bpy.data.worlds.new("Neutral diffuse")
    scene.world.color = (.127,.121,.119) if studio.get("rig") == "amber" else (.168,.164,.160)
    if "world" in studio:
        scene.world.color = studio["world"]
    if hasattr(scene, "eevee") and hasattr(scene.eevee, "use_raytracing"):
        scene.eevee.use_raytracing = True
    return _compute(scene,studio.get("device","AUTO"))


def photograph(mat, folder, size, engines, recipe, studio, thumbnail, *, selection=None, edit=None):
    scene = bpy.context.scene
    spec = recipe.get("relief", {})
    bpy.ops.mesh.primitive_uv_sphere_add()
    ball = bpy.context.object
    require((len(ball.data.vertices), len(ball.data.polygons)) == (482,512)
            and not ball.modifiers and ball.data.uv_layers.active.active_render,
            "factory UV sphere required")
    ball.data.materials.append(mat)
    for f in ball.data.polygons:
        f.use_smooth = True
    level = spec.get("subdivision",5) if spec else studio.get("subdivision",2)
    if level:
        sub = ball.modifiers.new("Subdivision Surface", "SUBSURF")
        sub.subdivision_type = "CATMULL_CLARK"
        sub.levels = sub.render_levels = level
        sub.uv_smooth = studio.get("uv_smooth","NONE")
    bpy.ops.mesh.primitive_plane_add()
    plane = bpy.context.object
    # Flat pattern tests use a private copy with the entire normal field.
    diag = _as_sheet(_flat(mat),recipe)
    plane.data.materials.append(diag)
    span = recipe["size_m"]
    plane.scale = (span[0]/max(span),span[1]/max(span),1.)
    uv = ball.data.uv_layers.active
    original_name = plane.data.uv_layers.active.name
    plane.data.uv_layers.active.name = "Unrelated active UV"
    consumers = dict(sphere=uv.name, plane_before=original_name,plane_after=plane.data.uv_layers.active.name,
                     primitive="UV_SPHERE",base_vertices=len(ball.data.vertices), radius=1.,
                     modifiers=[m.type for m in ball.modifiers], subdivision=level,
                     uv_smooth=sub.uv_smooth if level else None, studio=studio,
                     plane_shading="full normal, three cycles per axis, active UV only, UV tangent",
                     tangent=recipe.get("tangent","UV_MAP") if any(n.type=="TANGENT" for n in mat.node_tree.nodes) else None,
                     end_projection=recipe.get("end_projection"))
    if "micro" in recipe:
        consumers["plane_shading"] += ", independent microheight"
        consumers["micro"] = recipe["micro"]
    if spec and "coat_normal" in recipe["maps"]:
        fallback = "coat_normal_full" in recipe["maps"]
        consumers["flat_coat"] = "coat_normal_full" if fallback else "unverified_legacy_coat"
        if fallback and recipe.get("end_projection",{}).get("normal_core"):
            consumers["core_coat"] = "coat_normal_full"
        consumers["plane_shading"] += ", full coat" if fallback else ", original coat retained (check basis)"
    if not size:
        return [], consumers
    consumers["cycles_device"] = _settings(scene, studio, size)
    rig = studio.get("lights") or _RIGS[studio.get("rig","neutral")]
    lights = []
    for xyz, energy, width, height, tint in rig:
        lamp = bpy.data.lights.new("Softbox", "AREA")
        lamp.energy, lamp.color = energy, tint
        lamp.shape, lamp.size, lamp.size_y = "RECTANGLE", width, height
        lights.append((_object(scene,"Softbox",lamp),xyz))
    cam = bpy.data.cameras.new("Orthographic")
    cam.type = "ORTHO"
    cam.clip_start, cam.clip_end = .005, 72.
    scene.camera = _object(scene, "Camera", cam)
    paper = _paper(scene, studio["floor"], studio.get("paper",(.063,.064,.066))) if studio.get("floor") is not None else None
    offsets = {"repeat":(0,0), "offset_u":(.5,0), "offset_v":(0,.5), "offset":(.5,.5)}
    views = [*offsets, "sphere", "relight", "sphere_near", "sphere_far"]
    patch=None
    if studio.get("proof",False) and not thumbnail:
        views += ["factory", "back", "seam", "north", "south", "grazing"]
        patch,consumers["corner"]=_corner_patch(recipe,mat,level)
        sheet=_as_sheet(mat.copy(),recipe)
        views += ["tile_cross"]
        if "end_projection" in recipe or recipe.get("tangent")=="RADIAL_Z":
            views += ["tile_direct"]
        if "end_projection" in recipe:
            views += ["end_join", "uv_north"]
        if spec:
            views += ["flat", "no_displacement", "macro_only"]
    if thumbnail:
        views = ["sphere"]
    if selection is not None:
        require(set(selection) <= set(views) and selection, "invalid view selection")
        views = list(selection)
    if edit:
        views.append("edit")
        if "anisotropy" in recipe["maps"] and "anisotropic_rotation" not in recipe["maps"]:
            offsets.update(direction_a=(0,0),direction_b=(0,0))
            views.extend(("direction_a","direction_b"))
    records = []
    pitch, yaw = (radians(studio.get(k,default)) for k,default in (("pitch",4.5),("yaw",0)))
    aim = Vector((sin(yaw)*cos(pitch),-cos(yaw)*cos(pitch),sin(pitch)))*12
    tilt = radians(studio.get("tilt",0))
    roll = radians(studio.get("roll",0))
    spin = radians(studio.get("spin",0))
    no_disp = None
    macro_only = None
    no_ends = None
    if "uv_north" in views:
        no_ends = mat.copy()
        no_ends.node_tree.nodes["End | Blend (0 = UV)"].outputs[0].default_value=0.
    if "no_displacement" in views:
        # Vary only the material displacement link, leaving the residual intact.
        no_disp = mat.copy()
        tree = no_disp.node_tree
        tree.links.remove(tree.get_output_node("CYCLES").inputs["Displacement"].links[0])
        # Disconnect both final normal paths, including any terminal Bumps.
        macro_only=mat.copy()
        tree=macro_only.node_tree
        shader=next(n for n in tree.nodes if n.type=="BSDF_PRINCIPLED")
        for pin in ("Normal","Coat Normal"):
            if shader.inputs[pin].is_linked:
                tree.links.remove(shader.inputs[pin].links[0])
    plain = diag
    if "flat" in views and any(k in recipe for k in ("mapping","end_projection","tangent")):
        plain = _flat(mat)
        m = next(n for n in plain.node_tree.nodes if n.type == "MAPPING")
        m.inputs["Scale"].default_value = (*recipe.get("mapping",{}).get("scale",[1,1]),1)
        m.inputs["Location"].default_value = (*recipe.get("mapping",{}).get("offset",[0,0]),0)
    for engine in engines:
        scene.render.engine = engine
        scene.render.filter_size = pixel_filter_width(studio, engine)
        if engine == "BLENDER_EEVEE" and "eevee_shadow_pool_mb" in studio:
            pool = str(studio["eevee_shadow_pool_mb"])
            allowed = scene.eevee.bl_rna.properties["shadow_pool_size"].enum_items
            require(pool in {option.identifier for option in allowed}, "unsupported EEVEE shadow pool")
            scene.eevee.shadow_pool_size = pool
        for view in views:
            restore = None
            if view == "edit":
                key, gain = next(iter(edit.items()))
                pin=mat.node_tree.nodes["Finish | "+key].inputs[1]
                restore = pin,pin.default_value
                pin.default_value=gain
            elif view=="direction_b":
                pin=next(n for n in diag.node_tree.nodes if n.type=="BSDF_PRINCIPLED").inputs["Anisotropic Rotation"]
                restore = pin,pin.default_value
                pin.default_value=(pin.default_value+.25)%1
            start = monotonic()
            is_plane = view in offsets
            crossing = view in ("tile_cross","tile_direct")
            ball.hide_render, plane.hide_render = is_plane or crossing, not is_plane
            if patch:
                patch.hide_render = not crossing
                if crossing:
                    patch.data.materials[0]=mat if view=="tile_direct" else sheet
            ball.data.materials[0] = {"flat":plain, "no_displacement":no_disp,"macro_only":macro_only,
                                      "uv_north":no_ends}.get(view,mat)
            ball.rotation_euler = (tilt,roll,spin)
            if paper:
                paper.hide_render = is_plane or crossing or view in ("factory","back","seam","north","south","grazing","uv_north","end_join")
            renamed = view in ("sphere_near","sphere_far","back","seam","north","south","grazing","uv_north","end_join")
            uv.name = "Renamed sphere UV" if renamed else consumers["sphere"]
            if renamed:
                consumers["sphere_after"] = uv.name
            samples = studio.get("samples",24)
            proof_small = is_plane or view in ("sphere_far","back","seam","north","south","factory","uv_north","end_join")
            if thumbnail:
                samples = min(samples,16)
            elif proof_small:
                samples = min(samples,studio.get("proof_samples",16))
            scene.cycles.samples = samples
            if hasattr(scene,"eevee") and hasattr(scene.eevee,"taa_render_samples"):
                scene.eevee.taa_render_samples = max(16,min(samples,64))
            effective_samples=(scene.cycles.samples if engine=="CYCLES" else
                               getattr(getattr(scene,"eevee",None),"taa_render_samples",None))
            cap = studio.get("proof_size",768) if not thumbnail else 768
            scene.render.resolution_x = scene.render.resolution_y = min(cap,size) if proof_small else size
            extent = studio.get("frame",2.23)
            focus=Vector((0,0,0))
            eye=aim
            if crossing:
                extent, eye=1.26,Vector((0.,-1.2,3.8))
            elif is_plane:
                extent, eye = 2.,Vector((0,0,4))
                for i,loop in enumerate(plane.data.loops):
                    xy=plane.data.vertices[loop.vertex_index].co
                    plane.data.uv_layers.active.uv[i].vector = [(v+1)*1.5+d for v,d in zip(xy[:2],offsets[view])]
                plane.data.update()
            elif view in ("sphere_near","grazing"):
                x,z=studio.get("focus",[0.,0.])
                focus=Vector((x,-(max(.001,1-x*x-z*z)**.5),z))
                extent=studio.get("close_span",.74)
                if view=="grazing":
                    eye=Vector((8.32,-5.11,1.11))
            elif view=="sphere_far":
                extent=4.5
            elif view in ("factory","north","south","seam","back","uv_north","end_join"):
                ball.rotation_euler=(0,0,0)
                eye=Vector({"north":(0,-.01,12),"uv_north":(0,-.01,12),"south":(0,-.01,-12),"seam":(-12,0,.14),
                            "end_join":(3.9,-6.5,9.3),
                            "back":(0,12,.93),"factory":(0,-12,0)}[view])
                if view in ("north","south","seam","uv_north","end_join"):
                    extent=1.42
            cam.ortho_scale=extent
            _aim(scene.camera,eye+focus,focus)
            for light,xyz in lights:
                x,y,z=xyz
                _aim(light,(-x if view=="relight" else x, y,z))
            target = folder/(engine.lower()+"_"+view+".png")
            scene.render.filepath=str(target)
            require(not target.exists() and "FINISHED" in bpy.ops.render.render(write_still=True),
                    "failed studio render " + view)
            if restore:
                restore[0].default_value=restore[1]
            witness=patch if crossing else plane if is_plane else ball
            records.append(dict(engine=engine, view=view, path=str(target), sha256=sha(target),
                                size=scene.render.resolution_x, samples=effective_samples,
                                filter_width=scene.render.filter_size,
                                requested_samples=studio.get("samples",24),seconds=round(monotonic()-start,3),
                                eye=list(eye+focus),at=list(focus),frame=extent,rotation=list(witness.rotation_euler),
                                uv=witness.data.uv_layers.active.name,
                                shading="flat_full" if is_plane or view=="flat" else
                                        "uv_sheet" if view=="tile_cross" else
                                        "unaltered_material" if view=="tile_direct" else
                                        "relief_only" if view=="macro_only" else
                                        "residual_only" if view=="no_displacement" else
                                        "active_uv_only" if view=="uv_north" else "material"))
            if engine == "BLENDER_EEVEE":
                records[-1]["shadow_pool_mb"] = int(scene.eevee.shadow_pool_size)
                records[-1]["raytracing"] = bool(scene.eevee.use_raytracing)
            if "micro" in recipe:
                records[-1]["microheight"] = view != "macro_only"
                if view == "no_displacement":
                    records[-1]["shading"] = "residual_plus_micro"
    ball.data.materials[0]=mat
    return records,consumers
