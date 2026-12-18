"""Review-only cameras and lights. All geometry, slots and coordinates remain in place."""
import hashlib
from mathutils import Vector
import bpy
import scenes
from lighting_workflow_addon import presets

from .. import host, studio
from ..batch.scene import _mesh, _texture_links
from ..rebind.host import _simple_material
from ..jobs import digest, require

GROUP = "Surface Inspection"
WORLD = [.115, .125, .14]


def _matrix(o):
    return [list(row) for row in o.matrix_world]


def _renderable(layer_collection):
    if (layer_collection.exclude or layer_collection.collection.hide_render
            or layer_collection.holdout or layer_collection.indirect_only):
        return
    yield from layer_collection.collection.objects
    for child in layer_collection.children:
        yield from _renderable(child)


def inventory(scene, plan, targets):
    layer = bpy.context.view_layer
    layer.update()
    require(len(bpy.data.scenes) == len(scene.view_layers) == 1 and not bpy.data.libraries
            and scene.name == plan["scene"] and scene.unit_settings.scale_length == 1
            and not scene.background_set and not layer.material_override
            and scene.frame_current >= 1 and not scene.frame_subframe, "need one local metre scene and view layer")
    require(all(im.source in {"VIEWER","GENERATED"} or (im.source == "FILE" and im.packed_file)
                for im in bpy.data.images), "unpacked or dynamic images")
    objects, packed, materials = {}, {}, {}
    renderable = set(_renderable(layer.layer_collection))
    for o in scene.objects:
        require(o.type in {"CAMERA","LIGHT","MESH","EMPTY"} and o.instance_type == "NONE"
                and not o.animation_data and not o.constraints, "nonstatic object: "+o.name)
        if o.type != "MESH":
            continue
        require(o in renderable and o.visible_get() and not o.hide_render and o.visible_camera and not o.is_holdout
                and not o.holdout_get(view_layer=layer) and not o.indirect_only_get(view_layer=layer)
                and not o.data.animation_data and not o.data.shape_keys and not o.particle_systems
                and all(m.type in {"SUBSURF","BEVEL","WEIGHTED_NORMAL","TRIANGULATE"}
                        and m.show_viewport == m.show_render and
                        (m.type != "SUBSURF" or m.levels == m.render_levels) for m in o.modifiers),
                "unsupported visibility, geometry or modifier: "+o.name)
        slots = []
        for ref in o.material_slots:
            m = ref.material
            slots.append([ref.link, m.name if m else None])
            if not m:
                continue
            require(not m.animation_data and (not m.node_tree or not m.node_tree.animation_data)
                    and (o.name not in plan["context"] or
                         (studio.EDIT not in m and "surface_edit" not in m and "surface_layers_edit" not in m and "surface_procedural_edit" not in m)),
                    "animated shader or authored surface excluded from framing")
            materials[m.name] = digest([_simple_material(m), _texture_links(m), m.get(studio.HASH), m.get("surface_procedural_sha256")])
        objects[o.name] = dict(mesh=o.data.name, data=_mesh(o.data), matrix=_matrix(o), slots=slots,
                               modifiers=[[m.type,m.name,m.show_render] for m in o.modifiers])
    require(set(plan["context"]) < set(objects), "unknown context or empty subject")
    for t in targets:
        obj = scene.objects[t["object"]]
        slot = t["slot"]
        mat = obj.material_slots[slot].material
        require(mat and mat.name == t["material"], "unexpected receipt slot")
        if "surface_procedural_edit" in mat:
            from ..procedural.review import status as examine
            status = examine(obj, slot, t)
            require(not status["changes"], "unrecorded procedural edit")
        elif t["author_sha256"]:
            status = studio.inspect(mat, obj, slot)
            require(mat.get(studio.HASH) == t["author_sha256"] and status.get("geometry_checked")
                    and not status["changes"], "author/mesh record changed")
        else:
            status = host.inspect_material(mat)
            require(not status["strength_changed"], "unrecorded strength")
        require(not status["issues"] and status["instance_id"] == t["instance"], "instance or material drift")
    for im in bpy.data.images:
        if im.packed_file:
            packed[im.name] = [im.colorspace_settings.name, hashlib.sha256(im.packed_file.data).hexdigest()]
    return dict(scene=scene.name, layer=layer.name, frame=scene.frame_current, objects=objects,
                materials=materials, packed=packed, subjects=sorted(set(objects)-set(plan["context"])))


def bounds(scene, asset):
    deps = bpy.context.evaluated_depsgraph_get()
    result = []
    for name in asset["subjects"]:
        obj = scene.objects[name].evaluated_get(deps)
        result.extend(obj.matrix_world @ Vector(x) for x in obj.bound_box)
    return result


def _name(index):
    return "SI.%02d" % index


def _place(name, kind, loc, focus):
    scenes.create_object(dict(name=name, kind=kind, collection=GROUP))
    o = bpy.data.objects[name]
    o.location = loc
    o.rotation_euler = (focus-loc).to_track_quat("-Z","Y").to_euler()
    return o


def setup(scene, plan, asset, *, pair=False):
    points = bounds(scene, asset)
    low, high = [Vector([fn(axis) for axis in zip(*points)]) for fn in (min,max)]
    center, unit = (low+high)*.5, max(high-low)*.72
    require(unit > 1e-5, "degenerate subject")
    for o in scene.objects:
        if o.type == "LIGHT":
            o.hide_render = True
    scenes.execute(dict(op="collection.create", name=GROUP, parent=dict(scene=scene.name)))
    scenes.execute(dict(op="world.create", name=GROUP, scene=scene.name, color=WORLD, strength=1))
    scene.render.threads_mode, scene.render.threads = "FIXED", 2
    scene.cycles.max_bounces = 6
    scene.render.use_simplify = False
    for i,v in enumerate(plan["views"]):
        eye, aim = Vector(v["eye"]), Vector(v["aim"])
        cam = _place(_name(i), "CAMERA", eye, aim)
        cam.data.type = "ORTHO"
        cam.data.sensor_fit = "HORIZONTAL"
        cam.data.ortho_scale = v["span"]
        require(abs(cam.data.ortho_scale-v["span"]) < 1e-5*v["span"], "camera span clamped")
        scenes.configure_data(dict(op="camera.configure",object=cam.name,data_scope="single_user",
                                   clip_start=.0001,clip_end=max(10., (eye-center).length+unit*6)))
        facing = eye-aim
        facing.z = 0
        if facing.length < 1e-7:
            facing = Vector((0,-1,0))
        facing.normalize()
        right = Vector((-facing.y,facing.x,0))
        for side in v["lights"]:
            for raw in presets.lights("natural"):
                x,y,z = raw["location"]
                # The underside of a sheet needs direct light as well. Keep
                # legacy setups and the lateral left/right mirror untouched.
                if pair and eye.z < aim.z:
                    z = -z
                offset = right*(x if side == "left" else -x) - facing*y + Vector((0,0,z))
                name = ".".join((cam.name,side,raw["id"]))
                lamp = _place(name, "LIGHT", center+offset*unit, center)
                lamp.hide_render = i != 0 or side != v["lights"][0]
                scenes.configure_data(dict(op="light.configure",object=name,data_scope="single_user",
                                           size=raw["size"]*unit, color=raw["color"],
                                           energy=raw["energy"]*unit*unit*.55))
                if raw.get("shape") == "RECTANGLE":
                    lamp.data.shape = "RECTANGLE"
                    lamp.data.size_y = raw["size_y"]*unit
    scene.camera = scene.objects[_name(0)]
    bpy.context.view_layer.update()


def _evaluated_hit(obj, mesh, start, direction, point, cache):
    # Scene.ray_cast can return the original control face index. Obtain
    # the evaluated triangle explicitly and require the same first hit.
    from mathutils.bvhtree import BVHTree
    if obj.name not in cache:
        verts = [obj.matrix_world @ v.co for v in mesh.vertices]
        triangles = [tuple(t.vertices) for t in mesh.loop_triangles]
        cache[obj.name] = BVHTree.FromPolygons(verts, triangles, all_triangles=True)
    hit, _, tri, distance = cache[obj.name].ray_cast(start, direction)
    require(tri is not None and (hit-point).length <= 2e-6*max(1, distance),
            "ambiguous evaluated checkpoint: " + obj.name)
    return mesh.loop_triangles[tri].polygon_index


def _visible(scene, deps, cam, v, c, cache):
    # Orthographic ray origins on the camera plane. Report a geometric witness,
    # never infer shading quality or transparency from a first intersection.
    basis = cam.matrix_world.to_3x3()
    direction = -basis.col[2]
    x1,y1,x2,y2 = c["area"]
    span = cam.data.ortho_scale
    height = span*v["height"]/v["width"]
    for fy in (.5,.25,.75,.1,.9):
        for fx in (.5,.25,.75,.1,.9):
            x,y = x1+(x2-x1)*fx, y1+(y2-y1)*fy
            start = cam.matrix_world @ Vector(((x-.5)*span,(.5-y)*height,-cam.data.clip_start))
            hit, p, _, face, obj, _ = scene.ray_cast(deps,start,direction,distance=cam.data.clip_end-cam.data.clip_start)
            if hit and obj.name == c["object"]:
                mesh = obj.evaluated_get(deps).data
                if len(obj.material_slots) > 1 and any(m.show_render for m in obj.modifiers):
                    face = _evaluated_hit(obj, mesh, start, direction, p, cache)
                if (0 <= face < len(mesh.polygons) and mesh.polygons[face].material_index == c["slot"]
                        and c["slot"] < len(obj.material_slots)):
                    return dict(id=c["id"], object=obj.name, slot=c["slot"], xy=[x,y], world=list(p), face=face)
    raise ValueError("no visible sample for "+c["id"]+" / "+c["object"])


def _lights(scene, prefix):
    return {o.name:dict(type=o.data.type, matrix=_matrix(o), color=list(o.data.color), energy=o.data.energy,
                        shape=o.data.shape, size=o.data.size, size_y=o.data.size_y)
            for o in scene.objects if o.type == "LIGHT" and o.name.startswith(prefix)}


def _world(scene):
    world = scene.world
    background = world.node_tree.nodes["Background"]
    color = list(background.inputs["Color"].default_value)
    strength = background.inputs["Strength"].default_value
    require(world.name == GROUP and strength == 1 and all(abs(x-y)<1e-6 for x,y in zip(color,WORLD))
            and not any(p.is_linked for p in background.inputs) and background.outputs[0].is_linked,
            "inspection world changed")
    return dict(color=color, strength=strength)


def measure(scene, plan, asset):
    bpy.context.view_layer.update()
    points = bounds(scene, asset)
    deps = bpy.context.evaluated_depsgraph_get()
    results, cache = {}, {}
    for i,v in enumerate(plan["views"]):
        cam = scene.objects[_name(i)]
        span = cam.data.ortho_scale
        require(cam.data.type == "ORTHO" and cam.data.sensor_fit == "HORIZONTAL"
                and not cam.data.shift_x and not cam.data.shift_y
                and (cam.matrix_world.translation-Vector(v["eye"])).length < 1e-6
                and abs(span-v["span"]) < 1e-5*v["span"]
                and cam.matrix_world.to_3x3().col[2].dot((Vector(v["eye"])-Vector(v["aim"])).normalized()) > .999999,
                "orthographic camera differs from plan")
        projected = [cam.matrix_world.inverted() @ pt for pt in points]
        require(all(cam.data.clip_start < -p.z < cam.data.clip_end for p in projected), "camera clips subject")
        fill = max(2*max(abs(p.x),abs(p.y)*v["width"]/v["height"])/span for p in projected)
        if v["scope"] == "whole":
            require(fill <= .99999, "whole view crops subject: "+v["id"])
        camera = dict(name=cam.name, matrix=_matrix(cam), span=span, near=cam.data.clip_start, far=cam.data.clip_end)
        rigs = {side:_lights(scene,cam.name+"."+side+".") for side in v["lights"]}
        require(all(len(lamps)==3 and all(lamp["type"] == "AREA" for lamp in lamps.values())
                    for lamps in rigs.values()), "incomplete rig")
        results[v["id"]] = dict(camera=camera, rigs=rigs, world=_world(scene), bounds_fill=fill,
                                checks=[_visible(scene,deps,cam,v,c,cache) for c in v["checks"]])
    return results


def select(scene, row, side):
    lights = row["rigs"][side]
    scene.camera = scene.objects[row["camera"]["name"]]
    for o in scene.objects:
        if o.type == "LIGHT":
            o.hide_render = o.name not in lights
    bpy.context.view_layer.update()
    confirm(scene, row, side)


def confirm(scene, row, side):
    camera = row["camera"]
    require(scene.camera.name == camera["name"] and _matrix(scene.camera) == camera["matrix"]
            and scene.camera.data.ortho_scale == camera["span"]
            and {o.name for o in scene.objects if o.type=="LIGHT" and not o.hide_render} == set(row["rigs"][side])
            and _lights(scene,camera["name"]+"."+side+".") == row["rigs"][side]
            and _world(scene) == row["world"],
            "actual camera or light group drift")
